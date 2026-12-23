"""pytest 공통 설정. 테스트 DB가 아니면 테스트를 시작하지 않는다."""

from __future__ import annotations

import os

import pytest

from tests.db_guard import unsafe_reason


def pytest_sessionstart(session: pytest.Session) -> None:
    reason = unsafe_reason(os.environ.get("TEST_DATABASE_URL"), os.environ.get("DATABASE_URL"))
    if reason:
        pytest.exit(f"테스트를 멈춥니다: {reason}", returncode=2)
