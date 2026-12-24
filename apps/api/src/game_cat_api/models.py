"""DB 테이블. 필드 이름과 규칙은 docs/api/back-model.md 2절을 따른다.

back-model.md 표에 없는 칸(내부용):
- `matches.request_sha256`, `matches.result_response`: 결과 저장 멱등(같은 본문이면 처음 응답 그대로).
- `matches.is_best_survival`: 처음 응답의 최고 기록 여부.
- `training_rallies`: 학습용 익명 사본. `training_pending_*` 셋은 묶음이 찰 때까지 기다리는 곳(training_copy.py).
- `rate_limits`: 호출 제한 계수(DB 한 문장으로 확인·증가, 8절).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


def _now_column() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class Game(Base):
    __tablename__ = "games"

    game_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    rules_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = _now_column()


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    google_sub: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    email_hmac: Mapped[str | None] = mapped_column(String(128))
    email_hmac_key_version: Mapped[int | None] = mapped_column(Integer)
    nickname: Mapped[str | None] = mapped_column(String(12))
    nickname_key: Mapped[str | None] = mapped_column(String(12), unique=True)
    terms_accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = _now_column()
    updated_at: Mapped[datetime] = _now_column()


class LoginSession(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False
    )
    claim_guest_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("guests.guest_id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (Index("ix_sessions_expires_at", "expires_at"),)


class UserGameRating(Base):
    __tablename__ = "user_game_ratings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True
    )
    game_id: Mapped[str] = mapped_column(ForeignKey("games.game_id"), primary_key=True)
    elo: Mapped[float] = mapped_column(Double, nullable=False, default=1000.0)
    rated_match_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    best_survived_ticks: Mapped[int | None] = mapped_column(Integer)
    last_rated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = _now_column()


class Guest(Base):
    __tablename__ = "guests"

    guest_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    linked_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="SET NULL")
    )
    linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AiModel(Base):
    __tablename__ = "ai_models"

    deployment_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    game_id: Mapped[str] = mapped_column(ForeignKey("games.game_id"), nullable=False)
    opponent_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    tagline: Mapped[str] = mapped_column(String(255), nullable=False)
    character_key: Mapped[str] = mapped_column(String(64), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(16), nullable=False)
    algorithm: Mapped[str] = mapped_column(String(16), nullable=False)
    elo: Mapped[float | None] = mapped_column(Double)
    model: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    # MLflow 출처. 공개 manifest에는 없어 상대 등록 명령은 비워 둔다(응답에도 내지 않는다).
    source: Mapped[str | None] = mapped_column(String(255))
    deployed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    retired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        # 한 게임 안에서 현재 배포(retired_at null)는 opponent_id마다 하나.
        Index(
            "uq_ai_models_current",
            "game_id",
            "opponent_id",
            unique=True,
            postgresql_where="retired_at IS NULL",
        ),
    )


class Match(Base):
    __tablename__ = "matches"

    match_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    game_id: Mapped[str] = mapped_column(ForeignKey("games.game_id"), nullable=False)
    deployment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai_models.deployment_id"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.user_id", ondelete="CASCADE")
    )
    guest_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("guests.guest_id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    # 원본 리플레이를 지울 때 비운다(training_copy.py). 그 전에는 늘 값이 있다.
    seed: Mapped[int | None] = mapped_column(BigInteger)
    rules_version: Mapped[int] = mapped_column(Integer, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    submit_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result: Mapped[str | None] = mapped_column(String(8))
    user_score: Mapped[int | None] = mapped_column(Integer)
    ai_score: Mapped[int | None] = mapped_column(Integer)
    # 랠리 순서별 득점자: 유저 "1", AI "0"
    rally_results: Mapped[str | None] = mapped_column(Text)
    point_frames: Mapped[list[int] | None] = mapped_column(ARRAY(Integer))
    frames: Mapped[int | None] = mapped_column(Integer)
    survived_ticks: Mapped[int | None] = mapped_column(Integer)
    user_side: Mapped[str] = mapped_column(String(8), nullable=False, default="left")
    ai_elo_at_match: Mapped[float | None] = mapped_column(Double)
    user_elo_before: Mapped[float | None] = mapped_column(Double)
    user_elo_after: Mapped[float | None] = mapped_column(Double)
    replay_version: Mapped[int | None] = mapped_column(Integer)
    replay_key: Mapped[str | None] = mapped_column(String(255))
    replay_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_best_survival: Mapped[bool | None] = mapped_column(Boolean)
    request_sha256: Mapped[str | None] = mapped_column(String(64))
    result_response: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    __table_args__ = (
        Index("ix_matches_user_game_started", "user_id", "game_id", "started_at"),
        Index("ix_matches_guest", "guest_id"),
        Index("ix_matches_status_deadline", "status", "submit_deadline"),
    )


class _RallyColumns:
    """랠리 하나를 코어로 재현하는 데 필요한 값. 원본 경기를 가리키는 값과 시각·순서는 두지 않는다."""

    sample_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    game_id: Mapped[str] = mapped_column(String(32), nullable=False)
    rules_version: Mapped[int] = mapped_column(Integer, nullable=False)
    opponent_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # 서브한 쪽과 득점한 쪽: user(P1) 또는 ai(P2)
    server: Mapped[str] = mapped_column(String(4), nullable=False)
    serve_vx: Mapped[int] = mapped_column(Integer, nullable=False)
    # 플레이 틱마다 1바이트(아래 4비트 P1, 위 4비트 P2)
    inputs: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    winner: Mapped[str] = mapped_column(String(4), nullable=False)
    fault: Mapped[bool] = mapped_column(Boolean, nullable=False)


class TrainingPendingRally(_RallyColumns, Base):
    """묶음이 찰 때까지 기다리는 랠리. 학습은 읽지 않는다."""

    __tablename__ = "training_pending_rallies"

    month: Mapped[date] = mapped_column(Date, nullable=False)


class TrainingPendingPlayer(Base):
    """기다리는 묶음의 경기 수와 플레이어 수를 세는 표. 랠리와 이어지는 값은 없다."""

    __tablename__ = "training_pending_players"

    game_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    rules_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    opponent_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    month: Mapped[date] = mapped_column(Date, primary_key=True)
    player_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    match_count: Mapped[int] = mapped_column(Integer, nullable=False)


class TrainingPendingSalt(Base):
    """`player_hash`를 만드는 무작위 값. 분기 묶음마다 새로 만들고 묶음이 끝나면 지운다."""

    __tablename__ = "training_pending_salts"

    game_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    rules_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    opponent_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # 분기의 첫날
    quarter: Mapped[date] = mapped_column(Date, primary_key=True)
    salt: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class TrainingRally(_RallyColumns, Base):
    """학습용 익명 사본. AI 학습은 이 테이블만 읽는다."""

    __tablename__ = "training_rallies"

    # 경기가 있던 달 `2026-10`, 작은 묶음은 분기 `2026-Q4`
    period: Mapped[str] = mapped_column(String(7), nullable=False)


class RateLimit(Base):
    __tablename__ = "rate_limits"

    bucket: Mapped[str] = mapped_column(String(128), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
