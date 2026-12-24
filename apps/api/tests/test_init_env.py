"""루트 `scripts/init_env.py`를 합성 폴더와 합성 .env로 확인한다(실제 .env는 건드리지 않는다)."""

from __future__ import annotations

import importlib.util
import re
import shutil
from pathlib import Path

import pytest

from game_cat_api.config import Settings
from game_cat_api.settings_check import check_required_settings

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "init_env.py"
EXAMPLE = SCRIPT.parent.parent / ".env.example"

# api-test 컨테이너에는 apps/api만 들어가므로 루트 스크립트가 없으면 건너뛴다(CI의 api job에서 돈다).
pytestmark = pytest.mark.skipif(not SCRIPT.exists(), reason="루트 scripts/init_env.py가 없음")


def _load():
    spec = importlib.util.spec_from_file_location("init_env", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def init_env():
    return _load()


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "clone"
    root.mkdir()
    shutil.copy(EXAMPLE, root / ".env.example")
    return root


def test_creates_env_with_project_name(init_env, repo):
    assert init_env.main(repo) == 0

    text = (repo / ".env").read_text(encoding="utf-8")
    assert f"COMPOSE_PROJECT_NAME={init_env.project_name(repo)}" in text
    assert init_env.has_project_name(text)


def test_same_folder_name_gets_different_project_names(init_env, tmp_path):
    a, b = tmp_path / "a" / "game_cat", tmp_path / "b" / "game_cat"

    assert init_env.project_name(a) != init_env.project_name(b)


@pytest.mark.parametrize(
    "content",
    [
        "POSTGRES_PASSWORD=synthetic\n",
        "COMPOSE_PROJECT_NAME=\nPOSTGRES_PASSWORD=synthetic\n",
        'COMPOSE_PROJECT_NAME=""\n',
        "# COMPOSE_PROJECT_NAME=x\n",
    ],
)
def test_existing_env_without_project_name_warns(init_env, repo, capsys, content):
    (repo / ".env").write_text(content, encoding="utf-8")

    assert init_env.main(repo) == 1

    err = capsys.readouterr().err
    assert f"COMPOSE_PROJECT_NAME={init_env.project_name(repo)}" in err
    assert "synthetic" not in err  # .env의 다른 값은 출력하지 않는다
    assert (repo / ".env").read_text(encoding="utf-8") == content  # 내용을 바꾸지 않는다


def test_created_env_has_server_keys_and_prints_no_value(init_env, repo, capsys):
    assert init_env.main(repo) == 0

    text = (repo / ".env").read_text(encoding="utf-8")
    values = dict(line.split("=", 1) for line in text.splitlines() if line and line[0] != "#")
    printed = capsys.readouterr()
    assert all(init_env.has_value(text, name) for name in init_env.SERVER_KEYS)
    leaked = any(
        values[name] in printed.out + printed.err
        for name in ("POSTGRES_PASSWORD", "EMAIL_HMAC_KEY")
    )
    assert not leaked
    assert init_env.main(repo) == 0  # 새로 만든 .env는 다시 실행해도 경고가 없다


def test_generated_secrets_are_safe_for_compose(init_env, repo):
    """`$`가 있으면 compose가 변수로 풀어 값이 바뀐다. 무작위라 여러 번 만들어 본다."""
    example = (repo / ".env.example").read_text(encoding="utf-8")
    pattern = re.compile(r"^(?:POSTGRES_PASSWORD|EMAIL_HMAC_KEY)=[A-Za-z0-9_-]{32,}$", re.M)

    unsafe = sum(len(pattern.findall(init_env.render(example, repo))) != 2 for _ in range(500))
    assert unsafe == 0


def test_created_env_passes_the_server_check(init_env, repo):
    """새로 만든 `.env`로는 서버가 뜬다. DB 주소와 웹 출처는 compose.yaml에 적힌 형식을 쓴다."""
    compose = (SCRIPT.parent.parent / "compose.yaml").read_text(encoding="utf-8")
    url = re.search(r"^ +DATABASE_URL: (\S+)$", compose, re.M).group(1)
    origins = re.search(r"^ +CORS_ORIGINS: (\S+)$", compose, re.M).group(1)
    example = (repo / ".env.example").read_text(encoding="utf-8")

    for _ in range(200):
        text = init_env.render(example, repo)
        env = dict(line.split("=", 1) for line in text.splitlines() if line and line[0] != "#")
        settings = Settings(
            DATABASE_URL=url.replace("${POSTGRES_PASSWORD}", env["POSTGRES_PASSWORD"]),
            CORS_ORIGINS=origins.replace("${WEB_PORT:-3000}", env["WEB_PORT"]),
            GOOGLE_CLIENT_ID=env["GOOGLE_CLIENT_ID"],
            EMAIL_HMAC_KEY=env["EMAIL_HMAC_KEY"],
        )
        check_required_settings(settings)


@pytest.mark.parametrize("missing", ["GOOGLE_CLIENT_ID", "EMAIL_HMAC_KEY"])
def test_existing_env_without_server_key_names_only_that_key(init_env, repo, capsys, missing):
    names = ("COMPOSE_PROJECT_NAME", "GOOGLE_CLIENT_ID", "EMAIL_HMAC_KEY")
    content = "".join(f"{name}={'' if name == missing else 'synthetic'}\n" for name in names)
    (repo / ".env").write_text(content, encoding="utf-8")

    assert init_env.main(repo) == 1

    err = capsys.readouterr().err
    assert [name for name in names if name in err] == [missing]
    assert "synthetic" not in err
    assert (repo / ".env").read_text(encoding="utf-8") == content


def test_existing_complete_env_is_kept(init_env, repo):
    content = (
        "COMPOSE_PROJECT_NAME=game-cat-x-1234\nPOSTGRES_PASSWORD=synthetic\n"
        "GOOGLE_CLIENT_ID=synthetic\nEMAIL_HMAC_KEY=synthetic\n"
    )
    (repo / ".env").write_text(content, encoding="utf-8")

    assert init_env.main(repo) == 0
    assert (repo / ".env").read_text(encoding="utf-8") == content
