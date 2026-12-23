"""첫 스키마: back-model.md 2절의 테이블 7개, 호출 제한 계수 테이블, 등록 게임 volleyball.

Revision ID: 0001
Revises:
Create Date: 2026-12-23 16:29:25.375877
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "games",
        sa.Column("game_id", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("rules_version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("game_id"),
    )
    # 등록 게임은 마이그레이션으로 넣는다(back-model.md 2절 games). 규칙 버전은 백업 코어 기준 2.
    op.execute(
        "INSERT INTO games (game_id, name, rules_version) VALUES ('volleyball', 'Volley Cat', 2)"
    )
    op.create_table(
        "rate_limits",
        sa.Column("bucket", sa.String(length=128), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("bucket", "window_start"),
    )
    op.create_table(
        "users",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("google_sub", sa.String(length=255), nullable=False),
        sa.Column("email_hmac", sa.String(length=128), nullable=True),
        sa.Column("email_hmac_key_version", sa.Integer(), nullable=True),
        sa.Column("nickname", sa.String(length=12), nullable=True),
        sa.Column("nickname_key", sa.String(length=12), nullable=True),
        sa.Column("terms_accepted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("user_id"),
        sa.UniqueConstraint("google_sub"),
        sa.UniqueConstraint("nickname_key"),
    )
    op.create_table(
        "ai_models",
        sa.Column("deployment_id", sa.UUID(), nullable=False),
        sa.Column("game_id", sa.String(length=32), nullable=False),
        sa.Column("opponent_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("tagline", sa.String(length=255), nullable=False),
        sa.Column("character_key", sa.String(length=64), nullable=False),
        sa.Column("difficulty", sa.String(length=16), nullable=False),
        sa.Column("algorithm", sa.String(length=16), nullable=False),
        sa.Column("elo", sa.Double(), nullable=True),
        sa.Column("model", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("source", sa.String(length=255), nullable=False),
        sa.Column("deployed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["games.game_id"],
        ),
        sa.PrimaryKeyConstraint("deployment_id"),
    )
    op.create_index(
        "uq_ai_models_current",
        "ai_models",
        ["game_id", "opponent_id"],
        unique=True,
        postgresql_where="retired_at IS NULL",
    )
    op.create_table(
        "guests",
        sa.Column("guest_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("linked_user_id", sa.UUID(), nullable=True),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["linked_user_id"], ["users.user_id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("guest_id"),
        sa.UniqueConstraint("token_hash"),
    )
    op.create_table(
        "user_game_ratings",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("game_id", sa.String(length=32), nullable=False),
        sa.Column("elo", sa.Double(), nullable=False),
        sa.Column("rated_match_count", sa.Integer(), nullable=False),
        sa.Column("best_survived_ticks", sa.Integer(), nullable=True),
        sa.Column("last_rated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["games.game_id"],
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "game_id"),
    )
    op.create_table(
        "matches",
        sa.Column("match_id", sa.UUID(), nullable=False),
        sa.Column("game_id", sa.String(length=32), nullable=False),
        sa.Column("deployment_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("guest_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("seed", sa.BigInteger(), nullable=False),
        sa.Column("rules_version", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submit_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result", sa.String(length=8), nullable=True),
        sa.Column("user_score", sa.Integer(), nullable=True),
        sa.Column("ai_score", sa.Integer(), nullable=True),
        sa.Column("rally_results", sa.Text(), nullable=True),
        sa.Column("point_frames", postgresql.ARRAY(sa.Integer()), nullable=True),
        sa.Column("frames", sa.Integer(), nullable=True),
        sa.Column("survived_ticks", sa.Integer(), nullable=True),
        sa.Column("user_side", sa.String(length=8), nullable=False),
        sa.Column("ai_elo_at_match", sa.Double(), nullable=True),
        sa.Column("user_elo_before", sa.Double(), nullable=True),
        sa.Column("user_elo_after", sa.Double(), nullable=True),
        sa.Column("replay_version", sa.Integer(), nullable=True),
        sa.Column("replay_key", sa.String(length=255), nullable=True),
        sa.Column("replay_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_best_survival", sa.Boolean(), nullable=True),
        sa.Column("request_sha256", sa.String(length=64), nullable=True),
        sa.Column("result_response", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.ForeignKeyConstraint(
            ["deployment_id"],
            ["ai_models.deployment_id"],
        ),
        sa.ForeignKeyConstraint(
            ["game_id"],
            ["games.game_id"],
        ),
        sa.ForeignKeyConstraint(["guest_id"], ["guests.guest_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("match_id"),
    )
    op.create_index("ix_matches_guest", "matches", ["guest_id"], unique=False)
    op.create_index(
        "ix_matches_status_deadline", "matches", ["status", "submit_deadline"], unique=False
    )
    op.create_index(
        "ix_matches_user_game_started",
        "matches",
        ["user_id", "game_id", "started_at"],
        unique=False,
    )
    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("claim_guest_id", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["claim_guest_id"], ["guests.guest_id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("token_hash"),
    )
    op.create_index("ix_sessions_expires_at", "sessions", ["expires_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_sessions_expires_at", table_name="sessions")
    op.drop_table("sessions")
    op.drop_index("ix_matches_user_game_started", table_name="matches")
    op.drop_index("ix_matches_status_deadline", table_name="matches")
    op.drop_index("ix_matches_guest", table_name="matches")
    op.drop_table("matches")
    op.drop_table("user_game_ratings")
    op.drop_table("guests")
    op.drop_index(
        "uq_ai_models_current", table_name="ai_models", postgresql_where="retired_at IS NULL"
    )
    op.drop_table("ai_models")
    op.drop_table("users")
    op.drop_table("rate_limits")
    op.drop_table("games")
