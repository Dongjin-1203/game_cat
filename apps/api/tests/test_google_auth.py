"""구글 ID 토큰 확인이 실제 검증 경로(서명·aud·iss·만료)를 타는지 확인한다(SEC-33-05).

- 검증 함수(`GoogleLibraryVerifier`, google-auth)는 바꾸지 않고 그대로 돌린다.
- 바꾸는 것은 구글 공개 인증서를 내려받는 HTTP 전송 하나다. 테스트가 만든 인증서를 돌려준다.
- 키쌍과 토큰은 실행할 때마다 만든다. 실제 구글 계정·토큰·키와 네트워크는 쓰지 않는다.
"""

from __future__ import annotations

import base64
import json
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from google.auth import crypt, jwt
from google.auth.transport import requests as google_requests

from game_cat_api.config import get_settings
from game_cat_api.google_auth import (
    GoogleLibraryVerifier,
    InvalidGoogleToken,
    get_google_verifier,
)
from game_cat_api.main import app
from tests.support import BASE, SYNTHETIC_CLIENT_ID

CERTS_URL = "https://www.googleapis.com/oauth2/v1/certs"
KID = "synthetic-key"


def _keypair() -> tuple[crypt.RSASigner, str]:
    """토큰 서명기와 그 공개키를 담은 자체 서명 인증서(PEM)."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "synthetic.test")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption(),
    )
    signer = crypt.RSASigner.from_string(pem, key_id=KID)
    return signer, cert.public_bytes(serialization.Encoding.PEM).decode("ascii")


@pytest.fixture(scope="module")
def trusted():
    return _keypair()


@pytest.fixture(scope="module")
def attacker():
    """같은 key id를 쓰지만 공개 인증서 목록에는 없는 키."""
    return _keypair()


@pytest.fixture
def certs(trusted, monkeypatch) -> SimpleNamespace:
    """인증서 내려받기만 대신한다. 다른 주소를 부르면 실패한다."""
    served = SimpleNamespace(status=200, body={KID: trusted[1]}, urls=[])

    def fake_call(self, url, method="GET", **_):
        served.urls.append(url)
        assert (method, url) == ("GET", CERTS_URL)
        return SimpleNamespace(
            status=served.status, headers={}, data=json.dumps(served.body).encode()
        )

    monkeypatch.setattr(google_requests.Request, "__call__", fake_call)
    monkeypatch.setattr(get_settings(), "google_client_id", SYNTHETIC_CLIENT_ID)
    return served


def _claims(**changes) -> dict:
    now = int(time.time())
    claims = {
        "iss": "https://accounts.google.com",
        "aud": SYNTHETIC_CLIENT_ID,
        "sub": "synthetic-sub",
        "email": "synthetic@example.test",
        "email_verified": True,
        "iat": now - 60,
        "exp": now + 600,
        **changes,
    }
    return {name: value for name, value in claims.items() if value is not None}


def _token(signer: crypt.RSASigner, **changes) -> str:
    return jwt.encode(signer, _claims(**changes)).decode("ascii")


def _segment(value: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(value).encode()).decode("ascii").rstrip("=")


@pytest.mark.parametrize("issuer", ["https://accounts.google.com", "accounts.google.com"])
def test_valid_token_is_accepted(certs, trusted, issuer):
    identity = GoogleLibraryVerifier().verify(_token(trusted[0], iss=issuer))

    assert identity.sub == "synthetic-sub"
    assert identity.email == "synthetic@example.test"
    assert identity.email_verified is True
    assert certs.urls == [CERTS_URL]


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "https://issuer.example.test"},
        {"iss": None},
        {"aud": "other-client.apps.example.test"},
        {"aud": None},
        {"iat": int(time.time()) - 7200, "exp": int(time.time()) - 3600},
        {"exp": None},
        {"iat": int(time.time()) + 3600, "exp": int(time.time()) + 7200},
        {"sub": None},
    ],
    ids=[
        "wrong-iss",
        "no-iss",
        "wrong-aud",
        "no-aud",
        "expired",
        "no-exp",
        "issued-in-future",
        "no-sub",
    ],
)
def test_bad_claim_is_rejected_even_with_valid_signature(certs, trusted, changes):
    with pytest.raises(InvalidGoogleToken):
        GoogleLibraryVerifier().verify(_token(trusted[0], **changes))
    assert certs.urls == [CERTS_URL]


def test_token_signed_by_another_key_is_rejected(certs, attacker):
    with pytest.raises(InvalidGoogleToken):
        GoogleLibraryVerifier().verify(_token(attacker[0]))


def test_payload_changed_after_signing_is_rejected(certs, trusted):
    header, _, signature = _token(trusted[0]).split(".")
    forged = f"{header}.{_segment(_claims(sub='someone-else'))}.{signature}"

    with pytest.raises(InvalidGoogleToken):
        GoogleLibraryVerifier().verify(forged)


def test_unsigned_token_is_rejected(certs):
    unsigned = f"{_segment({'alg': 'none', 'typ': 'JWT', 'kid': KID})}.{_segment(_claims())}."

    with pytest.raises(InvalidGoogleToken):
        GoogleLibraryVerifier().verify(unsigned)


def test_certificate_download_failure_is_rejected(certs, trusted):
    certs.status = 503

    with pytest.raises(InvalidGoogleToken):
        GoogleLibraryVerifier().verify(_token(trusted[0]))


@pytest.mark.parametrize("client_id", [None, ""])
def test_missing_client_id_never_skips_audience_check(certs, trusted, monkeypatch, client_id):
    """라이브러리는 audience가 None이면 aud 확인을 건너뛴다. 그 전에 거부해야 한다."""
    monkeypatch.setattr(get_settings(), "google_client_id", client_id)

    with pytest.raises(InvalidGoogleToken):
        GoogleLibraryVerifier().verify(_token(trusted[0]))


def test_login_api_uses_the_real_verifier(client, certs, trusted, attacker):
    """로그인 API가 기본으로 실제 검증기를 쓰는지 끝까지 확인한다."""
    app.dependency_overrides.pop(get_google_verifier)

    accepted = client.post(f"{BASE}/auth/google", json={"id_token": _token(trusted[0])})
    rejected = client.post(f"{BASE}/auth/google", json={"id_token": _token(attacker[0])})

    assert accepted.status_code == 200
    assert rejected.status_code == 401
    assert rejected.json()["code"] == "INVALID_CREDENTIALS"
