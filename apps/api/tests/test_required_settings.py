"""필수 설정이 없거나 약하거나 자리표시값이면 요청을 처리하지 않는지 확인한다(SEC-33-04·11·12).

값은 모두 합성이고, 통과하는 강한 값은 실행할 때마다 무작위로 만든다.
"""

from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from game_cat_api import main
from game_cat_api.config import Settings, get_settings
from game_cat_api.security import email_hmac
from game_cat_api.settings_check import InvalidSettingsError, check_required_settings
from tests.support import BASE, ORIGIN, synthetic_client_id

API_DIR = Path(__file__).resolve().parents[1]
REQUIRED = ("DATABASE_URL", "GOOGLE_CLIENT_ID", "EMAIL_HMAC_KEY")
LOCAL_ID = "local-dev.invalid"
WEB = "https://game.example.test"


def db_url(password: str, host: str = "db.internal.test") -> str:
    return f"postgresql://synthetic_user:{password}@{host}:5432/unused_test"


@pytest.fixture
def values(monkeypatch) -> dict[str, str]:
    """운영처럼 필수 값이 모두 제대로 있는 환경. 앱도 이 값을 읽는다."""
    made = {
        "DATABASE_URL": db_url(secrets.token_urlsafe(32)),
        "GOOGLE_CLIENT_ID": synthetic_client_id(),
        "EMAIL_HMAC_KEY": secrets.token_urlsafe(32),
    }
    for name, value in made.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("ALLOWED_ORIGINS", WEB)
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.setattr(main, "get_settings", Settings)
    return made


def refusal() -> str:
    """서버를 띄워 거부 메시지를 받는다. 거부하지 않으면 실패한다."""
    with pytest.raises(InvalidSettingsError) as caught, TestClient(main.app):
        pass
    return str(caught.value)


def named(message: str) -> list[str]:
    return [name for name in REQUIRED if name in message]


def test_all_required_settings_present_starts(values):
    with TestClient(main.app) as client:
        assert client.get("/openapi.json").status_code == 200


@pytest.mark.parametrize("bad", [None, "", "  \t"], ids=["missing", "empty", "blank"])
@pytest.mark.parametrize("name", REQUIRED)
def test_one_missing_setting_refuses_to_start(values, monkeypatch, name, bad):
    if bad is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, bad)

    message = refusal()

    assert named(message) == [name]
    leaked = any(value in message for value in values.values())
    assert not leaked


def test_every_missing_name_is_reported_at_once(monkeypatch):
    for name in REQUIRED:
        monkeypatch.delenv(name, raising=False)

    with pytest.raises(InvalidSettingsError) as caught:
        check_required_settings(Settings())

    assert named(str(caught.value)) == list(REQUIRED)


# --- 강도와 자리표시값(SEC-33-11) ----------------------------------------------------------

# 이름 → 거부해야 할 비밀 값을 만드는 함수. n은 그 값의 최소 길이다.
WEAK = {
    "one-short": lambda n: secrets.token_hex(n)[: n - 1],
    "padded-short": lambda n: secrets.token_hex(n)[: n - 1] + "  ",
    "one-char": lambda n: "a" * (n * 2),
    "two-chars": lambda n: "ab" * n,
    "few-chars": lambda n: "a" * n + "bcd",
    "repeated-block": lambda n: secrets.token_hex(n // 4) * 2,
    "change-me": lambda n: "CHANGE-ME-" + secrets.token_hex(n),
    "example": lambda n: secrets.token_hex(n) + "_example",
    "your-secret": lambda n: "your_secret_" + secrets.token_hex(n),
    "placeholder": lambda n: "<placeholder>" + secrets.token_hex(n),
}


@pytest.mark.parametrize("kind", WEAK)
def test_weak_hmac_key_is_refused(values, monkeypatch, kind):
    weak = WEAK[kind](32)
    monkeypatch.setenv("EMAIL_HMAC_KEY", weak)

    message = refusal()

    assert named(message) == ["EMAIL_HMAC_KEY"]
    leaked = weak.strip() in message
    assert not leaked


@pytest.mark.parametrize("kind", [k for k in WEAK if k not in {"padded-short", "placeholder"}])
def test_weak_database_password_is_refused(values, monkeypatch, kind):
    weak = WEAK[kind](16)
    monkeypatch.setenv("DATABASE_URL", db_url(weak))

    message = refusal()

    assert named(message) == ["DATABASE_URL"]
    leaked = weak in message
    assert not leaked


def test_database_password_is_judged_as_the_driver_reads_it(values, monkeypatch):
    """퍼센트 인코딩을 풀고, 쿼리로 덮어쓴 값을 본다."""
    strong = secrets.token_urlsafe(32)

    monkeypatch.setenv("DATABASE_URL", db_url("%61" * 16))
    encoded = named(refusal())
    monkeypatch.setenv("DATABASE_URL", db_url(strong) + "?password=short")
    overridden = named(refusal())

    assert encoded == overridden == ["DATABASE_URL"]


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://synthetic_user@db.internal.test/unused_test",
        "mysql://synthetic_user:{}@db.internal.test/unused_test",
        "sqlite:///unused_test.db",
        "synthetic {} not a url",
    ],
    ids=["no-password", "mysql", "sqlite", "not-a-url"],
)
def test_unusable_database_url_is_refused(values, monkeypatch, url):
    password = secrets.token_hex(16)
    monkeypatch.setenv("DATABASE_URL", url.format(password))

    message = refusal()

    assert named(message) == ["DATABASE_URL"]
    leaked = password in message
    assert not leaked


