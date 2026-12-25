"""마이그레이션: 되돌리고 다시 올릴 수 있는지, 모델과 스키마가 같은지(테스트 DB)."""

from __future__ import annotations

import uuid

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


def test_0003_keeps_moved_mark_and_deletes_linked_guests(engine):
    """0003: 이미 옮긴 경기는 표시를 남기고 연결된 게스트 정보만 지운다. 되돌리고 다시 올릴 수 있다."""
    config = alembic_config(TEST_DATABASE_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "0002")
    user, linked, free, model = (str(uuid.uuid4()) for _ in range(4))
    with engine.begin() as conn:
        run = conn.exec_driver_sql
        run(
            "INSERT INTO users (user_id, google_sub, terms_accepted_at)"
            f" VALUES ('{user}', 'synthetic', now())"
        )
        run(
            "INSERT INTO guests (guest_id, token_hash, created_at, linked_user_id) VALUES"
            f" ('{linked}', 'a', now(), '{user}'), ('{free}', 'b', now(), NULL)"
        )
        run(
            "INSERT INTO sessions (token_hash, user_id, claim_guest_id, created_at, expires_at)"
            f" VALUES ('s', '{user}', '{linked}', now(), now())"
        )
        run(
            "INSERT INTO rate_limits (bucket, window_start, count) VALUES"
            f" ('match:guest:{linked}', now(), 1), ('match:guest:{free}', now(), 1)"
        )
        run(
            "INSERT INTO ai_models (deployment_id, game_id, opponent_id, name, tagline,"
            " character_key, difficulty, algorithm, model, deployed_at) VALUES"
            f" ('{model}', 'volleyball', 'x', 'x', '', 'x', 'easy', 'dqn', '{{}}', now())"
        )
        for seed, owner, guest in ((1, user, linked), (2, user, None), (3, None, free)):
            values = {"m": model, "s": seed, "u": owner, "g": guest}
            conn.execute(
                text(
                    "INSERT INTO matches (match_id, game_id, deployment_id, user_id, guest_id,"
                    " status, seed, rules_version, started_at, submit_deadline, user_side)"
                    " VALUES (gen_random_uuid(), 'volleyball', :m, :u, :g, 'completed', :s, 3,"
                    " now(), now(), 'left')"
                ),
                values,
            )

    command.upgrade(config, "head")

    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT seed, migrated_from_guest, guest_id::text FROM matches ORDER BY seed")
        ).all()
        assert rows == [(1, True, None), (2, False, None), (3, False, free)]
        assert conn.execute(text("SELECT guest_id::text FROM guests")).scalars().all() == [free]
        assert conn.execute(text("SELECT claim_guest_id FROM sessions")).scalar_one() is None
        buckets = conn.execute(text("SELECT bucket FROM rate_limits")).scalars().all()
        assert buckets == [f"match:guest:{free}"]

    command.downgrade(config, "0002")
    columns = {c["name"] for c in inspect(engine).get_columns("matches")}
    assert "migrated_from_guest" not in columns
    command.upgrade(config, "head")
    with engine.begin() as conn:
        assert conn.execute(text("SELECT count(*) FROM matches")).scalar_one() == 3
        conn.execute(
            text("TRUNCATE rate_limits, matches, sessions, guests, ai_models, users CASCADE")
        )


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


TRAINING_TABLES = {"training_rallies"}


def test_0004_upgrade_and_downgrade(engine):
    """0004: 학습용 사본 테이블과 비울 수 있는 matches.seed. 되돌리면 빈 시드를 0으로 채운다."""
    config = alembic_config(TEST_DATABASE_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO ai_models (deployment_id, game_id, opponent_id, name, tagline,"
                " character_key, difficulty, algorithm, model, deployed_at)"
                " VALUES (gen_random_uuid(), 'volleyball', 'volley-synthetic', '합성', '',"
                " 'volley-synthetic', 'easy', 'dqn', '{}', now())"
            )
        )
        conn.execute(
            text(
                "INSERT INTO matches (match_id, game_id, deployment_id, status, seed,"
                " rules_version, started_at, submit_deadline, user_side)"
                " SELECT gen_random_uuid(), 'volleyball', deployment_id, 'completed', s.seed, 3,"
                " now(), now(), 'left' FROM ai_models, (VALUES (NULL::bigint), (7)) AS s(seed)"
            )
        )
    assert TRAINING_TABLES <= set(inspect(engine).get_table_names())

    command.downgrade(config, "0003")
    assert not TRAINING_TABLES & set(inspect(engine).get_table_names())
    with engine.connect() as conn:
        seeds = conn.execute(text("SELECT seed FROM matches ORDER BY seed")).scalars().all()
    assert seeds == [0, 7]
    columns = {c["name"]: c for c in inspect(engine).get_columns("matches")}
    assert not columns["seed"]["nullable"]

    command.upgrade(config, "head")
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE ai_models CASCADE"))


def test_0005_upgrade_and_downgrade(engine):
    """0005: 경기별 AI 대조 횟수 칸. 있던 경기는 0으로 시작하고, 되돌리면 칸만 없어진다."""
    config = alembic_config(TEST_DATABASE_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "0004")
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO ai_models (deployment_id, game_id, opponent_id, name, tagline,"
                " character_key, difficulty, algorithm, model, deployed_at)"
                " VALUES (gen_random_uuid(), 'volleyball', 'volley-synthetic', '합성', '',"
                " 'volley-synthetic', 'easy', 'dqn', '{}', now())"
            )
        )
        conn.execute(
            text(
                "INSERT INTO matches (match_id, game_id, deployment_id, status, seed,"
                " rules_version, started_at, submit_deadline, user_side)"
                " SELECT gen_random_uuid(), 'volleyball', deployment_id, 'started', 7, 3,"
                " now(), now(), 'left' FROM ai_models"
            )
        )
    command.upgrade(config, "0005")
    with engine.connect() as conn:
        counts = conn.execute(text("SELECT ai_check_count FROM matches")).scalars().all()
    assert counts == [0]

    command.downgrade(config, "0004")
    assert "ai_check_count" not in {c["name"] for c in inspect(engine).get_columns("matches")}
    command.upgrade(config, "head")
    with engine.begin() as conn:
        conn.execute(text("TRUNCATE ai_models CASCADE"))
