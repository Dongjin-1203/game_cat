"""테스트 DB 안전장치가 위험한 주소를 실제로 거르는지 합성 주소로 확인한다."""

from __future__ import annotations

import pytest

from tests.db_guard import unsafe_reason

TEST = "postgresql://test_user:pw@test-db:5432/game_cat_test"


def test_no_test_database_is_allowed():
    assert unsafe_reason(None, "postgresql://u:pw@db:5432/game_cat") is None


def test_dedicated_test_database_is_allowed():
    assert unsafe_reason(TEST, "postgresql://u:pw@db:5432/game_cat") is None


@pytest.mark.parametrize(
    "url",
    ["postgresql://u:pw@db:5432/game_cat", "postgresql://u:pw@db:5432/game_cat_test_backup"],
)
def test_database_without_test_suffix_is_rejected(url):
    assert unsafe_reason(url, None)


def test_same_database_as_development_is_rejected():
    assert unsafe_reason(TEST, "postgresql://other:pw2@test-db:5432/game_cat_test")


def test_reason_does_not_contain_password():
    reason = unsafe_reason("postgresql://u:secret-pw@db:5432/game_cat", None)

    assert reason and "secret-pw" not in reason
