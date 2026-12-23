"""마이그레이션: 되돌리고 다시 올릴 수 있는지, 모델과 스키마가 같은지(테스트 DB)."""

from __future__ import annotations

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from volley_core.constants import RULES_VERSION

from game_cat_api.models import Base
from tests.conftest import TEST_DATABASE_URL
from tests.support import alembic_config


def test_downgrade_and_upgrade_roundtrip(engine):
    config = alembic_config(TEST_DATABASE_URL)
    command.downgrade(config, "base")
    assert "matches" not in inspect(engine).get_table_names()
    command.upgrade(config, "head")
    with engine.connect() as conn:
        game = conn.execute(text("SELECT game_id, rules_version FROM games")).all()
    assert game == [("volleyball", RULES_VERSION)]


def test_models_match_migrations(engine):
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


def _source_nullable(engine) -> bool:
    columns = {c["name"]: c for c in inspect(engine).get_columns("ai_models")}
    return bool(columns["source"]["nullable"])


def test_0002_upgrade_and_downgrade(engine):
    """0002: source를 선택 칸으로, volleyball 규칙 버전을 코어 값으로. 되돌리면 빈 출처를 채운다."""
    config = alembic_config(TEST_DATABASE_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    assert _source_nullable(engine)
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO ai_models (deployment_id, game_id, opponent_id, name, tagline,"
                " character_key, difficulty, algorithm, model, deployed_at)"
                " VALUES (gen_random_uuid(), 'volleyball', 'volley-synthetic', '합성', '',"
                " 'volley-synthetic', 'easy', 'dqn', '{}', now())"
            )
        )

    command.downgrade(config, "0001")
    assert not _source_nullable(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT source FROM ai_models")).scalars().all() == [""]
        assert conn.execute(text("SELECT rules_version FROM games")).scalar_one() == 2

    command.upgrade(config, "head")
    assert _source_nullable(engine)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT rules_version FROM games")).scalar_one() == RULES_VERSION
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE ai_models CASCADE"))
