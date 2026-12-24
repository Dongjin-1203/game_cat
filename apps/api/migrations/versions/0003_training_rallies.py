"""학습용 익명 사본: 랠리 사본 테이블, matches.seed를 비울 수 있게.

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


def upgrade() -> None:
    op.create_table(
        "training_rallies",
        sa.Column("sample_id", sa.UUID(), nullable=False),
        sa.Column("game_id", sa.String(length=32), nullable=False),
        sa.Column("rules_version", sa.Integer(), nullable=False),
        sa.Column("opponent_id", sa.String(length=64), nullable=False),
        sa.Column("server", sa.String(length=4), nullable=False),
        sa.Column("serve_vx", sa.Integer(), nullable=False),
        sa.Column("inputs", sa.LargeBinary(), nullable=False),
        sa.Column("winner", sa.String(length=4), nullable=False),
        sa.Column("fault", sa.Boolean(), nullable=False),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.PrimaryKeyConstraint("sample_id"),
    )
    op.alter_column("matches", "seed", existing_type=sa.BigInteger(), nullable=True)


def downgrade() -> None:
    # 되돌리면 다시 필수 칸이다. 비운 시드는 되살릴 수 없어 0으로 채운다(그 경기의 원본은 이미 없다).
    op.execute("UPDATE matches SET seed = 0 WHERE seed IS NULL")
    op.alter_column("matches", "seed", existing_type=sa.BigInteger(), nullable=False)
    op.drop_table("training_rallies")
