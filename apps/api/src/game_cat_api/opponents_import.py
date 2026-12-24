"""공개 manifest(`apps/web/public/models/manifest.json`)를 읽어 AI 상대를 `ai_models`에 등록한다.

실행: `python -m game_cat_api.opponents_import <manifest.json>` (DATABASE_URL의 DB에 쓴다).

manifest 항목은 snake_case이고 `game_id`를 가진다(ai-plan.md 5장). 이름 대응:
`file` → `model.url`, `id` → `opponent_id`, `algo` → `algorithm`, `game_id` → `game_id`.
브라우저 실행값(`layers`, `rules_version`, `obs_size`, `num_actions`, `frame_skip`, `temperature`,
`reaction_delay`)은 `model`에 넣는다. MLflow 출처(`source`)는 공개 manifest에 없으므로 비워 둔다.
가중치 파일은 manifest와 같은 폴더에서 `file`의 이름으로 읽고, SHA-256을 `model.weights_sha256`에 넣는다
(서버가 AI 입력을 대조할 때 쓰는 값이고 공개 응답에는 나가지 않는다).
가중치 첫 층에서 점수 두 칸의 값이 모두 0이면 `model.score_blind`를 true로 둔다. manifest의 값은 믿지
않고 파일로 확인하며, 0이 아니면 칸을 넣지 않는다(학습용 사본은 표시가 있는 배포의 경기만 쓴다).
`tagline`·`character_key`는 manifest에 있으면 쓰고, 없으면 빈 소개와 `opponent_id`를 쓴다.

다시 돌려도 중복이 생기지 않는다.
- 같은 상대의 현재 배포와 내용이 같으면 그대로 둔다.
- 내용이 다르면 현재 배포를 내리고(`retired_at`) 새 배포를 넣는다.
- 지금 코어와 맞지 않는 상대(`is_compatible`), 등록되지 않은 게임, 모르는 난이도·알고리즘은 넣지 않는다.
- 서버가 AI 입력을 재현할 수 없는 상대(가중치 파일 없음, 온도 0 초과, 모양이 맞지 않음)도 넣지 않는다.
- manifest에 없는 기존 상대는 건드리지 않는다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, get_args

from sqlalchemy import select
from sqlalchemy.orm import Session
from volley_core import ModelError, init, load_model, observe

from game_cat_api.ai_check import (
    AI_SIDE,
    SCORE_BLIND_KEY,
    WEIGHTS_SHA256_KEY,
    CheckUnavailable,
    weights_path,
)
from game_cat_api.db import get_sessionmaker
from game_cat_api.models import AiModel, Game
from game_cat_api.schemas import Algorithm, Difficulty
from game_cat_api.security import utcnow
from game_cat_api.services import is_compatible

MODEL_KEYS = (
    "layers",
    "rules_version",
    "obs_size",
    "num_actions",
    "frame_skip",
    "temperature",
    "reaction_delay",
)
REQUIRED_KEYS = ("game_id", "id", "name", "difficulty", "algo", "file", *MODEL_KEYS)


@dataclass
class ImportReport:
    added: list[str] = field(default_factory=list)
    replaced: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    # (opponent_id 또는 항목 번호, 이유)
    skipped: list[tuple[str, str]] = field(default_factory=list)


def _score_columns() -> list[int]:
    """관측에서 점수가 들어가는 칸. 점수만 바꿔 보고 달라지는 칸을 찾는다."""
    state = init(0)
    before = observe(state, AI_SIDE)
    state.score[0] = state.score[1] = 1
    after = observe(state, AI_SIDE)
    columns = [i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b]
    if len(columns) != 2:
        raise RuntimeError("cannot find the score columns of the observation")
    return columns


def is_score_blind(layers: list[list[int]], weights: bytes) -> bool:
    """첫 층(출력마다 입력 수만큼, float32)에서 점수 칸에 곱하는 값이 모두 0인지."""
    n_in, n_out = layers[0]
    first = struct.unpack_from(f"<{n_in * n_out}f", weights)
    return all(w == 0 for column in _score_columns() for w in first[column::n_in])


def _weights_facts(entry: dict[str, Any], weights_dir: Path) -> dict[str, Any]:
    """서버가 재현할 수 있는 모델인지 확인하고 `model`에 넣을 서버 전용 칸을 준다. 아니면 ValueError."""
    try:
        weights = weights_path(weights_dir, str(entry["file"])).read_bytes()
    except (CheckUnavailable, OSError):
        raise ValueError("weights file cannot be read") from None
    try:
        load_model(entry, weights)
    except ModelError as exc:
        raise ValueError(f"cannot be verified on the server: {exc}") from None
    facts: dict[str, Any] = {WEIGHTS_SHA256_KEY: hashlib.sha256(weights).hexdigest()}
    if is_score_blind(entry["layers"], weights):
        facts[SCORE_BLIND_KEY] = True
    return facts


def to_ai_model(
    entry: dict[str, Any], *, weights_facts: dict[str, Any], deployed_at: datetime
) -> AiModel:
    """manifest 항목 하나를 새 배포 행으로 옮긴다. 저장하지 않는다."""
    return AiModel(
        deployment_id=uuid.uuid4(),
        game_id=entry["game_id"],
        opponent_id=entry["id"],
        name=entry["name"],
        tagline=entry.get("tagline", ""),
        character_key=entry.get("character_key", entry["id"]),
        difficulty=entry["difficulty"],
        algorithm=entry["algo"],
        elo=float(entry["elo"]) if entry.get("elo") is not None else None,
        model={
            "url": entry["file"],
            **{k: entry[k] for k in MODEL_KEYS},
            **weights_facts,
        },
        source=None,
        deployed_at=deployed_at,
    )


def _same(current: AiModel, new: AiModel) -> bool:
    keys = ("name", "tagline", "character_key", "difficulty", "algorithm", "elo", "model")
    return all(getattr(current, k) == getattr(new, k) for k in keys)


def _problem(entry: Any) -> str | None:
    if not isinstance(entry, dict):
        return "not an object"
    missing = [k for k in REQUIRED_KEYS if k not in entry]
    if missing:
        return f"missing {', '.join(missing)}"
    if entry["difficulty"] not in get_args(Difficulty):
        return "unknown difficulty"
    if entry["algo"] not in get_args(Algorithm):
        return "unknown algorithm"
    return None


def register(
    db: Session, manifest: dict[str, Any], weights_dir: Path, *, now: datetime | None = None
) -> ImportReport:
    """manifest의 상대를 등록한다. 커밋은 하지 않는다(호출한 쪽이 한다)."""
    now = now or utcnow()
    report = ImportReport()
    for index, entry in enumerate(manifest.get("models", [])):
        label = entry.get("id", f"#{index}") if isinstance(entry, dict) else f"#{index}"
        problem = _problem(entry)
        if problem:
            report.skipped.append((label, problem))
            continue
        game = db.get(Game, entry["game_id"])
        if game is None:
            report.skipped.append((label, "unknown game"))
            continue
        if not is_compatible(game, AiModel(model=entry)):
            report.skipped.append((label, "incompatible with the current core"))
            continue
        try:
            facts = _weights_facts(entry, weights_dir)
        except ValueError as exc:
            report.skipped.append((label, str(exc)))
            continue
        new = to_ai_model(entry, weights_facts=facts, deployed_at=now)
        current = db.scalars(
            select(AiModel).where(
                AiModel.game_id == new.game_id,
                AiModel.opponent_id == new.opponent_id,
                AiModel.retired_at.is_(None),
            )
        ).one_or_none()
        if current is not None and _same(current, new):
            report.unchanged.append(label)
            continue
        if current is not None:
            current.retired_at = now
            # 부분 유일 인덱스(현재 배포는 상대마다 하나)를 지키려고 내린 것을 먼저 쓴다.
            db.flush()
            report.replaced.append(label)
        else:
            report.added.append(label)
        db.add(new)
        db.flush()
    return report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="공개 manifest로 AI 상대를 등록한다.")
    parser.add_argument("manifest", type=Path, help="manifest.json 경로")
    args = parser.parse_args(argv)
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))

    with get_sessionmaker()() as db:
        report = register(db, manifest, args.manifest.parent)
        db.commit()
    print(
        f"added={len(report.added)} replaced={len(report.replaced)} "
        f"unchanged={len(report.unchanged)} skipped={len(report.skipped)}"
    )
    for label, reason in report.skipped:
        print(f"skipped {label}: {reason}")


if __name__ == "__main__":
    main()
