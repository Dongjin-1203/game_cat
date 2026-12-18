"""Difficulty calibration (docs/design.md 4-2).

The web app weakens a trained model with two knobs instead of retraining:
- reaction delay: decide from the observation `reaction_delay` frames ago
- temperature: sample the action from softmax(scores / temperature) instead of argmax

The scores are Q-values for DQN and logits for PPO, so each algorithm has its
own temperature grid (TEMPERATURES_BY_ALGO) and its own knob-free temperature
(the base): 0 for DQN; for PPO either 0 (argmax) or 1 (its trained
distribution), not decided yet (docs/ppo-integration-plan.md 7, #1). A grid
can hold DQN and PPO models together; the tiers are chosen once per PPO base.

This module replays the browser's ModelAgentController frame by frame
(apps/web/src/game/controllers.ts), measures every (model, delay, temperature)
combination against the rule-bot anchors, and picks the combination whose Elo
is closest to each tier's target. The strongest model with no knobs is the
champion tier.

Two deterministic players can rally forever. A game stopped by
MAX_FRAMES_PER_GAME leaves its unfinished rally out and play goes on with the
next game, up to MAX_CAPPED_SHARE of the requested rallies; one capped game
more makes the measurement incomplete. It is then measured again with a
shifted seed, at most MAX_EVAL_RETRIES times; a measurement still incomplete
after that is invalid. (The deployed champion loops against the strong bot in
about 1 of 16 verification tasks: left out, those rallies are ~0.1% of 4,800.)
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
from .export import (
    WEB_MODELS_DIR,
    ChampionGuardError,
    ChampionPermit,
    ModelSource,
    champion_guard,
    deploy_to_web,
    layers_sha256,
    mlp_forward,
    onnx_to_mlp,
    read_champion,
    resolve_model_source,
    web_file,
)
from .policies import choose_action, temperature_label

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
# Q-values are in points (median top-2 gap 0.01), PPO logits are not (1.24):
# the same T means very different randomness (docs/ppo-integration-plan.md 4).
TEMPERATURES_BY_ALGO = {
    "dqn": (0.0, 0.05, 0.1, 0.2, 0.3),
    "ppo": (0.0, 1.0, 1.5, 2.0, 3.0, 5.0),
}
TEMPERATURES = TEMPERATURES_BY_ALGO["dqn"]
# The temperature at which a model plays as trained, with no randomness knob.
# PPO's is undecided (argmax 0 or the trained distribution 1): calibration
# chooses the tiers under each base it is given (PPO_BASES by default).
PPO_BASES = (0.0, 1.0)
DQN_BASE = {"dqn": 0.0}
# A combination this close to the target is good enough; among those prefer
# the temperature nearest the base (the least extra randomness), then the
# smallest delay (design 4-2: delay looks more natural than noise).
TOLERANCE = 40.0
MAX_FRAMES_PER_GAME = 60 * 60 * 10
# Share of the requested rallies that may be left out because their game hit
# MAX_FRAMES_PER_GAME (same 5% as the champion match, docs/ppo-integration-plan.md 5-1).
MAX_CAPPED_SHARE = 0.05
# Champion replacement (docs/design.md 4-2): a higher verified Elo than the current
# champion AND at least this share of CHAMPION_GAMES won against it (volley-match).
CHAMPION_GAMES = 400
CHAMPION_WIN_RATE = 0.55


def capped_allowance(n_units: int, share: float = MAX_CAPPED_SHARE) -> int:
    """How many capped games a measurement of `n_units` rallies (or games) tolerates."""
    return int(n_units * share)


def base_for(bases: dict[str, float], algo: str) -> float:
    if algo not in bases:
        raise ValueError(f"no base temperature for {algo}: pass one (PPO: 0 = argmax, 1 = trained distribution)")
    return bases[algo]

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
                seed: int, max_frames_per_game: int = MAX_FRAMES_PER_GAME, max_capped_games: int = 0) -> MatchResult:
    """Plays `n_points` rallies against a rule bot, alternating sides every game.

    A game that reaches `max_frames_per_game` is capped: its unfinished rally is
    left out and the next game starts, while at most `max_capped_games` games
    were capped. One more ends the call at once, with the rallies decided so far
    (not `complete`); with the default 0 that is the first capped game. Every
    other game is played to its end and decides at least one rally, so the call
    always returns; a total frame budget guards that too."""
    name = "bot-weak" if level == BOT_WEAK else "bot-strong"
    rng = np.random.default_rng(seed)
    won = lost = capped = 0
    game = 0
    frames_left = max(1, n_points + max_capped_games + 1) * max_frames_per_game
    while won + lost < n_points:
        side = game % 2
        agent = WebAgent(layers, temperature, reaction_delay, rng)
        s = init(seed * 1000 + game)
        for _ in range(max_frames_per_game):
            if is_terminal(s) or won + lost >= n_points:
                break
            if frames_left <= 0:
                return MatchResult(name, won, lost, n_points, capped + 1, max_capped_games)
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
        if not is_terminal(s) and won + lost < n_points:  # the game hit the frame cap
            capped += 1
            if capped > max_capped_games:
                return MatchResult(name, won, lost, n_points, capped, max_capped_games)
        game += 1
    return MatchResult(name, won, lost, n_points, capped, max_capped_games)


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
    algo: str = "dqn"  # what the scores are, so which base temperature applies
    # Rallies left out of the last attempt because their game hit the frame cap.
    excluded_rallies: int = 0


def measure(model: str, layers: Layers, reaction_delay: int, temperature: float, n_points: int,
            seed: int, max_frames_per_game: int = MAX_FRAMES_PER_GAME, algo: str = "dqn") -> Trial:
    # The same seed for every combination (common random numbers) makes their
    # differences less noisy than their absolute values.
    check_points(n_points)
    allowed = capped_allowance(n_points)
    capped = 0
    for attempt in range(MAX_EVAL_RETRIES + 1):
        s = seed + attempt * RETRY_SEED_STEP
        weak = play_vs_bot(layers, temperature, reaction_delay, BOT_WEAK, n_points, s, max_frames_per_game, allowed)
        strong = play_vs_bot(layers, temperature, reaction_delay, BOT_STRONG, n_points, s + 1,
                             max_frames_per_game, allowed)
        capped += weak.capped_games + strong.capped_games
        valid = weak.complete and strong.complete
        if valid:
            break
    return Trial(model, reaction_delay, temperature, weak.share, strong.share,
                 elo_from_results([weak, strong]) if valid else math.nan, valid, attempt, capped,
                 weak.points, weak.points_requested, strong.points, strong.points_requested, algo,
                 weak.capped_games + strong.capped_games if valid else 0)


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
    # Rallies left out of the valid attempt because their game hit the frame cap
    # (at most MAX_CAPPED_SHARE per task).
    excluded_rallies: int = 0


def verify_elo(layers: Layers, reaction_delay: int, temperature: float, n_points: int,
               seeds=VERIFY_SEEDS, workers: int | None = None,
               max_frames_per_game: int = MAX_FRAMES_PER_GAME) -> Verification:
    """Re-measures one setting over many seeds (games within a seed are
    correlated, so one 300-point sample can be off by ~50 Elo near steep knobs).
    A task may leave out up to MAX_CAPPED_SHARE of its rallies whose game hit
    the frame cap (a deterministic loop); more makes the attempt invalid, and
    the setting is invalid if every attempt is.
    `seeds` is read once (an iterator would be empty on the second bot or attempt)
    and must not be empty; the Elo needs every task of both bots complete."""
    check_points(n_points)
    seeds = tuple(seeds)
    if not seeds:
        raise ValueError("verify_elo needs at least one seed")
    allowed = capped_allowance(n_points)
    capped = 0
    for attempt in range(MAX_EVAL_RETRIES + 1):
        shift = attempt * RETRY_SEED_STEP
        tasks = [(layers, temperature, reaction_delay, level, n_points, seed + shift + level, max_frames_per_game,
                  allowed)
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
                                      requested, sum(r.capped_games for r in rs), allowed * len(rs)))
        # Both bots must have played every seed to the end: a missing bot never enters the Elo.
        valid = (len(results) == 2 * len(seeds) and all(r.complete for r in results)
                 and all(m.complete and m.points_requested == n_points * len(seeds) for m in pooled))
        if valid:
            break
    excluded = sum(r.capped_games for r in results) if valid else 0
    return Verification(elo_from_results(pooled) if valid else math.nan, valid, attempt, capped, *counts, excluded)


def pick(trials: list[Trial], target: float, tolerance: float = TOLERANCE,
         bases: dict[str, float] = DQN_BASE) -> Trial:
    """Only valid trials compete; raises ValueError if there is none. Within
    `tolerance` of the target the least extra randomness wins: the temperature
    nearest the trial's base (bases[algo]), then the shortest delay."""
    valid = [t for t in trials if t.valid]
    if not valid:
        raise ValueError("no valid trial to pick from")
    close = [t for t in valid if abs(t.elo - target) <= tolerance]
    if close:
        return min(close, key=lambda t: (abs(t.temperature - base_for(bases, t.algo)), t.reaction_delay,
                                         abs(t.elo - target)))
    return min(valid, key=lambda t: abs(t.elo - target))


def measure_grid(models: dict[str, Layers], n_points: int, seed: int = 2024, workers: int | None = None,
                 delays=DELAYS, temperatures=None, max_frames_per_game: int = MAX_FRAMES_PER_GAME,
                 algos: dict[str, str] | None = None) -> list[Trial]:
    """Measures every (model, delay, temperature). A model's temperatures are
    `temperatures` if given, else its algorithm's grid (TEMPERATURES_BY_ALGO);
    `algos` maps a model name to dqn or ppo (default dqn)."""
    check_points(n_points)
    algos = dict(algos or {})
    delays = tuple(delays)  # iterators are read once
    temperatures = None if temperatures is None else tuple(temperatures)
    if not models or not delays or temperatures == ():
        raise ValueError("calibrate needs at least one model, delay and temperature")
    tasks = []
    for name, layers in models.items():
        algo = algos.get(name, "dqn")
        grid = temperatures if temperatures is not None else TEMPERATURES_BY_ALGO[algo]
        tasks += [(name, layers, d, t, n_points, seed, max_frames_per_game, algo)
                  for d, t in itertools.product(delays, grid)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_measure_task, tasks))


def calibrate(models: dict[str, Layers], n_points: int, seed: int = 2024, workers: int | None = None,
              delays=DELAYS, temperatures=None, max_frames_per_game: int = MAX_FRAMES_PER_GAME,
              on_trials: Callable[[list[Trial]], None] | None = None, algos: dict[str, str] | None = None,
              bases: dict[str, float] = DQN_BASE) -> tuple[list[Trial], dict[str, Trial]]:
    """Measures the whole grid, hands it to `on_trials` (to record it), then
    chooses the tiers under `bases`. The grid is recorded even when no tier can be chosen."""
    trials = measure_grid(models, n_points, seed, workers, delays, temperatures, max_frames_per_game, algos)
    if on_trials is not None:
        on_trials(trials)
    return trials, choose_tiers(trials, bases)


