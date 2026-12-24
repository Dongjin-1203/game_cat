"""Replace the deployed opponents with weights that cannot see the score (issue #45).

An AI that reads the score reveals it: the model is public and deterministic, so
its inputs in one rally narrow down the score, and with it the match a rally was
cut from (PR #73, F01). The two score inputs are therefore taken out of the
deployed weights without training again:

- the network is given one fixed score forever, by adding `weight * score` of
  the two inputs to the first layer's bias, and
- the two weight columns are set to 0, so whatever score is passed is ignored.

This is exactly the old network playing as if the score never changed, so it
stays inside what it was trained on. Which fixed score plays best was measured
(TIERS); the reaction delays are calibrated again for it.

The new weights get new file names and the old .bin files stay in the folder, as
in every deploy (export.py).

    uv run volley-score-blind            # measure the new set, write nothing
    uv run volley-score-blind --deploy   # also publish it to the web app

The champion is replaced without the 55% match of docs/design.md 4-2: the owner
decided this replacement (issue #45, 2026-12-24).
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from volley_core import constants as C

from .calibrate import TARGET_ELO, TOLERANCE, Layers, verify_elo
from .export import (
    WEB_FILE_PREFIX,
    WEB_MODELS_DIR,
    WebModel,
    champion_identity,
    publish_web_models,
    read_champion,
    read_manifest,
    read_web_model,
    versioned_file,
)

# observe(): own score, opponent's score (both / WIN_SCORE).
SCORE_INPUTS = (16, 17)


@dataclass(frozen=True)
class Setting:
    score: tuple[int, int]  # the fixed (own, opponent) score the weights are given
    reaction_delay: int


# Measured 2026-12-24 with verify_elo (8 seeds x 300 rallies per bot), and again on 8 other seeds.
TIERS = {
    "easy": Setting((13, 13), 7),
    "normal": Setting((13, 13), 6),
    "hard": Setting((13, 13), 4),
    "champion": Setting((7, 7), 0),
}


def is_score_blind(layers: Layers) -> bool:
    return not layers[0][0][:, SCORE_INPUTS].any()


def fix_score(layers: Layers, score: tuple[int, int]) -> Layers:
    """The same network with the score inputs fixed at `score` and their weights 0."""
    (w, b), *rest = layers
    seen = np.array(score, dtype=np.float64) / C.WIN_SCORE
    bias = b.astype(np.float64) + w[:, SCORE_INPUTS].astype(np.float64) @ seen
    w = w.copy()
    w[:, SCORE_INPUTS] = 0.0
    return [(w, bias.astype(np.float32)), *rest]


def blind_models(web_dir: Path, points: int = 300, workers: int | None = None) -> list[WebModel]:
    """The deployed set of `web_dir` with score-blind weights, new delays and
    measured Elo. Raises ValueError if a tier misses its target Elo."""
    models = []
    for old in read_manifest(web_dir)["models"]:
        tier, model_id = old["difficulty"], old["id"]
        setting = TIERS[tier]
        layers, _ = read_web_model(model_id, web_dir)
        if is_score_blind(layers):
            raise ValueError(f"{model_id} is already score-blind")
        layers = fix_score(layers, setting.score)
        v = verify_elo(layers, setting.reaction_delay, 0.0, points, workers=workers)
        target = TARGET_ELO.get(tier)
        print(f"{model_id}: score fixed at {setting.score[0]}:{setting.score[1]}, delay {setting.reaction_delay}, "
              f"elo {old['elo']} -> {v.elo:.0f}" + (f" (target {target:.0f})" if target else ""), flush=True)
        if not v.valid or not math.isfinite(v.elo):
            raise ValueError(f"{model_id}: invalid measurement")
        if target is not None and abs(v.elo - target) > TOLERANCE:
            raise ValueError(f"{model_id}: elo {v.elo:.0f} is more than {TOLERANCE:.0f} from {target:.0f}")
        models.append(WebModel(model_id, layers, {
            **old,
            "file": WEB_FILE_PREFIX + versioned_file(model_id, layers),
            "elo": round(v.elo),
            "temperature": 0.0,
            "reaction_delay": setting.reaction_delay,
        }))
    return models


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Replace the deployed opponents with score-blind weights")
    parser.add_argument("--web-dir", type=Path, default=WEB_MODELS_DIR)
    parser.add_argument("--points", type=int, default=300, help="rallies per bot and seed")
    parser.add_argument("--workers", type=int)
    parser.add_argument("--deploy", action="store_true", help="write the new set (old .bin files are kept)")
    args = parser.parse_args(argv)
    try:
        incumbent = read_champion(args.web_dir)
        if incumbent is None:
            raise ValueError(f"{args.web_dir} has no deployed set")
        models = blind_models(args.web_dir, args.points, args.workers)
        if args.deploy:
            for path in publish_web_models(args.web_dir, models, champion="replace", replace_set=True,
                                           incumbent_id=champion_identity(*incumbent)):
                print(f"wrote {path.name}")
    except ValueError as e:  # ChampionGuardError and WebLockError are ValueErrors
        parser.error(str(e))


if __name__ == "__main__":
    main()
