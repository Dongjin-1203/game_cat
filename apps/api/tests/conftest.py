"""pytest 공통 설정.

- 테스트 DB가 아니면 테스트를 시작하지 않는다.
- 실패 출력에 접속 주소(비밀번호 포함)가 찍히지 않게 `--tb=long`, `-l`(지역 변수 출력),
  `--full-trace`를 막는다.
"""

from __future__ import annotations

import os

import pytest

from tests.db_guard import unsafe_reason

# 긴 출력은 함수 인자와 지역 변수를 보여 줘서 DB 비밀번호가 나온다.
UNSAFE_TB_STYLES = {"auto", "long"}


def pytest_configure(config: pytest.Config) -> None:
    if config.option.tbstyle in UNSAFE_TB_STYLES:
        config.option.tbstyle = "short"
    config.option.showlocals = False
    config.option.fulltrace = False


def pytest_sessionstart(session: pytest.Session) -> None:
    reason = unsafe_reason(os.environ.get("TEST_DATABASE_URL"), os.environ.get("DATABASE_URL"))
    if reason:
        pytest.exit(f"테스트를 멈춥니다: {reason}", returncode=2)
