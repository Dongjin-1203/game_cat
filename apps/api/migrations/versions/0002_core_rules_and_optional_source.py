"""게임 코어 복원 반영: ai_models.source를 선택 칸으로, volleyball 규칙 버전을 코어 값(3)으로.

- source: 공개 manifest에는 MLflow 출처가 없다(ai-plan.md 5장). 상대 등록 명령이 비워 둔다.
- games.rules_version: back-model.md 3절 "값은 코어 복원 때 맞춤". 코어 RULES_VERSION = 3.
  값은 이 파일에 고정한다(코어 상수를 읽으면 나중에 코어가 바뀔 때 옛 마이그레이션의 뜻이 바뀐다).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-23 20:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("ai_models", "source", existing_type=sa.String(length=255), nullable=True)
    op.execute("UPDATE games SET rules_version = 3 WHERE game_id = 'volleyball'")


def downgrade() -> None:
    op.execute("UPDATE games SET rules_version = 2 WHERE game_id = 'volleyball'")
    # 되돌리면 다시 필수 칸이다. 출처 없이 등록한 상대는 빈 문자열로 채운다.
    op.execute("UPDATE ai_models SET source = '' WHERE source IS NULL")
    op.alter_column("ai_models", "source", existing_type=sa.String(length=255), nullable=False)
