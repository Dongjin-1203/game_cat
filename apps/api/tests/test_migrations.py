"""마이그레이션: 되돌리고 다시 올릴 수 있는지, 모델과 스키마가 같은지(테스트 DB)."""

from __future__ import annotations

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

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
    assert game == [("volleyball", 2)]


def test_models_match_migrations(engine):
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []
