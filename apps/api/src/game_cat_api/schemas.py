"""요청·응답 모델. 이름과 모양은 openapi.yaml components/schemas와 같다."""

from __future__ import annotations

import base64
import binascii
import re
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema
from pydantic_core import PydanticCustomError

MAX_REPLAY_FRAMES = 108_000
GAME_ID_PATTERN = "^[a-z0-9-]+$"
GAME_ID_RE = re.compile(GAME_ID_PATTERN)

Difficulty = Literal["easy", "normal", "hard", "champion"]
Algorithm = Literal["dqn"]
UserSide = Literal["left"]
FinishedMatchStatus = Literal["completed", "forfeit"]
MatchOutcome = Literal["win", "loss"]
EndReason = Literal["completed", "forfeit"]
MatchResultFilter = Literal["all", "win", "loss"]
LeaderboardFilter = Literal["all", "user", "ai"]
Rate = Annotated[float | None, Field(ge=0, le=1)]


class _Request(BaseModel):
    # 모르는 칸은 그 칸 이름에 INVALID_FORMAT(openapi.yaml Error 설명)
    model_config = ConfigDict(extra="forbid")


ErrorCode = Literal[
    "VALIDATION_ERROR",
    "UNAUTHORIZED",
    "NOT_FOUND",
    "RATE_LIMITED",
    "INTERNAL_ERROR",
    "INVALID_CREDENTIALS",
    "NICKNAME_TAKEN",
    "NICKNAME_ALREADY_SET",
    "GUEST_ALREADY_LINKED",
    "GUEST_MIGRATION_EXPIRED",
    "MATCH_OWNER_MISMATCH",
    "MATCH_ALREADY_RECORDED",
    "RULES_OUTDATED",
    "REPLAY_REJECTED",
    "ACCOUNT_MISMATCH",
]
FieldReason = Literal[
    "REQUIRED",
    "TOO_SHORT",
    "TOO_LONG",
    "INVALID_FORMAT",
    "TOO_LARGE",
    "UNKNOWN",
    "NOT_ALLOWED",
    "RESERVED",
    "MISMATCH",
    "UNSUPPORTED_VERSION",
]


class Error(BaseModel):
    code: ErrorCode
    message: str
    # 선택 칸이고 null은 보내지 않는다(없으면 본문에서 뺀다, errors.error_body)
    fields: dict[str, FieldReason] | SkipJsonSchema[None] = None


# --- 인증·회원 ---


class LoginRequest(_Request):
    id_token: str


class User(BaseModel):
    user_id: uuid.UUID
    nickname: str | None


class LoginResponse(BaseModel):
    user: User
    is_new_user: bool


class NicknameRequest(_Request):
    nickname: str = Field(max_length=64)


class DeleteConfirmRequest(_Request):
    confirm: Literal[True]
    # 화면이 확인한 계정. 세션의 계정과 대조만 하고, 지울 계정을 고르는 데 쓰지 않는다.
    user_id: uuid.UUID

    @model_validator(mode="before")
    @classmethod
    def _object_only(cls, value: Any) -> Any:
        # 본문이 객체가 아니면 모든 칸이 없는 것과 같다.
        return value if isinstance(value, dict) else {}

    @field_validator("confirm", mode="before")
    @classmethod
    def _must_be_true(cls, value: Any) -> Any:
        # "true"나 1은 확인으로 보지 않는다.
        if value is not True:
            raise PydanticCustomError("gc_required", "confirm must be true")
        return value


class GuestSummary(BaseModel):
    match_count: int = Field(ge=0)


class GuestClaimGame(BaseModel):
    game_id: str
    migrated_count: int = Field(ge=0)
    elo: int
    rated_match_count: int = Field(ge=0)
    best_survived_ms: int | None = Field(ge=0)


class GuestClaimResponse(BaseModel):
    migrated_count: int = Field(ge=0)
    games: list[GuestClaimGame]


# --- 상대 ---


class OpponentModel(BaseModel):
    url: str
    layers: list[list[int]]
    rules_version: int
    obs_size: int
    num_actions: int
    frame_skip: int = Field(ge=1)
    temperature: float = Field(ge=0)
    reaction_delay: int = Field(ge=0)


class Opponent(BaseModel):
    opponent_id: str
    name: str
    difficulty: Difficulty
    algorithm: Algorithm
    tagline: str
    character_key: str
    elo: int | None
    deployed_at: datetime
    model: OpponentModel


class OpponentList(BaseModel):
    items: list[Opponent]


class OpponentRef(BaseModel):
    opponent_id: str
    name: str
    difficulty: Difficulty
    algorithm: Algorithm


