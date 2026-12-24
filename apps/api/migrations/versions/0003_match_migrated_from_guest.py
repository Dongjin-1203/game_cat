"""게스트에서 옮긴 경기 표시를 matches에 두고, 이미 옮긴 게스트의 정보를 지운다(#46, 오너 결정 2026-12-24).

- matches.migrated_from_guest: 전에는 guest_id가 있는지로 정했다. 옮길 때 게스트 행을 지우므로 따로 남긴다.
- 이미 회원에 연결된 게스트 행과 그 게스트 ID가 든 호출 제한 행을 지운다. matches.guest_id와
  sessions.claim_guest_id는 외래 키(ON DELETE SET NULL)로 비워진다.

되돌리면 칸만 없어진다. 지운 게스트 행과 옮긴 표시는 돌아오지 않는다.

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
    op.add_column(
        "matches",
        sa.Column("migrated_from_guest", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.execute(
        "UPDATE matches SET migrated_from_guest = true"
        " WHERE user_id IS NOT NULL AND guest_id IS NOT NULL"
    )
    op.execute(
        "DELETE FROM rate_limits USING guests WHERE guests.linked_user_id IS NOT NULL"
        " AND rate_limits.bucket LIKE '%:guest:' || guests.guest_id::text"
    )
    op.execute("DELETE FROM guests WHERE linked_user_id IS NOT NULL")


def downgrade() -> None:
    op.drop_column("matches", "migrated_from_guest")
