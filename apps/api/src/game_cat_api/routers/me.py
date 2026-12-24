"""회원 본인 정보, 닉네임, 계정 삭제 (H-01, L-02, 계정 화면)."""

from __future__ import annotations

import logging
import re
import unicodedata

from fastapi import APIRouter, Request, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from game_cat_api import ratelimit
from game_cat_api.config import get_settings
from game_cat_api.db import DbSession
from game_cat_api.deletion import delete_account
from game_cat_api.docs import CLEAR_SESSION_COOKIE, SESSION, errors, required_body
from game_cat_api.docs import security as sec
from game_cat_api.errors import ApiError, validation_error
from game_cat_api.models import AiModel
from game_cat_api.models import User as UserRow
from game_cat_api.schemas import DeleteConfirmRequest, NicknameRequest, User
from game_cat_api.security import clear_session_cookie, require_origin, require_user, utcnow

logger = logging.getLogger("game_cat_api")

router = APIRouter(tags=["me"])

NICKNAME_RE = re.compile(r"[가-힣A-Za-z0-9]{2,12}")
# AI 상대 이름은 DB에서 더한다(back-model.md 3절 닉네임 예약어).
RESERVED_WORDS = ("ai", "운영자", "관리자", "admin", "gamecat")


def nickname_key(value: str) -> str:
    return "".join(value.split()).lower()


def normalize_nickname(raw: str) -> str:
    """앞뒤 공백을 지우고 NFC로 바꾼 뒤 형식을 본다. 틀리면 VALIDATION_ERROR(사유 하나)."""
    value = unicodedata.normalize("NFC", raw.strip())
    if not value:
        raise validation_error("nickname", "REQUIRED", "nickname is required")
    if len(value) < 2:
        raise validation_error("nickname", "TOO_SHORT", "nickname must be 2-12 characters")
    if len(value) > 12:
        raise validation_error("nickname", "TOO_LONG", "nickname must be 2-12 characters")
    if not NICKNAME_RE.fullmatch(value):
        raise validation_error(
            "nickname", "INVALID_FORMAT", "nickname allows hangul, latin letters and digits only"
        )
    return value


def reserved_words(db: Session) -> list[str]:
    names = db.scalars(select(AiModel.name).distinct()).all()
    words = {nickname_key(w) for w in (*RESERVED_WORDS, *names)}
    return sorted(w for w in words if w)


@router.get(
    "/me",
    operation_id="getMe",
    summary="로그인 상태 확인 (앱 공통, H-01 인사말)",
    response_model=User,
    responses={200: {"description": "회원 정보"}, **errors(401, 500)},
    openapi_extra=sec(SESSION),
)
def get_me(request: Request, db: DbSession) -> User:
    _, user = require_user(request, db)
    return User(user_id=user.user_id, nickname=user.nickname)


def require_confirm(body: DeleteConfirmRequest | None, user: UserRow) -> None:
    """화면이 확인한 계정이 지금 세션의 계정인지 본다. 다른 탭에서 계정이 바뀌었으면 지우지 않는다."""
    if body is None:
        # 본문이 아예 없으면 스키마 검사를 거치지 않으므로 여기서 같은 오류를 낸다.
        fields = {"confirm": "REQUIRED", "user_id": "REQUIRED"}
        raise ApiError(422, "VALIDATION_ERROR", "confirm is required", fields)
    if body.user_id != user.user_id:
        raise ApiError(409, "ACCOUNT_MISMATCH", "user_id does not match the logged-in account")


@router.delete(
    "/me",
    operation_id="deleteMe",
    summary="계정 삭제 (계정 화면)",
    status_code=204,
    response_class=Response,
    responses={
        204: {
            "description": "계정 삭제 완료(본문 없음). 세션 쿠키를 지운다.",
            "headers": CLEAR_SESSION_COOKIE,
        },
        **errors(401, 409, 422, 429, 500),
    },
    openapi_extra=required_body(sec(SESSION)),
)
def delete_me(request: Request, db: DbSession, body: DeleteConfirmRequest = None) -> Response:  # type: ignore[assignment]
    require_origin(request)
    _, user = require_user(request, db)
    require_confirm(body, user)
    settings = get_settings()
    ratelimit.hit(
        db, f"delete:user:{user.user_id}", settings.rate_delete_user, settings.rate_hour_window
    )
    deleted = delete_account(db, user.user_id)
    logger.info("account deleted matches=%d replays=%d", deleted.matches, deleted.replays)
    response = Response(status_code=204)
    clear_session_cookie(response)
    return response


@router.put(
    "/me/nickname",
    operation_id="setNickname",
    summary="닉네임 정하기 (L-02)",
    response_model=User,
    responses={
        200: {"description": "저장 완료. `GET /me`와 같은 본문."},
        **errors(401, 409, 422, 429, 500),
    },
    openapi_extra=sec(SESSION),
)
def set_nickname(body: NicknameRequest, request: Request, db: DbSession) -> User:
    require_origin(request)
    _, user = require_user(request, db)
    settings = get_settings()
    ratelimit.hit(
        db, f"nickname:user:{user.user_id}", settings.rate_nickname_user, settings.rate_hour_window
    )
    if user.nickname is not None:
        raise ApiError(409, "NICKNAME_ALREADY_SET", "nickname is already set")
    value = normalize_nickname(body.nickname)
    key = nickname_key(value)
    if any(word in key for word in reserved_words(db)):
        raise validation_error("nickname", "RESERVED", "nickname is reserved")
    taken = db.scalar(select(func.count()).where(UserRow.nickname_key == key))
    if taken:
        raise ApiError(409, "NICKNAME_TAKEN", "nickname is already taken")
    user.nickname = value
    user.nickname_key = key
    user.updated_at = utcnow()
    try:
        db.commit()
    except IntegrityError:
        # 동시에 같은 닉네임을 정한 요청은 유일 제약이 막는다.
        db.rollback()
        raise ApiError(409, "NICKNAME_TAKEN", "nickname is already taken") from None
    return User(user_id=user.user_id, nickname=user.nickname)
