"""세션·게스트 쿠키, 토큰 해시, Origin 확인, 클라이언트 IP.

- 토큰 원문은 쿠키에만 있고 DB에는 SHA-256만 저장한다(back-model.md 2절 sessions·guests).
- 쿠키는 `__Host-` 접두어, httpOnly, Secure, SameSite=Lax, Path=/ (auth-review.md 2절).
- 회원 식별은 세션 쿠키에서만 얻는다. 경로·쿼리·본문으로 user_id나 게스트 값을 받지 않는다.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from game_cat_api.config import get_settings
from game_cat_api.errors import ApiError, unauthorized
from game_cat_api.models import Guest, LoginSession, User

SESSION_COOKIE = "__Host-gc_session"
GUEST_COOKIE = "__Host-gc_guest"
SESSION_DAYS = 30
SESSION_MAX_AGE = SESSION_DAYS * 24 * 60 * 60
GUEST_MAX_AGE = 365 * 24 * 60 * 60
CLAIM_WINDOW = timedelta(minutes=10)


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def email_hmac(email: str) -> tuple[str, int]:
    """검증된 이메일의 HMAC-SHA256과 키 버전. 원문은 어디에도 저장하지 않는다.

    키가 없으면 조용히 건너뛰지 않고 멈춘다(SEC-33-12).
    """
    settings = get_settings()
    if not (settings.email_hmac_key or "").strip():
        raise RuntimeError("EMAIL_HMAC_KEY가 없습니다")
    digest = hmac.new(
        settings.email_hmac_key.encode("utf-8"),
        email.strip().lower().encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return digest, settings.email_hmac_key_version


def _set_cookie(response: Response, name: str, value: str, max_age: int) -> None:
    response.set_cookie(
        name, value, max_age=max_age, path="/", secure=True, httponly=True, samesite="lax"
    )


def set_session_cookie(response: Response, token: str) -> None:
    _set_cookie(response, SESSION_COOKIE, token, SESSION_MAX_AGE)


def clear_session_cookie(response: Response) -> None:
    _set_cookie(response, SESSION_COOKIE, "", 0)


def set_guest_cookie(response: Response, token: str) -> None:
    _set_cookie(response, GUEST_COOKIE, token, GUEST_MAX_AGE)


def clear_guest_cookie(response: Response) -> None:
    _set_cookie(response, GUEST_COOKIE, "", 0)


def client_ip(request: Request) -> str:
    """신뢰 프록시가 붙인 X-Forwarded-For에서 오른쪽부터 홉 수만큼 센 값. 홉 0이면 소켓 주소."""
    hops = get_settings().trusted_proxy_hops
    if hops > 0:
        chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",")]
        chain = [p for p in chain if p]
        if len(chain) >= hops:
            return chain[-hops]
    return request.client.host if request.client else "unknown"


def origin_allowed(request: Request) -> bool:
    origin = request.headers.get("origin")
    return origin is not None and origin in get_settings().origin_list


def require_origin(request: Request) -> None:
    """상태를 바꾸는 요청(POST·PUT·DELETE)의 Origin 확인. 로그인은 따로 INVALID_CREDENTIALS로 답한다."""
    if not origin_allowed(request):
        raise unauthorized("origin is not allowed")


@dataclass
class Auth:
    """요청의 세션 상태. `present`는 세션 쿠키가 왔는지, `session`은 유효한 세션."""

    present: bool
    session: LoginSession | None
    user: User | None


def load_session(request: Request, db: Session) -> Auth:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return Auth(present=False, session=None, user=None)
    row = db.get(LoginSession, hash_token(token))
    if row is None or row.expires_at <= utcnow():
        return Auth(present=True, session=None, user=None)
    user = db.get(User, row.user_id)
    return Auth(present=True, session=row if user else None, user=user)


def require_user(request: Request, db: Session) -> tuple[LoginSession, User]:
    auth = load_session(request, db)
    if auth.session is None or auth.user is None:
        raise unauthorized()
    return auth.session, auth.user


def load_guest(request: Request, db: Session, *, keep: bool = False) -> Guest | None:
    """게스트 쿠키의 게스트. `keep`이면 커밋할 때까지 다른 요청이 이 행을 지우지 못하게 잠근다."""
    token = request.cookies.get(GUEST_COOKIE)
    if not token:
        return None
    query = select(Guest).where(Guest.token_hash == hash_token(token))
    if keep:
        query = query.with_for_update(read=True, key_share=True)
    return db.scalar(query)


def create_guest(db: Session) -> tuple[Guest, str]:
    token = new_token()
    guest = Guest(guest_id=uuid.uuid4(), token_hash=hash_token(token), created_at=utcnow())
    db.add(guest)
    return guest, token


def create_session(db: Session, user: User, claim_guest: Guest | None) -> str:
    token = new_token()
    now = utcnow()
    db.add(
        LoginSession(
            token_hash=hash_token(token),
            user_id=user.user_id,
            claim_guest_id=claim_guest.guest_id if claim_guest else None,
            created_at=now,
            expires_at=now + timedelta(days=SESSION_DAYS),
        )
    )
    return token


def rate_limited(retry_after: int) -> ApiError:
    return ApiError(
        429,
        "RATE_LIMITED",
        "too many requests",
        headers={"Retry-After": str(max(1, retry_after))},
    )
