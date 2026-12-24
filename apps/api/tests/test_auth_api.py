"""로그인·로그아웃·닉네임 (합성 계정, 가짜 구글 검증기)."""

from __future__ import annotations

import uuid

from sqlalchemy import select

from game_cat_api.config import get_settings
from game_cat_api.models import LoginSession, User
from tests.support import BASE, add_opponent, login


def test_first_login_creates_user_and_session_cookie(client, db):
    response = client.post(f"{BASE}/auth/google", json={"id_token": "ok:sub-a"})

    assert response.status_code == 200
    body = response.json()
    assert body["is_new_user"] is True
    assert body["user"]["nickname"] is None
    uuid.UUID(body["user"]["user_id"])
    cookie = response.headers["set-cookie"]
    for part in ("__Host-gc_session=", "HttpOnly", "Secure", "SameSite=lax", "Path=/"):
        assert part in cookie
    assert "Max-Age=2592000" in cookie
    user = db.scalar(select(User).where(User.google_sub == "sub-a"))
    assert user is not None and user.nickname is None
    # 토큰 원문은 저장하지 않는다
    token = response.cookies["__Host-gc_session"]
    assert db.get(LoginSession, token) is None


def test_returning_user_is_not_new(client):
    login(client, "sub-b")
    again = client.post(f"{BASE}/auth/google", json={"id_token": "ok:sub-b"})
    assert again.json()["is_new_user"] is False


def test_invalid_token_and_bad_origin_are_one_error(client):
    bad = client.post(f"{BASE}/auth/google", json={"id_token": "nope"})
    other_origin = client.post(
        f"{BASE}/auth/google", json={"id_token": "ok:x"}, headers={"Origin": "https://evil.test"}
    )
    for response in (bad, other_origin):
        assert response.status_code == 401
        assert response.json()["code"] == "INVALID_CREDENTIALS"


def test_login_validation_errors_use_error_shape(client):
    missing = client.post(f"{BASE}/auth/google", json={})
    extra = client.post(f"{BASE}/auth/google", json={"id_token": "ok:x", "secret": "s"})

    assert missing.status_code == 422
    assert missing.json() == {
        "code": "VALIDATION_ERROR",
        "message": "id_token is invalid",
        "fields": {"id_token": "REQUIRED"},
    }
    assert extra.json()["fields"] == {"secret": "INVALID_FORMAT"}
    # 받은 값을 되돌려 주지 않는다
    assert "ok:x" not in extra.text


def test_login_rate_limit_returns_retry_after(client):
    settings = get_settings()
    saved = settings.rate_login_ip
    settings.rate_login_ip = 2
    try:
        codes = [
            client.post(f"{BASE}/auth/google", json={"id_token": "bad"}).status_code
            for _ in range(3)
        ]
        limited = client.post(f"{BASE}/auth/google", json={"id_token": "ok:x"})
    finally:
        settings.rate_login_ip = saved
    assert codes == [401, 401, 429]
    assert limited.status_code == 429
    assert limited.json()["code"] == "RATE_LIMITED"
    assert int(limited.headers["retry-after"]) >= 1


def test_logout_deletes_session_and_clears_cookie(client, db):
    login(client)
    response = client.post(f"{BASE}/auth/logout")

    assert response.status_code == 204
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert db.scalar(select(LoginSession)) is None
    assert client.get(f"{BASE}/me").status_code == 401
    # 세션이 없어도 204
    assert client.post(f"{BASE}/auth/logout").status_code == 204


def test_logout_rejects_other_origin(client):
    response = client.post(f"{BASE}/auth/logout", headers={"Origin": "https://evil.test"})
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"


def test_me_requires_session(client):
    response = client.get(f"{BASE}/me")
    assert response.status_code == 401
    assert response.json() == {"code": "UNAUTHORIZED", "message": "login required"}


def test_errors_without_fields_omit_the_key(client):
    # fields는 선택 칸이고 null로 보내지 않는다(openapi.yaml Error)
    responses = [
        client.get(f"{BASE}/me"),
        client.post(f"{BASE}/auth/google", json={"id_token": "nope"}),
        client.get(f"{BASE}/games/no-such-game/leaderboard"),
    ]
    for response in responses:
        assert response.status_code in (401, 404)
        assert set(response.json()) == {"code", "message"}


def _nickname(client, value):
    return client.put(f"{BASE}/me/nickname", json={"nickname": value})


def test_nickname_is_normalized_and_set_once(client):
    login(client)
    saved = _nickname(client, "  테스트냥01 ")
    assert saved.status_code == 200
    assert saved.json()["nickname"] == "테스트냥01"
    assert client.get(f"{BASE}/me").json()["nickname"] == "테스트냥01"
    again = _nickname(client, "다른이름")
    assert again.status_code == 409
    assert again.json()["code"] == "NICKNAME_ALREADY_SET"


def test_nickname_reasons(client, db):
    add_opponent(db, name="베테랑 고양이")
    login(client)
    cases = {
        "": "REQUIRED",
        "   ": "REQUIRED",
        "가": "TOO_SHORT",
        "가" * 13: "TOO_LONG",
        "가" * 65: "TOO_LONG",
        "냥 이": "INVALID_FORMAT",
        "ㄱㄴ": "INVALID_FORMAT",
        "nick!": "INVALID_FORMAT",
        "SuperAdmin": "RESERVED",
        "AI냥": "RESERVED",
        "베테랑고양이": "RESERVED",
    }
    for value, reason in cases.items():
        response = _nickname(client, value)
        assert response.status_code == 422, value
        assert response.json()["code"] == "VALIDATION_ERROR"
        assert response.json()["fields"] == {"nickname": reason}, value


def test_nickname_taken_ignores_latin_case(client, make_client):
    login(client, "sub-1")
    assert _nickname(client, "CatOne").status_code == 200
    other = make_client()
    login(other, "sub-2")
    taken = _nickname(other, "catone")
    assert taken.status_code == 409
    assert taken.json()["code"] == "NICKNAME_TAKEN"


def test_nickname_nfc_normalization(client):
    login(client)
    decomposed = "\u1112\u1161\u11ab\u1100\u1173\u11af"  # 한글(자모 분리형)
    response = _nickname(client, decomposed)
    assert response.status_code == 200
    assert response.json()["nickname"] == "한글"


def test_login_stores_email_hmac_and_fails_loudly_without_key(client, db, monkeypatch):
    """키가 없으면 HMAC만 빠진 회원을 만들지 않고 로그인 전체가 실패한다(SEC-33-12)."""
    login(client, "sub-hmac")
    saved = db.scalar(select(User).where(User.google_sub == "sub-hmac"))
    assert saved is not None and len(saved.email_hmac or "") == 64

    monkeypatch.setattr(get_settings(), "email_hmac_key", "")
    monkeypatch.setattr("game_cat_api.settings_check.check_required_settings", lambda _: None)
    refused = client.post(f"{BASE}/auth/google", json={"id_token": "ok:sub-no-key"})

    assert refused.status_code == 500
    assert db.scalar(select(User).where(User.google_sub == "sub-no-key")) is None
