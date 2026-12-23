"""테스트 전용 DB에 접속되는지 확인한다."""

from __future__ import annotations

import os

import psycopg
import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.mark.skipif(not TEST_DATABASE_URL, reason="TEST_DATABASE_URL이 없어 DB 연결 확인을 건너뜀")
def test_database_accepts_queries():
    """CI와 `docker compose run --rm --build api-test`에서는 항상 실행된다."""
    with psycopg.connect(TEST_DATABASE_URL, connect_timeout=5) as conn:
        assert conn.execute("SELECT 1").fetchone() == (1,)
