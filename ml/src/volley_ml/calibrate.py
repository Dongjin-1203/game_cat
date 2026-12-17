"""Difficulty calibration (docs/design.md 4-2).

The web app weakens a trained model with two knobs instead of retraining:
- reaction delay: decide from the observation `reaction_delay` frames ago
- temperature: sample the action from softmax(Q / temperature) instead of argmax

This module replays the browser's ModelAgentController frame by frame
(apps/web/src/game/controllers.ts), measures every (model, delay, temperature)
combination against the rule-bot anchors, and picks the combination whose Elo
is closest to each tier's target. The strongest model with no knobs is the
champion tier.

    uv run volley-calibrate --model stage1=runs:/<id>/onnx --model stage2=models:/volley-agent/3
    uv run volley-calibrate ... --deploy   # also publish the 4 tiers to the web app
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
from volley_core import (
    BOT_STRONG,
    BOT_WEAK,
    action_to_input,
    bot_input,
    init,
    is_terminal,
    mirror_input,
    observe,
    step,
)
from volley_core import constants as C

from .env import FRAME_SKIP
from .evaluate import MatchResult, elo_from_results
from .export import WEB_MODELS_DIR, deploy_to_web, mlp_forward, onnx_to_mlp

# Targets on the per-point bot scale. One playtest put the developer near 1155
# (1 point of 16 vs a 1625 model). Within a first-to-15 match a ~55 Elo
# per-point edge already wins ~80% of matches, so tiers are spaced wider than
# that to stay distinct for players of different skill. Revisit with real
# human results once matches are recorded (M3).
TARGET_ELO = {"easy": 950.0, "normal": 1100.0, "hard": 1250.0}
TIER_WEB = {
    "easy": ("volley-easy", "아기 고양이"),
    "normal": ("volley-normal", "훈련생 고양이"),
    "hard": ("volley-hard", "베테랑 고양이"),
    "champion": ("volley-champion", "챔피언 고양이"),
}
DELAYS = (0, 2, 4, 6, 8, 10, 12, 16)
TEMPERATURES = (0.0, 0.05, 0.1, 0.2, 0.3)
# A combination this close to the target is good enough; among those prefer
# no randomness, then the smallest delay (design 4-2: delay looks more natural
# than noise).
TOLERANCE = 40.0
MAX_FRAMES_PER_GAME = 60 * 60 * 10

Layers = list[tuple[np.ndarray, np.ndarray]]


def choose_action(q: np.ndarray, temperature: float, rng: np.random.Generator) -> int:
    """Same rule as chooseAction() in controllers.ts."""
    best = int(np.argmax(q))
    if temperature <= 0:
        return best
    p = np.exp((q - q[best]) / temperature)
    return int(rng.choice(len(q), p=p / p.sum()))


class WebAgent:
    """Frame-level port of ModelAgentController (apps/web/src/game/controllers.ts)."""

    def __init__(self, layers: Layers, temperature: float, reaction_delay: int, rng: np.random.Generator,
                 frame_skip: int = FRAME_SKIP):
        self.layers = layers
        self.temperature = temperature
        self.reaction_delay = reaction_delay
        self.rng = rng
        self.frame_skip = frame_skip
        self.action = 0
        self.counter = 0
        self.history: list[list[float]] = []

    def next(self, state, side: int) -> int:
        self.history.append(observe(state, side))
        if len(self.history) > self.reaction_delay + 1:
            self.history.pop(0)
        if state.phase == C.PHASE_PAUSE:
            self.counter = 0
            return 0
        if self.counter % self.frame_skip == 0:
            obs = np.asarray(self.history[0], dtype=np.float32)[None, :]
            q = mlp_forward(self.layers, obs)[0]
            self.action = choose_action(q, self.temperature, self.rng)
        self.counter += 1
        return mirror_input(action_to_input(self.action), side)


def play_vs_bot(layers: Layers, temperature: float, reaction_delay: int, level: int, n_points: int,
                seed: int) -> MatchResult:
    """Plays `n_points` rallies against a rule bot, alternating sides every game."""
    rng = np.random.default_rng(seed)
    won = lost = 0
    game = 0
    while won + lost < n_points:
        side = game % 2
        agent = WebAgent(layers, temperature, reaction_delay, rng)
        s = init(seed * 1000 + game)
        for _ in range(MAX_FRAMES_PER_GAME):
            if is_terminal(s) or won + lost >= n_points:
                break
            a = agent.next(s, side)
            b = bot_input(s, 1 - side, level)
            before = (s.score[0], s.score[1])
            if side == 0:
                step(s, a, b)
            else:
                step(s, b, a)
            if s.score[side] > before[side]:
                won += 1
            elif s.score[1 - side] > before[1 - side]:
                lost += 1
        game += 1
    return MatchResult("bot-weak" if level == BOT_WEAK else "bot-strong", won, lost)


@dataclass
class Trial:
    model: str
    reaction_delay: int
    temperature: float
    weak_share: float
    strong_share: float
    elo: float


def measure(model: str, layers: Layers, reaction_delay: int, temperature: float, n_points: int,
            seed: int) -> Trial:
    # The same seed for every combination (common random numbers) makes their
    # differences less noisy than their absolute values.
    weak = play_vs_bot(layers, temperature, reaction_delay, BOT_WEAK, n_points, seed)
    strong = play_vs_bot(layers, temperature, reaction_delay, BOT_STRONG, n_points, seed + 1)
    return Trial(model, reaction_delay, temperature, weak.share, strong.share, elo_from_results([weak, strong]))


def _measure_task(args) -> Trial:
    return measure(*args)


VERIFY_SEEDS = (2025, 7, 99, 1234, 555, 31, 4242, 808)


def _play_task(args) -> MatchResult:
    return play_vs_bot(*args)


def verify_elo(layers: Layers, reaction_delay: int, temperature: float, n_points: int,
               seeds=VERIFY_SEEDS, workers: int | None = None) -> float:
    """Re-measures one setting over many seeds (games within a seed are
    correlated, so one 300-point sample can be off by ~50 Elo near steep knobs)."""
    tasks = [(layers, temperature, reaction_delay, level, n_points, seed + level)
             for level in (BOT_WEAK, BOT_STRONG) for seed in seeds]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(_play_task, tasks))
    pooled = []
    for level, name in ((BOT_WEAK, "bot-weak"), (BOT_STRONG, "bot-strong")):
        rs = [r for r, t in zip(results, tasks) if t[3] == level]
        pooled.append(MatchResult(name, sum(r.points_won for r in rs), sum(r.points_lost for r in rs)))
    return elo_from_results(pooled)


def pick(trials: list[Trial], target: float, tolerance: float = TOLERANCE) -> Trial:
    close = [t for t in trials if abs(t.elo - target) <= tolerance]
    if close:
        return min(close, key=lambda t: (t.temperature, t.reaction_delay, abs(t.elo - target)))
    return min(trials, key=lambda t: abs(t.elo - target))


def calibrate(models: dict[str, Layers], n_points: int, seed: int = 2024, workers: int | None = None,
              delays=DELAYS, temperatures=TEMPERATURES) -> tuple[list[Trial], dict[str, Trial]]:
    tasks = [
        (name, layers, d, t, n_points, seed)
        for (name, layers), d, t in itertools.product(models.items(), delays, temperatures)
    ]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        trials = list(pool.map(_measure_task, tasks))
    unmodified = [t for t in trials if t.reaction_delay == 0 and t.temperature == 0]
    chosen = {tier: pick(trials, target) for tier, target in TARGET_ELO.items()}
    chosen["champion"] = max(unmodified, key=lambda t: t.elo)
    return trials, chosen


def _load_onnx(uri: str):
    import mlflow
    import onnx

    local = Path(mlflow.artifacts.download_artifacts(uri))
    path = local if local.is_file() else next(local.rglob("*.onnx"))
    return path, onnx.load(str(path), load_external_data=True)


def _registry_version(source: str) -> str:
    """Model Registry version for a source URI, registering run artifacts once."""
    import mlflow

    from .tracking import REGISTERED_MODEL

    if source.startswith(f"models:/{REGISTERED_MODEL}/"):
        return source.rsplit("/", 1)[1]
    client = mlflow.MlflowClient()
    if source.startswith("runs:/"):
        run_id = source.split("/")[1]
        existing = client.search_model_versions(f"name='{REGISTERED_MODEL}' and run_id='{run_id}'")
        if existing:
            return str(min(int(v.version) for v in existing))
    return mlflow.register_model(source, REGISTERED_MODEL).version


def main() -> None:
    parser = argparse.ArgumentParser(description="Calibrate difficulty tiers with reaction delay and temperature")
    parser.add_argument("--model", action="append", required=True,
                        help="name=uri of an ONNX model, e.g. stage2=models:/volley-agent/3 (repeatable)")
    parser.add_argument("--points", type=int, default=300, help="rallies per bot for each combination")
    parser.add_argument("--workers", type=int)
    parser.add_argument("--deploy", action="store_true", help="publish the 4 tiers to the web app")
    parser.add_argument("--web-dir", type=Path, default=WEB_MODELS_DIR)
    args = parser.parse_args()

    import mlflow

    from .tracking import REGISTERED_MODEL, setup_mlflow

    setup_mlflow()
    sources = dict(m.split("=", 1) for m in args.model)
    onnx_files, models = {}, {}
    for name, uri in sources.items():
        onnx_files[name], model = _load_onnx(uri)
        models[name] = onnx_to_mlp(model)

    with mlflow.start_run(run_name="calibration"):
        mlflow.log_params({"points": args.points, **{f"model.{k}": v for k, v in sources.items()},
                           **{f"target.{k}": v for k, v in TARGET_ELO.items()}})
        trials, chosen = calibrate(models, args.points, workers=args.workers)
        mlflow.log_dict({"trials": [asdict(t) for t in trials]}, "calibration/trials.json")
        mlflow.log_dict({k: asdict(v) for k, v in chosen.items()}, "calibration/chosen.json")
        for t in sorted(trials, key=lambda t: (t.model, t.reaction_delay, t.temperature)):
            print(f"{t.model:>8} delay={t.reaction_delay:>2} temp={t.temperature:.2f}  "
                  f"weak={t.weak_share:.2f} strong={t.strong_share:.2f} elo={t.elo:6.0f}")
        print()
        for tier, t in chosen.items():
            # The grid picks the setting; the shown Elo comes from a larger re-measurement.
            grid_elo = t.elo
            t.elo = verify_elo(models[t.model], t.reaction_delay, t.temperature, args.points, workers=args.workers)
            target = TARGET_ELO.get(tier, math.nan)
            print(f"{tier:>8}: {t.model} delay={t.reaction_delay} temp={t.temperature} "
                  f"elo={t.elo:.0f} (grid {grid_elo:.0f}, target {target:.0f})")
            mlflow.log_metrics({f"{tier}/elo": t.elo, f"{tier}/grid_elo": grid_elo,
                                f"{tier}/reaction_delay": t.reaction_delay, f"{tier}/temperature": t.temperature})
        mlflow.log_dict({k: asdict(v) for k, v in chosen.items()}, "calibration/chosen_verified.json")

        if not args.deploy:
            return
        # The tier set replaces whatever the web app listed before.
        args.web_dir.mkdir(parents=True, exist_ok=True)
        for f in [*args.web_dir.glob("*.bin"), args.web_dir / "manifest.json"]:
            f.unlink(missing_ok=True)
        client = mlflow.MlflowClient()
        for tier, t in chosen.items():
            model_id, display = TIER_WEB[tier]
            source = sources[t.model]
            deploy_to_web(onnx_files[t.model], model_id, display, tier, t.elo, source, args.web_dir,
                          t.temperature, t.reaction_delay)
            version = _registry_version(source)
            client.set_registered_model_alias(REGISTERED_MODEL, tier, version)
            client.set_model_version_tag(REGISTERED_MODEL, version, f"knobs.{tier}", json.dumps(
                {"reaction_delay": t.reaction_delay, "temperature": t.temperature, "elo": round(t.elo)}))
            print(f"deployed {tier}: {display} <- {source} (v{version})")


if __name__ == "__main__":
    main()
