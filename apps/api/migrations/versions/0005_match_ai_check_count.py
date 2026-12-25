"""경기마다 AI 입력 대조를 계산한 횟수를 센다(SEC-33-13, #64).

마지막 틱만 바꾼 리플레이를 다시 보내 매번 전체 대조를 시키는 것을 막는다. 한도는 설정값
`rate_ai_check_match`다. 새 칸은 0으로 시작하고, 되돌리면 칸만 없어진다.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-25 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "matches",
        sa.Column("ai_check_count", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("matches", "ai_check_count")
