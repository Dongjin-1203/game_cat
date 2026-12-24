"""학습용 익명 사본: 랠리 사본 테이블과 대기 테이블 셋, matches.seed를 비울 수 있게.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-24 16:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _rally_columns() -> list[sa.Column]:
    return [
        sa.Column("sample_id", sa.UUID(), nullable=False),
        sa.Column("game_id", sa.String(length=32), nullable=False),
        sa.Column("rules_version", sa.Integer(), nullable=False),
        sa.Column("opponent_id", sa.String(length=64), nullable=False),
        sa.Column("server", sa.String(length=4), nullable=False),
        sa.Column("serve_vx", sa.Integer(), nullable=False),
        sa.Column("inputs", sa.LargeBinary(), nullable=False),
        sa.Column("winner", sa.String(length=4), nullable=False),
        sa.Column("fault", sa.Boolean(), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "training_pending_rallies",
        *_rally_columns(),
        sa.Column("month", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("sample_id"),
    )
    op.create_table(
        "training_pending_players",
        sa.Column("game_id", sa.String(length=32), nullable=False),
        sa.Column("rules_version", sa.Integer(), nullable=False),
        sa.Column("opponent_id", sa.String(length=64), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("player_hash", sa.String(length=64), nullable=False),
        sa.Column("match_count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("game_id", "rules_version", "opponent_id", "month", "player_hash"),
    )
    op.create_table(
        "training_pending_salts",
        sa.Column("game_id", sa.String(length=32), nullable=False),
        sa.Column("rules_version", sa.Integer(), nullable=False),
        sa.Column("opponent_id", sa.String(length=64), nullable=False),
        sa.Column("quarter", sa.Date(), nullable=False),
        sa.Column("salt", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("game_id", "rules_version", "opponent_id", "quarter"),
    )
    op.create_table(
        "training_rallies",
        *_rally_columns(),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.PrimaryKeyConstraint("sample_id"),
    )
    op.alter_column("matches", "seed", existing_type=sa.BigInteger(), nullable=True)


def downgrade() -> None:
    # 되돌리면 다시 필수 칸이다. 비운 시드는 되살릴 수 없어 0으로 채운다(그 경기의 원본은 이미 없다).
    op.execute("UPDATE matches SET seed = 0 WHERE seed IS NULL")
    op.alter_column("matches", "seed", existing_type=sa.BigInteger(), nullable=False)
    op.drop_table("training_rallies")
    op.drop_table("training_pending_salts")
    op.drop_table("training_pending_players")
    op.drop_table("training_pending_rallies")
