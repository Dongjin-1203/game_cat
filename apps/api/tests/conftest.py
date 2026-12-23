"""pytest 공통 설정.

- 테스트 DB가 아니면 테스트를 시작하지 않는다.
- 실패 출력에 접속 주소(비밀번호 포함)가 찍히지 않게 `--tb=long`, `-l`(지역 변수 출력),
  `--full-trace`를 막는다.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest

from tests.db_guard import unsafe_reason
from tests.support import (
    FakeGoogleVerifier,
    FakeSimulator,
    make_app_client,
    migrate_fresh,
    reset_tables,
)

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


# --- API 테스트 공통 준비(합성 데이터만) ---------------------------------------------------


TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")


@pytest.fixture(scope="session")
def engine():
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL이 없어 DB가 필요한 API 테스트를 건너뜀")
    return migrate_fresh(TEST_DATABASE_URL)


@pytest.fixture
def db(engine):
    reset_tables(engine)
    from sqlalchemy.orm import Session

    with Session(engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def simulator() -> FakeSimulator:
    return FakeSimulator()


@pytest.fixture
def verifier() -> FakeGoogleVerifier:
    return FakeGoogleVerifier()


@pytest.fixture
def client(engine, db, simulator, verifier, tmp_path) -> Iterator:
    with make_app_client(engine, simulator, verifier, tmp_path) as test_client:
        yield test_client


@pytest.fixture
def make_client(engine, db, simulator, verifier, tmp_path):
    """브라우저 하나 더(쿠키를 따로 가진 클라이언트)."""
    opened = []

    def _make():
        ctx = make_app_client(engine, simulator, verifier, tmp_path)
        opened.append(ctx)
        return ctx.__enter__()

    yield _make
    for ctx in opened:
        ctx.__exit__(None, None, None)


@pytest.fixture
def now() -> datetime:
    return datetime.now(UTC)


@pytest.fixture
def new_id():
    return uuid.uuid4
