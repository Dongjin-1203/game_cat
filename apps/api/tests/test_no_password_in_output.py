"""DB 접속이 실패해도 pytest 출력에 비밀번호가 나오지 않는지 합성 주소로 확인한다.

긴 출력 옵션(`--tb=long`, `-l`, `--full-trace`)을 붙여 별도 pytest를 돌리고 출력에서 합성 비밀번호를 센다.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from psycopg.conninfo import make_conninfo

API_DIR = Path(__file__).resolve().parents[1]
# 실행할 때마다 만드는 합성 비밀번호. 코드에 값을 적지 않는다(비밀값 검사 오탐 방지).
PASSWORD = f"synthetic-{secrets.token_hex(8)}"
# 열려 있지 않은 포트라 접속이 바로 실패한다.
URL = make_conninfo(
    host="127.0.0.1", port=1, user="test_user", password=PASSWORD, dbname="game_cat_test"
)


@pytest.mark.parametrize(
    "flags",
    [[], ["--tb=long"], ["--tb=long", "-l"], ["--tb=auto", "-l"], ["--full-trace"]],
)
def test_failed_db_connection_does_not_print_password(flags):
    env = {**os.environ, "TEST_DATABASE_URL": URL}
    env.pop("DATABASE_URL", None)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            *flags,
            "tests/test_database.py",
        ],
        cwd=API_DIR,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    output = result.stdout + result.stderr

    assert result.returncode == 1, "접속 실패로 테스트가 실패해야 출력 검사가 의미 있다"
    assert output.count(PASSWORD) == 0
