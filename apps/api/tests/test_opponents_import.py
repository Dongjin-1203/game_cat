"""공개 manifest로 상대 등록(테스트 DB). manifest 값은 합성이다."""

from __future__ import annotations

import copy
import hashlib
import json
import struct
from pathlib import Path

import pytest
from sqlalchemy import select
from volley_core import NUM_ACTIONS, OBS_SIZE
from volley_core.constants import RULES_VERSION

from game_cat_api.config import get_settings
from game_cat_api.models import AiModel
from game_cat_api.opponents_import import _score_columns, register
from tests.support import BASE

REPO_MANIFEST = Path(get_settings().model_weights_dir) / "manifest.json"
WEIGHTS = bytes(4 * ((OBS_SIZE + 1) * 8 + (8 + 1) * NUM_ACTIONS))
WEIGHTS_SHA256 = hashlib.sha256(WEIGHTS).hexdigest()


@pytest.fixture
def weights_dir(tmp_path):
    for name in ("volley-synthetic", "a", "b", "ok", "sampling", "bad-layers"):
        (tmp_path / f"{name}.bin").write_bytes(WEIGHTS)
    return tmp_path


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


def test_field_names_map_to_the_model(db, weights_dir):
    report = register(db, {"models": [entry()]}, weights_dir)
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
        "weights_sha256": WEIGHTS_SHA256,
        "score_blind": True,
    }
    assert model.source is None
    assert (model.name, model.difficulty, model.elo) == ("합성 고양이", "normal", 1100.0)
    # manifest에 없으면 빈 소개와 opponent_id
    assert (model.tagline, model.character_key) == ("", "volley-synthetic")
    assert model.retired_at is None


def test_running_twice_creates_no_duplicates(db, weights_dir):
    manifest = {"models": [entry("a"), entry("b", difficulty="hard")]}
    register(db, manifest, weights_dir)
    db.commit()
    again = register(db, copy.deepcopy(manifest), weights_dir)
    db.commit()

    assert sorted(again.unchanged) == ["a", "b"] and again.added == again.replaced == []
    assert len(rows(db)) == 2


def test_changed_entry_retires_the_current_deployment(db, weights_dir):
    register(db, {"models": [entry(elo=1100)]}, weights_dir)
    db.commit()
    report = register(db, {"models": [entry(elo=1150)]}, weights_dir)
    db.commit()

    assert report.replaced == ["volley-synthetic"]
    old, new = rows(db)
    assert old.retired_at is not None and old.elo == 1100.0
    assert new.retired_at is None and new.elo == 1150.0


def test_changed_weights_retire_the_current_deployment(db, weights_dir):
    """같은 이름의 파일이 바뀌면 다시 등록해야 새 해시로 대조한다."""
    register(db, {"models": [entry()]}, weights_dir)
    db.commit()
    (weights_dir / "volley-synthetic.bin").write_bytes(b"\x01" + WEIGHTS[1:])
    report = register(db, {"models": [entry()]}, weights_dir)
    db.commit()

    assert report.replaced == ["volley-synthetic"]
    old, new = rows(db)
    assert old.model["weights_sha256"] == WEIGHTS_SHA256 != new.model["weights_sha256"]


def with_weight(row: int, column: int, value: float) -> bytes:
    """첫 층(출력 8개)의 값 하나만 바꾼 가중치."""
    weights = bytearray(WEIGHTS)
    struct.pack_into("<f", weights, 4 * (row * OBS_SIZE + column), value)
    return bytes(weights)


@pytest.mark.parametrize(
    ("column", "value", "blind"),
    [
        (16, 1e-30, False),  # 내 점수
        (17, -0.5, False),  # 상대 점수
        (16, float("nan"), False),
        (16, -0.0, True),
        (15, 0.5, True),
        (18, 0.5, True),
    ],
)
def test_score_blind_mark_comes_from_the_weights(db, weights_dir, column, value, blind):
    """첫 층 점수 칸 두 개가 모두 0일 때만 표시한다. 마지막 출력의 값 하나만 달라도 표시하지 않는다."""
    (weights_dir / "a.bin").write_bytes(with_weight(7, column, value))
    # manifest가 스스로 주장하는 값은 믿지 않는다.
    register(db, {"models": [entry("a", score_blind=True)]}, weights_dir)
    db.commit()
    [model] = rows(db)
    assert model.model.get("score_blind") == (True if blind else None)


def test_only_score_columns_change_the_observation():
    assert _score_columns() == [16, 17]


def test_currently_published_opponents_are_not_marked(db):
    """지금 공개된 가중치는 점수를 본다. AI가 가중치를 바꾸는 PR에서 이 기대값도 바꾼다."""
    register(db, json.loads(REPO_MANIFEST.read_text(encoding="utf-8")), REPO_MANIFEST.parent)
    db.commit()
    assert len(rows(db)) > 0
    assert not any("score_blind" in m.model for m in rows(db))


def test_incompatible_or_invalid_entries_are_not_registered(db, weights_dir):
    manifest = {
        "models": [
            entry("old-rules", rules_version=RULES_VERSION - 1),
            entry("wrong-obs", obs_size=OBS_SIZE + 1),
            entry("wrong-actions", num_actions=NUM_ACTIONS + 1),
            entry("other-game", game_id="no-such-game"),
            entry("bad-difficulty", difficulty="legend"),
            {k: v for k, v in entry("no-file").items() if k != "file"},
            entry("no-weights"),
            entry("sampling", temperature=0.05),
            entry("bad-layers", layers=[[OBS_SIZE, 9], [9, NUM_ACTIONS]]),
            entry("escape", file="/models/..\\ok.bin"),
            entry("ok"),
        ]
    }
    report = register(db, manifest, weights_dir)
    db.commit()

    assert report.added == ["ok"]
    assert [label for label, _ in report.skipped] == [
        "old-rules",
        "wrong-obs",
        "wrong-actions",
        "other-game",
        "bad-difficulty",
        "no-file",
        "no-weights",
        "sampling",
        "bad-layers",
        "escape",
    ]
    assert "temperature" in dict(report.skipped)["sampling"]
    assert [m.opponent_id for m in rows(db)] == ["ok"]


def test_repository_manifest_registers_and_lists_without_source(client, db):
    manifest = json.loads(REPO_MANIFEST.read_text(encoding="utf-8"))
    report = register(db, manifest, REPO_MANIFEST.parent)
    db.commit()
    assert report.skipped == [] and len(report.added) == len(manifest["models"])

    items = client.get(f"{BASE}/games/volleyball/opponents").json()["items"]
    assert {i["opponent_id"] for i in items} == {m["id"] for m in manifest["models"]}
    # 서버 전용 해시는 DB에만 있고 응답에 나가지 않는다
    assert all(len(m.model["weights_sha256"]) == 64 for m in rows(db))
    assert "sha256" not in json.dumps(items)
    # MLflow 출처는 응답에 나가지 않는다
    assert all("source" not in i and "source" not in i["model"] for i in items)
