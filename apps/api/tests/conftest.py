"""pytest 공통 설정.

- 테스트 DB가 아니거나 판정할 수 없으면 테스트를 시작하지 않는다(`tests/db_guard.py`).
  주소 판정을 통과하면 실제로 접속해 `current_database()`가 `_test`로 끝나는지 한 번 더 본다.
- 실패 출력에 접속 주소(비밀번호 포함)가 찍히지 않게 `--tb=long`, `-l`(지역 변수 출력),
  `--full-trace`를 막는다.

지켜야 할 것:
- `--noconftest`를 쓰지 않는다. 이 파일이 꺼지면 DB 안전장치와 출력 차단이 함께 사라진다.
- assert와 오류 메시지에 DB 주소를 넣지 않는다. 출력 차단은 트레이스백의 인자·지역 변수만 막고,
  `assert url == ...`의 비교 출력이나 `f"{url} 접속 실패"` 같은 메시지는 그대로 찍힌다.
  주소에서 필요한 결과만 변수로 받아(예: `rejected = unsafe_reason(...) is not None`) 그 변수를 assert한다.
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


def _connected_database(url: str) -> str | None:
    """실제로 접속한 DB 이름. 접속하지 못하면 None(그때는 데이터도 지울 수 없다).

    오류 메시지와 트레이스백에 주소가 들어갈 수 있어 예외는 버린다.
    """
    import psycopg

    try:
        with psycopg.connect(url, connect_timeout=5) as conn:
            row = conn.execute("SELECT current_database()").fetchone()
    except Exception:
        return None
    return str(row[0]) if row else None


def pytest_sessionstart(session: pytest.Session) -> None:
    test_url = os.environ.get("TEST_DATABASE_URL")
    reason = unsafe_reason(test_url, os.environ.get("DATABASE_URL"))
    if reason:
        pytest.exit(f"테스트를 멈춥니다: {reason}", returncode=2)
    if test_url:
        # 주소 판정을 통과해도 실제 접속한 DB를 한 번 더 본다(판정이 놓친 경로를 막는 마지막 확인).
        name = _connected_database(test_url)
        if name is not None and not name.endswith("_test"):
            pytest.exit(
                "테스트를 멈춥니다: 실제로 접속한 DB 이름이 '_test'로 끝나지 않습니다", returncode=2
            )