def choose_tiers(trials: list[Trial], bases: dict[str, float] = DQN_BASE) -> dict[str, Trial]:
    """The trial for every tier: the closest to each target Elo, and for the
    champion the strongest without knobs (no delay, its algorithm's base
    temperature). Invalid trials are never chosen."""
    unmodified = [t for t in trials
                  if t.valid and t.reaction_delay == 0 and t.temperature == base_for(bases, t.algo)]
    chosen = {}
    for tier, target in TARGET_ELO.items():
        try:
            chosen[tier] = pick(trials, target, bases=bases)
        except ValueError as e:
            if "base temperature" in str(e):
                raise
            raise ValueError(f"tier {tier}: no valid trial (every combination left rallies undecided)") from None
    if not unmodified:
        raise ValueError("tier champion: no valid trial without knobs")
    chosen["champion"] = max(unmodified, key=lambda t: t.elo)
    return chosen


def check_valid(chosen: dict[str, Trial]) -> None:
    """Every tier to publish needs a valid verification with a finite Elo."""
    invalid = [tier for tier, t in chosen.items() if not (t.valid and math.isfinite(t.elo))]
    if invalid:
        raise ValueError(f"not deploying: invalid verification for {', '.join(invalid)}")


def deploy_tiers(chosen: dict[str, Trial], sources: dict[str, str], onnx_files: dict[str, Path],
                 web_dir: Path, *, champion_permit: ChampionPermit) -> None:
    """Replaces the web app's model set with the chosen tiers, all or nothing.
    `champion_permit` (export.champion_guard() on `web_dir`) covers the champion
    either way: a champion tier in `chosen` replaces the permitted incumbent (or
    is the first one); without one the current champion (its file and manifest
    entry) is carried over unchanged, and the permit must name it.
    Refuses before touching anything if a tier's verification is invalid; every
    tier is converted and checked in a staging folder before an old file moves,
    the guard is passed again just before, and a failed move puts the old set
    back (_swap_in)."""
    check_valid(chosen)
    if champion_permit.web_dir.resolve() != web_dir.resolve():
        raise ChampionGuardError(f"the champion permit is for {champion_permit.web_dir}, not {web_dir}")
    kept = None
    if "champion" not in chosen:
        if champion_permit.first:
            raise ChampionGuardError("a first champion permit, but no champion tier to deploy")
        kept = read_champion(web_dir)  # the guard below checks it is the permitted one
    champion_guard(web_dir, first=champion_permit.first, incumbent_sha256=champion_permit.incumbent_sha256)
    web_dir.parent.mkdir(parents=True, exist_ok=True)
    # Next to web_dir, so the files are moved within one file system.
    with tempfile.TemporaryDirectory(dir=web_dir.parent, prefix=f".{web_dir.name}-staging-") as tmp:
        staging = Path(tmp)
        for tier, t in chosen.items():
            model_id, display = TIER_WEB[tier]
            deploy_to_web(onnx_files[t.model], model_id, display, tier, t.elo, sources[t.model], staging,
                          t.temperature, t.reaction_delay, algo=t.algo,
                          champion_permit=champion_permit if tier == "champion" else None)
        if kept is not None:
            _, kept_entry = kept
            kept_file = web_file(kept_entry, web_dir)
            if (staging / kept_file.name).exists():
                raise ChampionGuardError(f"the kept champion's file {kept_file.name} clashes with a new tier")
            shutil.copy2(kept_file, staging / kept_file.name)
            manifest_path = staging / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["models"].append(kept_entry)
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            if layers_sha256(read_champion(staging)[0]) != champion_permit.incumbent_sha256:
                raise ChampionGuardError("the champion carried over is not the permitted one")
        # Checked again right before the swap: the web folder may have changed meanwhile.
        champion_guard(web_dir, first=champion_permit.first, incumbent_sha256=champion_permit.incumbent_sha256)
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
        print(f"{t.model:>8} {t.algo} delay={t.reaction_delay:>2} temp={t.temperature:.2f}  "
              f"weak={t.weak_share:.2f} strong={t.strong_share:.2f} elo={t.elo:6.0f}"
              + ("" if t.valid else f"  INVALID: weak {t.weak_points}/{t.weak_points_requested}, "
                 f"strong {t.strong_points}/{t.strong_points_requested} rallies, {t.retries} retries")
              + (f"  ({t.excluded_rallies} looping rallies left out)" if t.excluded_rallies else ""))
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


