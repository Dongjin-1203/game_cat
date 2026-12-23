"""구글 ID 토큰 검증. 테스트는 실제 호출 없이 `app.dependency_overrides`로 가짜 검증기를 넣는다."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from game_cat_api.config import get_settings


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str | None
    email_verified: bool


class InvalidGoogleToken(Exception):
    """검증 실패. 사유는 나누지 않는다(401 INVALID_CREDENTIALS 하나)."""


class GoogleVerifier(Protocol):
    def verify(self, id_token: str) -> GoogleIdentity: ...


class GoogleLibraryVerifier:
    """google-auth 라이브러리로 서명·`aud`·`iss`·`exp`를 확인한다."""

    def verify(self, id_token: str) -> GoogleIdentity:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token as google_id_token

        client_id = get_settings().google_client_id
        if not client_id:
            raise InvalidGoogleToken("GOOGLE_CLIENT_ID is not configured")
        try:
            claims = google_id_token.verify_oauth2_token(
                id_token, google_requests.Request(), client_id
            )
        except Exception as exc:  # 라이브러리는 ValueError 외에도 전송 오류를 낸다
            raise InvalidGoogleToken("verification failed") from exc
        if claims.get("iss") not in {"accounts.google.com", "https://accounts.google.com"}:
            raise InvalidGoogleToken("unexpected issuer")
        sub = claims.get("sub")
        if not sub:
            raise InvalidGoogleToken("missing sub")
        return GoogleIdentity(
            sub=str(sub),
            email=claims.get("email"),
            email_verified=bool(claims.get("email_verified")),
        )


def get_google_verifier() -> GoogleVerifier:
    return GoogleLibraryVerifier()