@pytest.mark.parametrize(
    "client_id",
    [
        LOCAL_ID,
        "your-client-id",
        "your-client-id.apps.googleusercontent.com",
        "x{}",
        "{}.evil.test",
        "{}\n",
    ],
    ids=["local", "placeholder", "placeholder-suffix", "prefix", "suffix", "newline"],
)
def test_placeholder_client_id_is_refused_in_production(values, monkeypatch, client_id):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", client_id.format(values["GOOGLE_CLIENT_ID"]))

    assert named(refusal()) == ["GOOGLE_CLIENT_ID"]


@pytest.mark.parametrize(
    ("host", "origins", "allowed"),
    [
        ("db", "http://localhost:3000", True),
        ("127.0.0.1", "http://localhost:3000,http://127.0.0.1:3000", True),
        ("db.internal.test", "http://localhost:3000", False),
        ("db", WEB, False),
        ("db", f"http://localhost:3000,{WEB}", False),
        ("db", "http://localhost.evil.test", False),
        ("db", ",", False),
    ],
)
def test_local_client_id_needs_local_web_and_local_db(values, monkeypatch, host, origins, allowed):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", LOCAL_ID)
    monkeypatch.setenv("DATABASE_URL", db_url(secrets.token_urlsafe(32), host))
    monkeypatch.setenv("ALLOWED_ORIGINS", origins)

    if allowed:
        check_required_settings(Settings())
    else:
        assert named(refusal()) == ["GOOGLE_CLIENT_ID"]


def test_random_secrets_are_never_refused(values):
    """강한 값을 잘못 막으면 서버가 가끔 뜨지 않는다. 자주 쓰는 생성 방법으로 여러 번 본다."""
    refused = 0
    for make in (secrets.token_urlsafe, secrets.token_hex):
        for _ in range(300):
            settings = Settings(EMAIL_HMAC_KEY=make(32), DATABASE_URL=db_url(make(32)))
            try:
                check_required_settings(settings)
            except InvalidSettingsError:
                refused += 1
    assert refused == 0


# --- lifespan을 꺼도 확인이 빠지지 않는다(SEC-33-12) ---------------------------------------


def test_request_is_refused_without_lifespan(values, monkeypatch):
    monkeypatch.setenv("EMAIL_HMAC_KEY", "")
    # `with` 없이 쓰면 lifespan이 돌지 않는다(`--lifespan off`와 같다).
    client = TestClient(main.app, raise_server_exceptions=False)

    responses = [
        client.get("/openapi.json"),
        client.post(f"{BASE}/auth/google", json={"id_token": "ok:x"}, headers={"Origin": ORIGIN}),
        client.options(
            f"{BASE}/me", headers={"Origin": WEB, "Access-Control-Request-Method": "GET"}
        ),
    ]

    assert [r.status_code for r in responses] == [500, 500, 500]
    assert all(r.json()["code"] == "INTERNAL_ERROR" for r in responses)
    leaked = any(name in r.text for r in responses for name in REQUIRED)
    assert not leaked


def test_good_settings_work_without_lifespan(values):
    assert TestClient(main.app).get("/openapi.json").status_code == 200


@pytest.mark.parametrize("key", [None, "", "  "], ids=["missing", "empty", "blank"])
def test_email_hmac_never_skips_silently(monkeypatch, key):
    monkeypatch.setattr(get_settings(), "email_hmac_key", key)

    with pytest.raises(RuntimeError, match="EMAIL_HMAC_KEY"):
        email_hmac("synthetic@example.test")


# --- 실제 실행 명령(uvicorn) ---------------------------------------------------------------


def uvicorn_command(*options: str) -> list[str]:
    return [sys.executable, "-m", "uvicorn", "game_cat_api.main:app", *options]


@pytest.mark.parametrize("bad", ["", LOCAL_ID], ids=["empty", "local-placeholder"])
def test_uvicorn_process_exits_without_printing_values(values, bad):
    """실패 코드로 끝나고, 나머지 설정의 값을 찍지 않는다."""
    result = subprocess.run(
        uvicorn_command("--port", "0"),
        cwd=API_DIR,
        env={**os.environ, "GOOGLE_CLIENT_ID": bad},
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


def test_uvicorn_with_lifespan_off_refuses_every_request(values, tmp_path):
    weak = secrets.token_hex(8)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    log = tmp_path / "server.log"
    with log.open("wb") as out:
        process = subprocess.Popen(
            uvicorn_command("--port", str(port), "--lifespan", "off"),
            cwd=API_DIR,
            env={**os.environ, "EMAIL_HMAC_KEY": weak, "PYTHONIOENCODING": "utf-8"},
            stdout=out,
            stderr=subprocess.STDOUT,
        )
        try:
            status = None
            deadline = time.monotonic() + 60
            while status is None and process.poll() is None and time.monotonic() < deadline:
                try:
                    url = f"http://127.0.0.1:{port}/openapi.json"
                    status = urllib.request.urlopen(url, timeout=5).status
                except urllib.error.HTTPError as error:
                    status = error.code
                except OSError:
                    time.sleep(0.2)
        finally:
            process.terminate()
            process.wait(timeout=30)
    output = log.read_text(encoding="utf-8", errors="replace")

    assert status == 500
    assert "EMAIL_HMAC_KEY: 32자보다 짧습니다" in output
    leaked = any(value in output for value in (weak, *values.values()))
    assert not leaked
