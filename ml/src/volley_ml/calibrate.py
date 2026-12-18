"""Difficulty calibration (docs/design.md 4-2).

The web app weakens a trained model with two knobs instead of retraining:
- reaction delay: decide from the observation `reaction_delay` frames ago
- temperature: sample the action from softmax(Q / temperature) instead of argmax

This module replays the browser's ModelAgentController frame by frame
(apps/web/src/game/controllers.ts), measures every (model, delay, temperature)
combination against the rule-bot anchors, and picks the combination whose Elo
is closest to each tier's target. The strongest model with no knobs is the
champion tier.

A game stopped by MAX_FRAMES_PER_GAME (a rally that never ends) makes the
measurement incomplete. It is measured again with a shifted seed, at most
MAX_EVAL_RETRIES times; a measurement still incomplete after that is invalid.
Invalid trials are never picked, and --deploy refuses to touch the web app or
the registry if any tier's verification is invalid.

    uv run volley-calibrate --model stage1=runs:/<id>/onnx --model stage2=models:/volley-agent/3
    uv run volley-calibrate ... --deploy   # also publish the 4 tiers to the web app
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import shutil
import tempfile
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, replace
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
from .evaluate import MAX_EVAL_RETRIES, RETRY_SEED_STEP, MatchResult, check_points, elo_from_results
from .export import WEB_MODELS_DIR, ModelSource, deploy_to_web, mlp_forward, onnx_to_mlp, resolve_model_source
from .policies import choose_action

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
                seed: int, max_frames_per_game: int = MAX_FRAMES_PER_GAME) -> MatchResult:
    """Plays `n_points` rallies against a rule bot, alternating sides every game.

    A game that reaches `max_frames_per_game` ends the call at once, with the
    rallies decided so far and capped_games=1 (not `complete`). Every other game
    is played to its end, so the call always returns; a total frame budget
    guards that too."""
    name = "bot-weak" if level == BOT_WEAK else "bot-strong"
    rng = np.random.default_rng(seed)
    won = lost = 0
    game = 0
    frames_left = max(1, n_points) * max_frames_per_game
    while won + lost < n_points:
        side = game % 2
        agent = WebAgent(layers, temperature, reaction_delay, rng)
        s = init(seed * 1000 + game)
        for _ in range(max_frames_per_game):
            if is_terminal(s) or won + lost >= n_points:
                break
            if frames_left <= 0:
                return MatchResult(name, won, lost, n_points, 1)
            frames_left -= 1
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
        if not is_terminal(s) and won + lost < n_points:
            return MatchResult(name, won, lost, n_points, 1)  # the game hit the frame cap
        game += 1
    return MatchResult(name, won, lost, n_points, 0)


@dataclass
class Trial:
    model: str
    reaction_delay: int
    temperature: float
    weak_share: float
    strong_share: float
    elo: float
    # False when some requested rally was never decided, even after retries.
    valid: bool = True
    retries: int = 0
    capped_games: int = 0  # over all attempts
    # Decided / requested rallies per bot in the last attempt.
    weak_points: int = 0
    weak_points_requested: int = 0
    strong_points: int = 0
    strong_points_requested: int = 0


def measure(model: str, layers: Layers, reaction_delay: int, temperature: float, n_points: int,
            seed: int, max_frames_per_game: int = MAX_FRAMES_PER_GAME) -> Trial:
    # The same seed for every combination (common random numbers) makes their
    # differences less noisy than their absolute values.
    check_points(n_points)
    capped = 0
    for attempt in range(MAX_EVAL_RETRIES + 1):
        s = seed + attempt * RETRY_SEED_STEP
        weak = play_vs_bot(layers, temperature, reaction_delay, BOT_WEAK, n_points, s, max_frames_per_game)
        strong = play_vs_bot(layers, temperature, reaction_delay, BOT_STRONG, n_points, s + 1, max_frames_per_game)
        capped += weak.capped_games + strong.capped_games
        valid = weak.complete and strong.complete
        if valid:
            break
    return Trial(model, reaction_delay, temperature, weak.share, strong.share,
                 elo_from_results([weak, strong]) if valid else math.nan, valid, attempt, capped,
                 weak.points, weak.points_requested, strong.points, strong.points_requested)


def _measure_task(args) -> Trial:
    return measure(*args)


VERIFY_SEEDS = (2025, 7, 99, 1234, 555, 31, 4242, 808)


def _play_task(args) -> MatchResult:
    return play_vs_bot(*args)


@dataclass
class Verification:
    elo: float  # NaN when invalid
    valid: bool
    retries: int
    capped_games: int  # over all attempts
    # Decided / requested rallies per bot in the last attempt, summed over seeds.
    weak_points: int
    weak_points_requested: int
    strong_points: int
    strong_points_requested: int


def verify_elo(layers: Layers, reaction_delay: int, temperature: float, n_points: int,
               seeds=VERIFY_SEEDS, workers: int | None = None,
               max_frames_per_game: int = MAX_FRAMES_PER_GAME) -> Verification:
    """Re-measures one setting over many seeds (games within a seed are
    correlated, so one 300-point sample can be off by ~50 Elo near steep knobs).
    Invalid if any seed against either bot leaves a rally undecided after the retries.
    `seeds` is read once (an iterator would be empty on the second bot or attempt)
    and must not be empty; the Elo needs every task of both bots complete."""
    check_points(n_points)
    seeds = tuple(seeds)
    if not seeds:
        raise ValueError("verify_elo needs at least one seed")
    capped = 0
    for attempt in range(MAX_EVAL_RETRIES + 1):
        shift = attempt * RETRY_SEED_STEP
        tasks = [(layers, temperature, reaction_delay, level, n_points, seed + shift + level, max_frames_per_game)
                 for level in (BOT_WEAK, BOT_STRONG) for seed in seeds]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(_play_task, tasks))
        capped += sum(r.capped_games for r in results)
        counts, pooled = [], []
        for level, name in ((BOT_WEAK, "bot-weak"), (BOT_STRONG, "bot-strong")):
            rs = [r for r, t in zip(results, tasks) if t[3] == level]
            done, requested = sum(r.points for r in rs), sum(r.points_requested for r in rs)
            counts += [done, requested]
            pooled.append(MatchResult(name, sum(r.points_won for r in rs), sum(r.points_lost for r in rs),
                                      requested, sum(r.capped_games for r in rs)))
        # Both bots must have played every seed to the end: a missing bot never enters the Elo.
        valid = (len(results) == 2 * len(seeds) and all(r.complete for r in results)
                 and all(m.complete and m.points_requested == n_points * len(seeds) for m in pooled))
        if valid:
            break
    return Verification(elo_from_results(pooled) if valid else math.nan, valid, attempt, capped, *counts)


def pick(trials: list[Trial], target: float, tolerance: float = TOLERANCE) -> Trial:
    """Only valid trials compete; raises ValueError if there is none."""
    valid = [t for t in trials if t.valid]
    if not valid:
        raise ValueError("no valid trial to pick from")
    close = [t for t in valid if abs(t.elo - target) <= tolerance]
    if close:
        return min(close, key=lambda t: (t.temperature, t.reaction_delay, abs(t.elo - target)))
    return min(valid, key=lambda t: abs(t.elo - target))


def calibrate(models: dict[str, Layers], n_points: int, seed: int = 2024, workers: int | None = None,
              delays=DELAYS, temperatures=TEMPERATURES, max_frames_per_game: int = MAX_FRAMES_PER_GAME,
              on_trials: Callable[[list[Trial]], None] | None = None) -> tuple[list[Trial], dict[str, Trial]]:
    """Measures the whole grid, hands it to `on_trials` (to record it), then
    chooses the tiers. The grid is recorded even when no tier can be chosen."""
    check_points(n_points)
    delays, temperatures = tuple(delays), tuple(temperatures)  # iterators are read once
    if not models or not delays or not temperatures:
        raise ValueError("calibrate needs at least one model, delay and temperature")
    tasks = [
        (name, layers, d, t, n_points, seed, max_frames_per_game)
        for (name, layers), d, t in itertools.product(models.items(), delays, temperatures)
    ]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        trials = list(pool.map(_measure_task, tasks))
    if on_trials is not None:
        on_trials(trials)
    return trials, choose_tiers(trials)


def choose_tiers(trials: list[Trial]) -> dict[str, Trial]:
    """The trial for every tier: the closest to each target Elo, and for the
    champion the strongest without knobs. Invalid trials are never chosen."""
    unmodified = [t for t in trials if t.valid and t.reaction_delay == 0 and t.temperature == 0]
    chosen = {}
    for tier, target in TARGET_ELO.items():
        try:
            chosen[tier] = pick(trials, target)
        except ValueError:
            raise ValueError(f"tier {tier}: no valid trial (every combination left rallies undecided)") from None
    if not unmodified:
        raise ValueError("tier champion: no valid trial without knobs")
    chosen["champion"] = max(unmodified, key=lambda t: t.elo)
    return chosen


def deploy_tiers(chosen: dict[str, Trial], sources: dict[str, str], onnx_files: dict[str, Path],
                 web_dir: Path) -> None:
    """Replaces the web app's model set with the chosen tiers, all or nothing.
    Refuses before touching anything if a tier's verification is invalid; every
    tier is converted and checked in a staging folder before an old file moves,
    and a failed move puts the old set back (_swap_in)."""
    invalid = [tier for tier, t in chosen.items() if not (t.valid and math.isfinite(t.elo))]
    if invalid:
        raise ValueError(f"not deploying: invalid verification for {', '.join(invalid)}")
    web_dir.parent.mkdir(parents=True, exist_ok=True)
    # Next to web_dir, so the files are moved within one file system.
    with tempfile.TemporaryDirectory(dir=web_dir.parent, prefix=f".{web_dir.name}-staging-") as tmp:
        staging = Path(tmp)
        for tier, t in chosen.items():
            model_id, display = TIER_WEB[tier]
            # The temperature grid is for Q-values: calibration handles DQN models only
            # until it gets per-algorithm grids (docs/ppo-integration-plan.md 4); main() refuses PPO runs.
            deploy_to_web(onnx_files[t.model], model_id, display, tier, t.elo, sources[t.model], staging,
                          t.temperature, t.reaction_delay, algo="dqn")
        # The tier set replaces whatever the web app listed before.
        _swap_in(staging, web_dir)


def _swap_in(staging: Path, web_dir: Path) -> None:
    """Moves the old set (*.bin, manifest.json) to a backup folder, then the new
    set in. If a move fails (on Windows, e.g. a file another process holds open)
    the new files are taken out and the old set is moved back; if that fails
    too, the error names the backup folder to restore by hand."""
    web_dir.mkdir(exist_ok=True)
    old = [f for f in [*web_dir.glob("*.bin"), web_dir / "manifest.json"] if f.exists()]
    backup = Path(tempfile.mkdtemp(dir=web_dir.parent, prefix=f".{web_dir.name}-backup-"))
    moved_old, moved_new = [], []
    try:
        for f in old:
            os.replace(f, backup / f.name)
            moved_old.append(f.name)
        for f in sorted(staging.iterdir()):
            os.replace(f, web_dir / f.name)
            moved_new.append(f.name)
    except OSError as e:
        try:
            for name in moved_new:
                (web_dir / name).unlink()
            for name in moved_old:
                os.replace(backup / name, web_dir / name)
        except OSError as restore_error:
            raise RuntimeError(
                f"replacing the web models in {web_dir} failed ({e}) and so did putting the old set back "
                f"({restore_error}); the old files are in {backup}: move them back into {web_dir} by hand"
            ) from e
        shutil.rmtree(backup, ignore_errors=True)
        raise
    shutil.rmtree(backup, ignore_errors=True)


def log_grid(trials: list[Trial]) -> None:
    """Records every grid trial (per-bot completion counts included) in the active MLflow run."""
    import mlflow

    mlflow.log_dict({"trials": [asdict(t) for t in trials]}, "calibration/trials.json")
    mlflow.log_metrics({"grid/invalid_trials": sum(not t.valid for t in trials),
                        "grid/capped_games": sum(t.capped_games for t in trials)})
    for t in sorted(trials, key=lambda t: (t.model, t.reaction_delay, t.temperature)):
        print(f"{t.model:>8} delay={t.reaction_delay:>2} temp={t.temperature:.2f}  "
              f"weak={t.weak_share:.2f} strong={t.strong_share:.2f} elo={t.elo:6.0f}"
              + ("" if t.valid else f"  INVALID: weak {t.weak_points}/{t.weak_points_requested}, "
                 f"strong {t.strong_points}/{t.strong_points_requested} rallies, {t.retries} retries"))
    print()


def _load_onnx(uri: str):
    import mlflow
    import onnx

    local = Path(mlflow.artifacts.download_artifacts(uri))
    path = local if local.is_file() else next(local.rglob("*.onnx"))
    return path, onnx.load(str(path), load_external_data=True)


def _run_artifact(uri: str) -> str:
    """Artifact path of a runs:/<run_id>/<path> URI ('' for the run itself)."""
    return uri[len("runs:/"):].partition("/")[2].strip("/")


def _version_artifact(client, mv) -> str | None:
    """Which artifact of its run a model version holds: the logged model's name
    (onnx, onnx_t0, onnx_t1, ...) or the artifact path of a plain artifact."""
    # MLflow 3 registers a logged model with source models:/<model id>.
    model_id = getattr(mv, "model_id", None) or (
        mv.source[len("models:/"):] if mv.source.startswith("models:/") else None)
    if model_id:
        logged = client.get_logged_model(model_id)
        return logged.name if logged.source_run_id == mv.run_id else None
    if mv.source.startswith("runs:/"):
        return _run_artifact(mv.source)
    marker = f"/{mv.run_id}/artifacts/"
    return mv.source.split(marker, 1)[1].strip("/") if marker in mv.source else None


def _registry_version(source: ModelSource) -> str:
    """Numeric version of REGISTERED_MODEL to point a tier alias at.

    A models:/ URI uses the version resolve_model_source() settled (an alias or
    stage such as Production is not a version). A runs:/ URI is tied to one
    exported checkpoint, not to its run: a run can hold onnx_t0 and onnx_t1, so
    an existing version is reused only if it holds that same artifact, otherwise
    the artifact is registered and tagged with its source and checkpoint."""
    import mlflow

    from .tracking import REGISTERED_MODEL

    client = mlflow.MlflowClient()
    version = None
    if source.registry_name == REGISTERED_MODEL:
        version = source.registry_version
    elif source.uri.startswith("runs:/"):
        artifact = _run_artifact(source.uri)
        same = [v for v in client.search_model_versions(f"name='{REGISTERED_MODEL}' and run_id='{source.run_id}'")
                if artifact and _version_artifact(client, v) == artifact]
        if same:
            version = str(min(int(v.version) for v in same))
    if version is None:
        version = mlflow.register_model(source.download_uri, REGISTERED_MODEL).version
        if source.uri.startswith("runs:/"):
            # runs:/<id>/onnx_t1 is the export of best_t1.zip (see volley-export's Elo lookup).
            leaf = _run_artifact(source.uri).rsplit("/", 1)[-1]
            checkpoint = "best" + leaf[len("onnx"):] if leaf.startswith("onnx") else leaf
            client.set_model_version_tag(REGISTERED_MODEL, version, "source", source.uri)
            client.set_model_version_tag(REGISTERED_MODEL, version, "checkpoint", checkpoint)
    return str(int(client.get_model_version(REGISTERED_MODEL, version).version))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Calibrate difficulty tiers with reaction delay and temperature")
    parser.add_argument("--model", action="append", required=True,
                        help="name=uri of an ONNX model, e.g. stage2=models:/volley-agent/3 (repeatable)")
    parser.add_argument("--points", type=int, default=300, help="rallies per bot for each combination")
    parser.add_argument("--workers", type=int)
    parser.add_argument("--deploy", action="store_true", help="publish the 4 tiers to the web app")
    parser.add_argument("--web-dir", type=Path, default=WEB_MODELS_DIR)
    args = parser.parse_args(argv)
    if args.points <= 0:
        parser.error("--points must be positive")

    import mlflow

    from .tracking import REGISTERED_MODEL, setup_mlflow

    setup_mlflow()
    sources = dict(m.split("=", 1) for m in args.model)
    resolved, onnx_files, models = {}, {}, {}
    for name, uri in sources.items():
        # The temperature grid is for DQN Q-values; PPO calibration is not implemented
        # yet (docs/ppo-integration-plan.md 4). A run tagged ppo disagrees with "dqn".
        try:
            resolved[name] = resolve_model_source(uri, "dqn")
        except ValueError as e:
            parser.error(f"--model {name}: {e}")
        onnx_files[name], model = _load_onnx(resolved[name].download_uri)
        models[name] = onnx_to_mlp(model)

    with mlflow.start_run(run_name="calibration"):
        mlflow.log_params({"points": args.points, **{f"model.{k}": v for k, v in sources.items()},
                           **{f"target.{k}": v for k, v in TARGET_ELO.items()}})
        trials, chosen = calibrate(models, args.points, workers=args.workers, on_trials=log_grid)
        mlflow.log_dict({k: asdict(v) for k, v in chosen.items()}, "calibration/chosen.json")
        for tier, t in chosen.items():
            # The grid picks the setting; the shown Elo comes from a larger re-measurement.
            # A copy, so two tiers that picked the same trial keep their own results.
            chosen[tier] = t = replace(t)
            grid_elo = t.elo
            v = verify_elo(models[t.model], t.reaction_delay, t.temperature, args.points, workers=args.workers)
            t.elo, t.valid, t.retries, t.capped_games = v.elo, v.valid, v.retries, v.capped_games
            t.weak_points, t.weak_points_requested = v.weak_points, v.weak_points_requested
            t.strong_points, t.strong_points_requested = v.strong_points, v.strong_points_requested
            target = TARGET_ELO.get(tier, math.nan)
            print(f"{tier:>8}: {t.model} delay={t.reaction_delay} temp={t.temperature} "
                  f"elo={t.elo:.0f} (grid {grid_elo:.0f}, target {target:.0f})"
                  + ("" if v.valid else f"  INVALID: weak {v.weak_points}/{v.weak_points_requested}, "
                     f"strong {v.strong_points}/{v.strong_points_requested} rallies, "
                     f"{v.capped_games} capped games, {v.retries} retries"))
            metrics = {f"{tier}/grid_elo": grid_elo, f"{tier}/reaction_delay": t.reaction_delay,
                       f"{tier}/temperature": t.temperature, f"{tier}/valid": float(v.valid),
                       f"{tier}/retries": v.retries, f"{tier}/capped_games": v.capped_games,
                       f"{tier}/bot_weak/points": v.weak_points,
                       f"{tier}/bot_weak/points_requested": v.weak_points_requested,
                       f"{tier}/bot_strong/points": v.strong_points,
                       f"{tier}/bot_strong/points_requested": v.strong_points_requested}
            if v.valid:
                metrics[f"{tier}/elo"] = v.elo
            mlflow.log_metrics(metrics)
        mlflow.log_dict({k: asdict(v) for k, v in chosen.items()}, "calibration/chosen_verified.json")

        if not args.deploy:
            return
        # Every version an alias will point to is settled and checked before a web file changes.
        versions = {}
        for t in chosen.values():
            if t.model not in versions:
                versions[t.model] = _registry_version(resolved[t.model])
        deploy_tiers(chosen, sources, onnx_files, args.web_dir)
        client = mlflow.MlflowClient()
        for tier, t in chosen.items():
            source, version = sources[t.model], versions[t.model]
            client.set_registered_model_alias(REGISTERED_MODEL, tier, version)
            client.set_model_version_tag(REGISTERED_MODEL, version, f"knobs.{tier}", json.dumps(
                {"reaction_delay": t.reaction_delay, "temperature": t.temperature, "elo": round(t.elo)}))
            print(f"deployed {tier}: {TIER_WEB[tier][1]} <- {source} (v{version})")


if __name__ == "__main__":
    main()