# --- 경기 ---


class MatchStartRequest(_Request):
    opponent_id: str


class MatchStartResponse(BaseModel):
    game_id: str
    match_id: uuid.UUID
    seed: int
    started_at: datetime
    user_side: UserSide
    opponent: OpponentRef


class Replay(BaseModel):
    game_id: str
    version: int = Field(ge=1)
    rules_version: int
    seed: int
    inputs: str

    @field_validator("game_id")
    @classmethod
    def _game_id_format(cls, value: str) -> str:
        if not GAME_ID_RE.fullmatch(value):
            raise PydanticCustomError("gc_invalid_format", "game_id has an invalid format")
        return value

    @field_validator("inputs")
    @classmethod
    def _inputs_base64(cls, value: str) -> str:
        try:
            raw = base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError):
            raise PydanticCustomError("gc_invalid_format", "inputs must be base64") from None
        if len(raw) > MAX_REPLAY_FRAMES:
            raise PydanticCustomError("gc_too_long", "replay is longer than 108000 frames")
        return value

    def input_bytes(self) -> bytes:
        return base64.b64decode(self.inputs, validate=True)


class MatchResultRequest(_Request):
    end_reason: EndReason
    rules_version: int
    replay: Replay


class MatchRecord(BaseModel):
    won: bool
    survived_ms: int | None = Field(ge=0)
    user_score: int = Field(ge=0)
    ai_score: int = Field(ge=0)


class EloChange(BaseModel):
    before: int
    after: int
    delta: int


class MatchResult(BaseModel):
    game_id: str
    match_id: uuid.UUID
    status: FinishedMatchStatus
    result: MatchOutcome
    started_at: datetime
    duration_ms: int = Field(ge=0)
    user_side: UserSide
    record: MatchRecord
    is_best_survival: bool
    elo: EloChange | None


# --- 전적·리플레이 ---


class MyStats(BaseModel):
    game_id: str
    elo: int
    elo_delta_last: int | None
    rated_match_count: int = Field(ge=0)
    wins: int = Field(ge=0)
    losses: int = Field(ge=0)
    forfeits: int = Field(ge=0)
    win_rate: Rate
    recent10_win_rate: Rate
    current_streak: int = Field(ge=0)
    best_streak: int = Field(ge=0)
    best_survived_ms: int | None = Field(ge=0)


class MyMatchItem(BaseModel):
    match_id: uuid.UUID
    started_at: datetime
    opponent: OpponentRef
    status: FinishedMatchStatus
    result: MatchOutcome
    record: MatchRecord
    elo_delta: int | None
    migrated_from_guest: bool
    replay_available: bool


class MyMatchList(BaseModel):
    items: list[MyMatchItem]
    next_cursor: str | None


class ReplayView(BaseModel):
    game_id: str
    match_id: uuid.UUID
    started_at: datetime
    opponent: OpponentRef
    status: FinishedMatchStatus
    result: MatchOutcome
    user_side: UserSide
    record: MatchRecord
    frames: int = Field(ge=0)
    point_frames: list[int]
    replay: Replay


# --- 리더보드 ---


class LeaderboardUser(BaseModel):
    nickname: str
    rated_match_count: int = Field(ge=5)
    win_rate: Rate
    best_survived_ms: int | None = Field(ge=0)
    has_won_vs_ai: bool


class LeaderboardAi(BaseModel):
    opponent_id: str
    name: str
    difficulty: Difficulty
    algorithm: Algorithm
    user_win_rate: Rate
    deployed_at: datetime


class LeaderboardUserRow(BaseModel):
    rank: int = Field(ge=1)
    kind: Literal["user"]
    elo: int
    is_me: bool
    user: LeaderboardUser


class LeaderboardAiRow(BaseModel):
    rank: int = Field(ge=1)
    kind: Literal["ai"]
    elo: int
    is_me: bool
    ai: LeaderboardAi


LeaderboardRow = Annotated[LeaderboardUserRow | LeaderboardAiRow, Field(discriminator="kind")]


class Leaderboard(BaseModel):
    items: list[LeaderboardRow]
    next_cursor: str | None


class LeaderboardAbove(BaseModel):
    kind: Literal["user", "ai"]
    opponent_id: str | None
    name: str
    elo: int
    elo_gap: int | None = Field(ge=0)


class LeaderboardMe(BaseModel):
    game_id: str
    rank: int | None = Field(ge=1)
    elo: int
    rated_match_count: int = Field(ge=0)
    required_matches: Literal[5]
    has_won_vs_ai: bool
    above: LeaderboardAbove | None
