"""공개 manifest로 상대 등록(테스트 DB). manifest 값은 합성이다."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from sqlalchemy import select
from volley_core import NUM_ACTIONS, OBS_SIZE
from volley_core.constants import RULES_VERSION

from game_cat_api.models import AiModel
from game_cat_api.opponents_import import register
from tests.support import BASE

REPO_MANIFEST = Path(__file__).resolve().parents[3] / "apps/web/public/models/manifest.json"


def entry(opponent_id: str = "volley-synthetic", **overrides):
    value = {
        "game_id": "volleyball",
        "id": opponent_id,
        "name": "합성 고양이",
        "difficulty": "normal",
        "algo": "dqn",
        "file": f"/models/{opponent_id}.bin",
        "layers": [[OBS_SIZE, 8], [8, NUM_ACTIONS]],
        "elo": 1100,
        "rules_version": RULES_VERSION,
        "obs_size": OBS_SIZE,
        "num_actions": NUM_ACTIONS,
        "frame_skip": 4,
        "temperature": 0.0,
        "reaction_delay": 6,
    }
    value.update(overrides)
    return value


def rows(db):
    db.expire_all()
    return db.scalars(select(AiModel).order_by(AiModel.deployed_at)).all()


def test_field_names_map_to_the_model(db):
    report = register(db, {"models": [entry()]})
    db.commit()

    assert report.added == ["volley-synthetic"]
    [model] = rows(db)
    assert model.opponent_id == "volley-synthetic"  # id
    assert model.algorithm == "dqn"  # algo
    assert model.game_id == "volleyball"  # game_id
    assert model.model["url"] == "/models/volley-synthetic.bin"  # file
    assert model.model == {
        "url": "/models/volley-synthetic.bin",
        "layers": [[OBS_SIZE, 8], [8, NUM_ACTIONS]],
        "rules_version": RULES_VERSION,
        "obs_size": OBS_SIZE,
        "num_actions": NUM_ACTIONS,
        "frame_skip": 4,
        "temperature": 0.0,
        "reaction_delay": 6,
    }
    assert model.source is None
    assert (model.name, model.difficulty, model.elo) == ("합성 고양이", "normal", 1100.0)
    # manifest에 없으면 빈 소개와 opponent_id
    assert (model.tagline, model.character_key) == ("", "volley-synthetic")
    assert model.retired_at is None


def test_running_twice_creates_no_duplicates(db):
    manifest = {"models": [entry("a"), entry("b", difficulty="hard")]}
    register(db, manifest)
    db.commit()
    again = register(db, copy.deepcopy(manifest))
    db.commit()

    assert sorted(again.unchanged) == ["a", "b"] and again.added == again.replaced == []
    assert len(rows(db)) == 2


def test_changed_entry_retires_the_current_deployment(db):
    register(db, {"models": [entry(elo=1100)]})
    db.commit()
    report = register(db, {"models": [entry(elo=1150)]})
    db.commit()

    assert report.replaced == ["volley-synthetic"]
    old, new = rows(db)
    assert old.retired_at is not None and old.elo == 1100.0
    assert new.retired_at is None and new.elo == 1150.0


def test_incompatible_or_invalid_entries_are_not_registered(db):
    manifest = {
        "models": [
            entry("old-rules", rules_version=RULES_VERSION - 1),
            entry("wrong-obs", obs_size=OBS_SIZE + 1),
            entry("wrong-actions", num_actions=NUM_ACTIONS + 1),
            entry("other-game", game_id="no-such-game"),
            entry("bad-difficulty", difficulty="legend"),
            {k: v for k, v in entry("no-file").items() if k != "file"},
            entry("ok"),
        ]
    }
    report = register(db, manifest)
    db.commit()

    assert report.added == ["ok"]
    assert [label for label, _ in report.skipped] == [
        "old-rules",
        "wrong-obs",
        "wrong-actions",
        "other-game",
        "bad-difficulty",
        "no-file",
    ]
    assert [m.opponent_id for m in rows(db)] == ["ok"]


@pytest.mark.skipif(
    not REPO_MANIFEST.is_file(), reason="저장소의 웹 manifest가 없는 환경(api 이미지)이라 건너뜀"
)
def test_repository_manifest_registers_and_lists_without_source(client, db):
    manifest = json.loads(REPO_MANIFEST.read_text(encoding="utf-8"))
    report = register(db, manifest)
    db.commit()
    assert report.skipped == [] and len(report.added) == len(manifest["models"])

    items = client.get(f"{BASE}/games/volleyball/opponents").json()["items"]
    assert {i["opponent_id"] for i in items} == {m["id"] for m in manifest["models"]}
    # MLflow 출처는 응답에 나가지 않는다
    assert all("source" not in i and "source" not in i["model"] for i in items)
