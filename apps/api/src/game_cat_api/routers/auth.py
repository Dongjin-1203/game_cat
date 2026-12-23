"""로그인·로그아웃 (L-01, 상단바)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select

from game_cat_api import ratelimit
from game_cat_api.config import get_settings
from game_cat_api.db import DbSession
from game_cat_api.docs import ANON, CLEAR_SESSION_COOKIE, SESSION, SET_SESSION_COOKIE, errors
from game_cat_api.docs import security as sec
from game_cat_api.errors import ApiError, unauthorized
from game_cat_api.google_auth import GoogleVerifier, InvalidGoogleToken, get_google_verifier
from game_cat_api.models import LoginSession, User
from game_cat_api.schemas import LoginRequest, LoginResponse
from game_cat_api.schemas import User as UserOut
from game_cat_api.security import (
    SESSION_COOKIE,
    clear_session_cookie,
    client_ip,
    create_session,
    email_hmac,
    hash_token,
    load_guest,
    origin_allowed,
    set_session_cookie,
    utcnow,
)

router = APIRouter(tags=["auth"])


def _invalid_credentials() -> ApiError:
    return ApiError(401, "INVALID_CREDENTIALS", "google id token could not be verified")


@router.post(
    "/auth/google",
    operation_id="loginWithGoogle",
    summary="구글 ID 토큰으로 로그인 (L-01)",
    response_model=LoginResponse,
    responses={
        200: {"description": "로그인 성공. 새 세션 쿠키를 준다.", "headers": SET_SESSION_COOKIE},
        **errors(401, 422, 429, 500),
    },
    openapi_extra=sec(),
)
def login_with_google(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    verifier: Annotated[GoogleVerifier, Depends(get_google_verifier)],
) -> LoginResponse:
    # 로그인 CSRF: 허용 출처와 JSON 본문만 받는다(auth-review.md 2절). 사유는 나누지 않는다.
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if not origin_allowed(request) or content_type != "application/json":
        raise _invalid_credentials()
    settings = get_settings()
    ratelimit.hit(
        db, f"login:ip:{client_ip(request)}", settings.rate_login_ip, settings.rate_login_window
    )
    try:
        identity = verifier.verify(body.id_token)
    except InvalidGoogleToken:
        raise _invalid_credentials() from None

    now = utcnow()
    user = db.scalar(select(User).where(User.google_sub == identity.sub))
    is_new = user is None
    if user is None:
        user = User(user_id=uuid.uuid4(), google_sub=identity.sub, terms_accepted_at=now)
        db.add(user)
    if identity.email and identity.email_verified:
        hashed = email_hmac(identity.email)
        if hashed is not None:
            user.email_hmac, user.email_hmac_key_version = hashed
    user.updated_at = now
    db.flush()

    guest = load_guest(request, db)
    claim = guest if guest is not None and guest.linked_user_id is None else None
    token = create_session(db, user, claim)
    db.commit()
    set_session_cookie(response, token)
    return LoginResponse(
        user=UserOut(user_id=user.user_id, nickname=user.nickname), is_new_user=is_new
    )


@router.post(
    "/auth/logout",
    operation_id="logout",
    summary="로그아웃 (상단바 아바타 메뉴)",
    status_code=204,
    response_class=Response,
    responses={
        204: {
            "description": "로그아웃 완료(본문 없음). 세션 쿠키를 지운다.",
            "headers": CLEAR_SESSION_COOKIE,
        },
        **errors(401, 500),
    },
    openapi_extra=sec(ANON, SESSION),
)
def logout(request: Request, db: DbSession) -> Response:
    if not origin_allowed(request):
        raise unauthorized("origin is not allowed")
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        row = db.get(LoginSession, hash_token(token))
        if row is not None:
            db.delete(row)
            db.commit()
    response = Response(status_code=204)
    clear_session_cookie(response)
    return response
