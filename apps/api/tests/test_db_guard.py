"""테스트 DB 안전장치가 위험한 주소를 실제로 거르는지 합성 주소로 확인한다."""

from __future__ import annotations

import pytest

from tests.db_guard import unsafe_reason

TEST = "postgresql://test_user:pw@test-db:5432/game_cat_test"
DEV = "postgresql://u:pw@db:5432/game_cat"


def test_no_test_database_is_allowed():
    assert unsafe_reason(None, DEV) is None


def test_dedicated_test_database_is_allowed():
    assert unsafe_reason(TEST, DEV) is None


@pytest.mark.parametrize(
    "url",
    [
        DEV,
        "postgresql://u:pw@db:5432/game_cat_test_backup",
        # 경로는 _test지만 psycopg는 쿼리의 dbname(개발 DB)으로 접속한다.
        "postgresql://u:pw@db:5432/game_cat_test?dbname=game_cat",
        # DB 이름이 없으면 사용자 이름이 DB 이름이 된다.
        "postgresql://game_cat:pw@db:5432",
        "not a valid conninfo ===",
    ],
)
def test_non_test_database_is_rejected(url):
    assert unsafe_reason(url, None)


@pytest.mark.parametrize(
    ("test_url", "dev_url"),
    [
        ("postgresql://a:pw@db:5432/game_cat_test", "postgresql://b:pw2@db:5432/game_cat_test"),
        # 포트 생략은 5432와 같다(양방향).
        ("postgresql://a:pw@db/game_cat_test", "postgresql://b:pw@db:5432/game_cat_test"),
        ("postgresql://a:pw@db:5432/game_cat_test", "postgresql://b:pw@db/game_cat_test"),
        # 쿼리의 host·port가 실제 접속 대상이다.
        (
            "postgresql://a:pw@other:6000/game_cat_test?host=db&port=5432",
            "postgresql://b:pw@db/game_cat_test",
        ),
        ("postgresql://a:pw@DB:5432/game_cat_test", "postgresql://b:pw@db:5432/game_cat_test"),
    ],
)
def test_same_database_as_development_is_rejected(test_url, dev_url):
    assert unsafe_reason(test_url, dev_url)


@pytest.mark.parametrize(
    "dev_url",
    [
        "postgresql://u:pw@db:5432/game_cat_test",  # 호스트가 다르다(test-db와 db)
        "postgresql://u:pw@test-db:5433/game_cat_test",  # 포트가 다르다
    ],
)
def test_different_server_is_allowed(dev_url):
    assert unsafe_reason(TEST, dev_url) is None


def test_reason_does_not_contain_password():
    for url in ["postgresql://u:secret-pw@db:5432/game_cat", "secret-pw ==="]:
        reason = unsafe_reason(url, None)
        assert reason and "secret-pw" not in reason
