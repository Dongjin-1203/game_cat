"""대조 검사기 시험용 합성 FastAPI 앱. 실제 서비스 코드가 아니다.

실제 `openapi.yaml`의 엔드포인트 3개(`GET /me`, `PUT /me/nickname`, `GET /games/{game_id}/opponents`)를
명세 모양대로 선언한다. `build_app(broken=...)`으로 한 군데만 어긋나게 만들어 검사기가 잡는지 본다.
라우트는 호출하지 않으므로 본문은 비워 둔다(문서 모양만 쓴다).

`from __future__ import annotations`를 쓰지 않는다. 라우트 인자 타입을 `build_app` 안의 지역 변수로
고르는데, 주석이 문자열로 바뀌면 FastAPI가 그 지역 변수를 찾지 못한다.
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, Depends, FastAPI, Path
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, ConfigDict, Field
from pydantic.json_schema import SkipJsonSchema

BROKEN_CASES = (
    "extra_field",  # 응답에 명세에 없는 필드
    "not_nullable",  # null 허용 필드를 null 불가로
    "int_type",  # number 필드를 integer로
    "enum_value",  # enum 값 하나 빠짐
    "param_type",  # 경로 변수 타입
    "extra_param",  # 명세에 없는 쿼리 파라미터
    "no_security",  # 회원 API의 인증 빠짐
    "content_type",  # 응답 content-type
    "allow_extra",  # 요청 본문의 additionalProperties
    "default_422",  # FastAPI 기본 422를 그대로 둠
    "extra_route",  # 명세에 없는 엔드포인트
)


class ErrorCode(StrEnum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNAUTHORIZED = "UNAUTHORIZED"
    NOT_FOUND = "NOT_FOUND"
    RATE_LIMITED = "RATE_LIMITED"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    INVALID_CREDENTIALS = "INVALID_CREDENTIALS"
    NICKNAME_TAKEN = "NICKNAME_TAKEN"
    NICKNAME_ALREADY_SET = "NICKNAME_ALREADY_SET"
    GUEST_ALREADY_LINKED = "GUEST_ALREADY_LINKED"
    GUEST_MIGRATION_EXPIRED = "GUEST_MIGRATION_EXPIRED"
    MATCH_OWNER_MISMATCH = "MATCH_OWNER_MISMATCH"
    MATCH_ALREADY_RECORDED = "MATCH_ALREADY_RECORDED"
    RULES_OUTDATED = "RULES_OUTDATED"
    REPLAY_REJECTED = "REPLAY_REJECTED"
    ACCOUNT_MISMATCH = "ACCOUNT_MISMATCH"


class FieldReason(StrEnum):
    REQUIRED = "REQUIRED"
    TOO_SHORT = "TOO_SHORT"
    TOO_LONG = "TOO_LONG"
    INVALID_FORMAT = "INVALID_FORMAT"
    TOO_LARGE = "TOO_LARGE"
    UNKNOWN = "UNKNOWN"
    NOT_ALLOWED = "NOT_ALLOWED"
    RESERVED = "RESERVED"
    MISMATCH = "MISMATCH"
    UNSUPPORTED_VERSION = "UNSUPPORTED_VERSION"


class Difficulty(StrEnum):
    EASY = "easy"
    NORMAL = "normal"
    HARD = "hard"
    CHAMPION = "champion"


class ShortDifficulty(StrEnum):
    EASY = "easy"
    NORMAL = "normal"
    HARD = "hard"


class Algorithm(StrEnum):
    DQN = "dqn"


class Error(BaseModel):
    code: ErrorCode
    message: str
    # 선택 필드지만 null은 아니다. `| None`을 쓰면 null 허용으로 바뀌므로 문서에서 None을 뺀다.
    fields: dict[str, FieldReason] | SkipJsonSchema[None] = None


class User(BaseModel):
    user_id: UUID
    nickname: str | None


class UserNotNullable(BaseModel):
    user_id: UUID
    nickname: str


class UserWithExtra(User):
    email: str


class NicknameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nickname: str = Field(max_length=64)


class NicknameRequestLoose(BaseModel):
    nickname: str = Field(max_length=64)


class OpponentModel(BaseModel):
    url: str
    layers: list[list[int]]
    rules_version: int
    obs_size: int
    num_actions: int
    frame_skip: int
    temperature: float
    reaction_delay: int


class OpponentModelIntTemperature(OpponentModel):
    temperature: int  # type: ignore[assignment]


def _opponent_models(broken: str | None) -> type[BaseModel]:
    model_cls = OpponentModelIntTemperature if broken == "int_type" else OpponentModel
    difficulty_cls = ShortDifficulty if broken == "enum_value" else Difficulty

    class Opponent(BaseModel):
        opponent_id: str
        name: str
        difficulty: difficulty_cls  # type: ignore[valid-type]
        algorithm: Algorithm
        tagline: str
        character_key: str
        elo: int | None
        deployed_at: datetime
        model: model_cls  # type: ignore[valid-type]

    class OpponentList(BaseModel):
        items: list[Opponent]

    return OpponentList


def _errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    return {code: {"model": Error, "description": "오류"} for code in codes}


def build_app(broken: str | None = None) -> FastAPI:
    """명세와 같은 합성 앱. `broken`을 주면 그 한 군데만 명세와 다르게 만든다."""
    if broken is not None and broken not in BROKEN_CASES:
        raise ValueError(f"모르는 broken 값: {broken}")
    app = FastAPI(title="contract", version="0")
    router = APIRouter(prefix="/api/v1")
    session = APIKeyCookie(name="__Host-gc_session", scheme_name="sessionCookie", auto_error=False)
    auth = [] if broken == "no_security" else [Depends(session)]

    user_model = {"extra_field": UserWithExtra, "not_nullable": UserNotNullable}.get(broken, User)

    @router.get("/me", response_model=user_model, responses=_errors(401, 500), dependencies=auth)
    def get_me() -> None: ...

    nickname_model = NicknameRequestLoose if broken == "allow_extra" else NicknameRequest
    nickname_errors = _errors(401, 409, 429, 500)
    if broken != "default_422":
        nickname_errors |= _errors(422)

    @router.put("/me/nickname", response_model=User, responses=nickname_errors, dependencies=auth)
    def set_nickname(body: Annotated[nickname_model, Body()]) -> None: ...  # type: ignore[valid-type]

    game_id_type: Any = int if broken == "param_type" else str
    opponents_extra: dict[str, Any] = {}
    if broken == "content_type":
        opponents_extra["responses"] = {
            200: {"content": {"text/plain": {"schema": {"type": "string"}}}},
            **_errors(404, 422, 500),
        }
        opponents_extra["response_model"] = None
        opponents_extra["response_class"] = _plain_text_response()
    else:
        opponents_extra["responses"] = _errors(404, 422, 500)
        opponents_extra["response_model"] = _opponent_models(broken)

    if broken == "extra_param":

        @router.get("/games/{game_id}/opponents", **opponents_extra)
        def list_opponents_extra(
            game_id: Annotated[game_id_type, Path()],  # type: ignore[valid-type]
            limit: int | None = None,
        ) -> None: ...

    else:

        @router.get("/games/{game_id}/opponents", **opponents_extra)
        def list_opponents(
            game_id: Annotated[game_id_type, Path()],  # type: ignore[valid-type]
        ) -> None: ...

    if broken == "extra_route":

        @router.get("/admin/stats")
        def admin_stats() -> None: ...

    app.include_router(router)
    return app


def _plain_text_response() -> Any:
    from fastapi.responses import PlainTextResponse

    return PlainTextResponse
