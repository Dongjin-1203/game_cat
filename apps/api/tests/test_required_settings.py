"""필수 설정이 없거나 비면 서버가 시작하지 않는지 확인한다(SEC-33-04). 값은 모두 합성이다."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from game_cat_api import main
from game_cat_api.config import MissingSettingsError, Settings, check_required_settings

API_DIR = Path(__file__).resolve().parents[1]
REQUIRED = ("DATABASE_URL", "GOOGLE_CLIENT_ID", "EMAIL_HMAC_KEY")


@pytest.fixture
def values(monkeypatch) -> dict[str, str]:
    """필수 값이 모두 있는 환경. 실행할 때마다 다른 합성 값이라 출력에 새면 찾을 수 있다."""
    made = {name: f"synthetic-{secrets.token_hex(8)}" for name in REQUIRED}
    for name, value in made.items():
        monkeypatch.setenv(name, value)
    return made


def test_all_required_settings_present_starts(values, monkeypatch):
    monkeypatch.setattr(main, "get_settings", Settings)

    with TestClient(main.app) as client:
        assert client.get("/openapi.json").status_code == 200


@pytest.mark.parametrize("bad", [None, "", "  \t"], ids=["missing", "empty", "blank"])
@pytest.mark.parametrize("name", REQUIRED)
def test_one_missing_setting_refuses_to_start(values, monkeypatch, name, bad):
    if bad is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, bad)
    monkeypatch.setattr(main, "get_settings", Settings)

    with pytest.raises(MissingSettingsError) as caught, TestClient(main.app):
        pass

    message = str(caught.value)
    assert [n for n in REQUIRED if n in message] == [name]
    leaked = any(value in message for value in values.values())
    assert not leaked


def test_every_missing_name_is_reported_at_once(monkeypatch):
    for name in REQUIRED:
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(MissingSettingsError) as caught:
        check_required_settings(Settings())

    assert all(name in str(caught.value) for name in REQUIRED)


def test_uvicorn_process_exits_without_printing_values(values):
    """실제 실행 명령(uvicorn)도 실패 코드로 끝나고, 나머지 설정의 값을 찍지 않는다."""
    env = {**os.environ, "GOOGLE_CLIENT_ID": ""}
    result = subprocess.run(
        [sys.executable, "-m", "uvicorn", "game_cat_api.main:app", "--port", "0"],
        cwd=API_DIR,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    output = result.stdout + result.stderr

    assert result.returncode != 0
    assert "GOOGLE_CLIENT_ID" in output
    assert "Application startup complete" not in output
    leaked = any(value in output for value in values.values())
    assert not leaked
