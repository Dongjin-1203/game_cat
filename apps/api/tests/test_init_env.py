"""루트 `scripts/init_env.py`를 합성 폴더와 합성 .env로 확인한다(실제 .env는 건드리지 않는다)."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import pytest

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


def test_existing_env_with_project_name_is_kept(init_env, repo):
    content = "COMPOSE_PROJECT_NAME=game-cat-x-1234\nPOSTGRES_PASSWORD=synthetic\n"
    (repo / ".env").write_text(content, encoding="utf-8")

    assert init_env.main(repo) == 0
    assert (repo / ".env").read_text(encoding="utf-8") == content