def parse_named(items: list[str] | None, what: str) -> dict[str, str]:
    """NAME=VALUE pairs of a repeatable option; a name may appear once."""
    out: dict[str, str] = {}
    for item in items or ():
        name, sep, value = item.partition("=")
        if not sep or not name or not value:
            raise ValueError(f"{what} expects NAME=VALUE, got {item!r}")
        if name in out:
            raise ValueError(f"{what}: {name} given twice")
        out[name] = value
    return out


def base_sets(algos: dict[str, str], ppo_bases) -> list[tuple[str, dict[str, float]]]:
    """(label, bases) to choose the tiers under. DQN alone has one base and no
    label (the artifact names stay calibration/chosen.json ...). With PPO there
    is one set per PPO base, labelled base_t0 / base_t1 when there are several."""
    if "ppo" not in algos.values():
        return [("", dict(DQN_BASE))]
    ppo_bases = tuple(dict.fromkeys(ppo_bases))
    if not ppo_bases:
        raise ValueError("no PPO base temperature")
    many = len(ppo_bases) > 1
    return [(f"base_t{temperature_label(b)}" if many else "", {**DQN_BASE, "ppo": b}) for b in ppo_bases]


def check_champion_match(run_id: str, candidate: Trial, candidate_layers: Layers, incumbent_layers: Layers,
                         incumbent_entry: dict) -> dict:
    """The volley-match record (MLflow run `run_id`) that allows `candidate` to
    replace the current champion: played by this very model (weights) at the
    candidate's temperature and delay, against the current champion's weights
    and knobs, over CHAMPION_GAMES games, valid, and won at CHAMPION_WIN_RATE.
    Raises ValueError otherwise."""
    import mlflow

    run = mlflow.get_run(run_id)
    p = run.data.params
    checks = [
        (p.get("challenger_sha256") == layers_sha256(candidate_layers), "was not played by the champion candidate"),
        (p.get("champion_sha256") == layers_sha256(incumbent_layers), "was not played against the current champion"),
        (p.get("champion_temperature") is not None
         and float(p["champion_temperature"]) == float(incumbent_entry["temperature"])
         and int(p.get("champion_reaction_delay", -1)) == int(incumbent_entry["reactionDelay"]),
         "used other knobs for the current champion"),
        (int(p.get("challenger_reaction_delay", -1)) == candidate.reaction_delay,
         "used another reaction delay for the candidate"),
    ]
    for ok, problem in checks:
        if not ok:
            raise ValueError(f"champion match {run_id} {problem}")
    results = json.loads(mlflow.artifacts.load_text(f"runs:/{run_id}/match/results.json"))["results"]
    rows = [r for r in results if float(r["temperature"]) == candidate.temperature]
    if not rows:
        raise ValueError(f"champion match {run_id} has no match at temperature {candidate.temperature:g}")
    r = rows[0]
    if r["games"] < CHAMPION_GAMES:
        raise ValueError(f"champion match {run_id}: {r['games']} games, {CHAMPION_GAMES} needed")
    if not r["valid"]:
        raise ValueError(f"champion match {run_id} is invalid ({r['capped']} of {r['games']} games capped)")
    if not r["win_rate"] >= CHAMPION_WIN_RATE:
        raise ValueError(f"champion match {run_id}: win rate {r['win_rate']:.3f} < {CHAMPION_WIN_RATE}")
    return r


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Calibrate difficulty tiers with reaction delay and temperature")
    parser.add_argument("--model", action="append", required=True,
                        help="name=uri of an ONNX model, e.g. stage2=models:/volley-agent/3 (repeatable)")
    parser.add_argument("--model-algo", action="append", metavar="NAME=ALGO",
                        help="dqn or ppo for a model whose run has no algo tag (must agree with the tag if both)")
    parser.add_argument("--ppo-base", type=float, action="append", choices=PPO_BASES,
                        help="knob-free temperature of PPO models: 0 (argmax) or 1 (trained distribution). "
                        "Repeatable; default both, each with its own tiers. --deploy needs exactly one")
    parser.add_argument("--points", type=int, default=300, help="rallies per bot for each combination")
    parser.add_argument("--workers", type=int)
    parser.add_argument("--deploy", action="store_true", help="publish the 4 tiers to the web app")
    parser.add_argument("--web-dir", type=Path, default=WEB_MODELS_DIR)
    parser.add_argument("--champion-match", metavar="RUN_ID",
                        help="MLflow run of a volley-match the champion candidate won against the current "
                        "champion. Without it --deploy keeps the current champion")
    parser.add_argument("--first-champion", action="store_true",
                        help="with --deploy: the web app has no champion and this deploy writes the first one")
    parser.add_argument("--experiment", help="MLflow experiment of the calibration run (default: volley-dqn)")
    args = parser.parse_args(argv)
    if args.points <= 0:
        parser.error("--points must be positive")
    if (args.champion_match or args.first_champion) and not args.deploy:
        parser.error("--champion-match and --first-champion go with --deploy")
    if args.champion_match and args.first_champion:
        parser.error("--champion-match replaces a champion, --first-champion writes one where there is none")
    if args.deploy:
        # Fail-closed and before hours of measuring: the same checks run again before writing.
        try:
            first_check = read_champion(args.web_dir)
        except ChampionGuardError as e:
            parser.error(str(e))
        if first_check is None and not args.first_champion:
            parser.error(f"{args.web_dir} has no champion: a first deploy needs --first-champion")
        if first_check is not None and args.first_champion:
            parser.error(f"--first-champion: {args.web_dir} already has a champion")
    try:
        sources = parse_named(args.model, "--model")
        algo_args = parse_named(args.model_algo, "--model-algo")
    except ValueError as e:
        parser.error(str(e))
    unknown = sorted(set(algo_args) - set(sources))
    if unknown:
        parser.error(f"--model-algo names no --model: {', '.join(unknown)}")

    import mlflow

    from .tracking import EXPERIMENT, REGISTERED_MODEL, setup_mlflow

    setup_mlflow(args.experiment or EXPERIMENT)
    resolved, onnx_files, models = {}, {}, {}
    for name, uri in sources.items():
        # The run's algo tag decides the grid and the base; --model-algo must agree with it.
        try:
            resolved[name] = resolve_model_source(uri, algo_args.get(name))
        except ValueError as e:
            parser.error(f"--model {name}: {e}")
    algos = {name: r.algo for name, r in resolved.items()}
    sets = base_sets(algos, args.ppo_base or PPO_BASES)
    if args.deploy and len(sets) != 1:
        parser.error("--deploy with a PPO model needs exactly one --ppo-base (0 or 1): the web app plays one")
    for name in sources:
        onnx_files[name], model = _load_onnx(resolved[name].download_uri)
        models[name] = onnx_to_mlp(model)

    with mlflow.start_run(run_name="calibration"):
        mlflow.log_params({"points": args.points, **{f"model.{k}": v for k, v in sources.items()},
                           **{f"algo.{k}": v for k, v in algos.items()},
                           **{f"target.{k}": v for k, v in TARGET_ELO.items()},
                           "ppo_bases": ",".join(f"{b['ppo']:g}" for _, b in sets if "ppo" in b) or "none"})
        trials = measure_grid(models, args.points, workers=args.workers, algos=algos)
        log_grid(trials)
        verified: dict[tuple[str, int, float], Verification] = {}  # one re-measurement per setting
        results: dict[str, dict[str, Trial]] = {}
        for label, bases in sets:
            prefix = f"{label}/" if label else ""
            try:
                chosen = choose_tiers(trials, bases)
            except ValueError as e:
                if len(sets) == 1:
                    raise
                print(f"{label}: {e}")
                mlflow.set_tag(f"{label}.error", str(e)[:250])
                continue
            mlflow.log_dict({k: asdict(v) for k, v in chosen.items()}, f"calibration/{prefix}chosen.json")
            if label:
                print(f"--- {label}: PPO base temperature {bases['ppo']:g} ---")
            for tier, t in chosen.items():
                # The grid picks the setting; the shown Elo comes from a larger re-measurement.
                # A copy, so two tiers that picked the same trial keep their own results.
                chosen[tier] = t = replace(t)
                grid_elo = t.elo
                key = (t.model, t.reaction_delay, t.temperature)
                if key not in verified:
                    verified[key] = verify_elo(models[t.model], t.reaction_delay, t.temperature, args.points,
                                               workers=args.workers)
                v = verified[key]
                t.elo, t.valid, t.retries, t.capped_games = v.elo, v.valid, v.retries, v.capped_games
                t.weak_points, t.weak_points_requested = v.weak_points, v.weak_points_requested
                t.strong_points, t.strong_points_requested = v.strong_points, v.strong_points_requested
                t.excluded_rallies = v.excluded_rallies
                target = TARGET_ELO.get(tier, math.nan)
                print(f"{tier:>8}: {t.model} ({t.algo}) delay={t.reaction_delay} temp={t.temperature} "
                      f"elo={t.elo:.0f} (grid {grid_elo:.0f}, target {target:.0f})"
                      + (f", {v.excluded_rallies} looping rallies left out" if v.excluded_rallies else "")
                      + ("" if v.valid else f"  INVALID: weak {v.weak_points}/{v.weak_points_requested}, "
                         f"strong {v.strong_points}/{v.strong_points_requested} rallies, "
                         f"{v.capped_games} capped games, {v.retries} retries"))
                metrics = {f"{tier}/grid_elo": grid_elo, f"{tier}/reaction_delay": t.reaction_delay,
                           f"{tier}/temperature": t.temperature, f"{tier}/valid": float(v.valid),
                           f"{tier}/retries": v.retries, f"{tier}/capped_games": v.capped_games,
                           f"{tier}/excluded_rallies": v.excluded_rallies,
                           f"{tier}/bot_weak/points": v.weak_points,
                           f"{tier}/bot_weak/points_requested": v.weak_points_requested,
                           f"{tier}/bot_strong/points": v.strong_points,
                           f"{tier}/bot_strong/points_requested": v.strong_points_requested}
                if v.valid:
                    metrics[f"{tier}/elo"] = v.elo
                mlflow.log_metrics({prefix + k: val for k, val in metrics.items()})
            mlflow.log_dict({k: asdict(v) for k, v in chosen.items()}, f"calibration/{prefix}chosen_verified.json")
            results[label] = chosen
        if not results:
            raise SystemExit("no PPO base gave a full set of tiers")

        if not args.deploy:
            return
        (chosen,) = results.values()
        chosen = dict(chosen)
        # The champion is replaced only with a higher verified Elo AND a won champion match
        # (docs/design.md 4-2); otherwise the current one stays, file, entry and alias.
        # Fail-closed (export.read_champion): a champion that cannot be read stops here.
        incumbent = read_champion(args.web_dir)
        if incumbent is None:
            if args.champion_match:
                raise ChampionGuardError("--champion-match given but the web app has no current champion")
            if not args.first_champion:
                raise ChampionGuardError("the web app has no champion: a first deploy needs --first-champion")
            permit = champion_guard(args.web_dir, first=True)
        elif args.first_champion:
            raise ChampionGuardError("--first-champion: the web app already has a champion")
        elif not args.champion_match:
            print("keeping the current champion: no --champion-match (docs/design.md 4-2)")
            del chosen["champion"]
            permit = champion_guard(args.web_dir, incumbent_sha256=layers_sha256(incumbent[0]))
        else:
            candidate = chosen["champion"]
            check_valid({"champion": candidate})
            inc_layers, inc_entry = incumbent
            inc = verify_elo(inc_layers, int(inc_entry["reactionDelay"]), float(inc_entry["temperature"]),
                             args.points, workers=args.workers)
            if not inc.valid:
                raise ValueError("the current champion's verification is invalid: cannot compare Elo")
            if not candidate.elo > inc.elo:
                raise ValueError(f"champion candidate Elo {candidate.elo:.0f} is not above the current "
                                 f"champion's {inc.elo:.0f}")
            r = check_champion_match(args.champion_match, candidate, models[candidate.model], inc_layers, inc_entry)
            permit = champion_guard(args.web_dir, incumbent_sha256=layers_sha256(inc_layers))
            print(f"champion replaced: Elo {candidate.elo:.0f} > {inc.elo:.0f}, match {r['wins']}-{r['losses']} "
                  f"({r['win_rate']:.3f})")
        # Nothing is registered for a tier that cannot be published.
        check_valid(chosen)
        # Every version an alias will point to is settled and checked before a web file changes.
        versions = {}
        for t in chosen.values():
            if t.model not in versions:
                versions[t.model] = _registry_version(resolved[t.model])
        # Printed before anything changes, so a partly applied alias update can be finished by hand.
        for tier, t in chosen.items():
            print(f"plan {tier}: {REGISTERED_MODEL} v{versions[t.model]} ({sources[t.model]}, {t.algo}, "
                  f"delay {t.reaction_delay}, temperature {t.temperature:g}, elo {t.elo:.0f})")
        deploy_tiers(chosen, sources, onnx_files, args.web_dir, champion_permit=permit)
        client = mlflow.MlflowClient()
        for tier, t in chosen.items():
            source, version = sources[t.model], versions[t.model]
            client.set_registered_model_alias(REGISTERED_MODEL, tier, version)
            client.set_model_version_tag(REGISTERED_MODEL, version, f"knobs.{tier}", json.dumps(
                {"algo": t.algo, "reaction_delay": t.reaction_delay, "temperature": t.temperature,
                 "elo": round(t.elo)}))
            print(f"deployed {tier}: {TIER_WEB[tier][1]} <- {source} (v{version})")


if __name__ == "__main__":
    main()
