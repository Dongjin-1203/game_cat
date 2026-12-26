"""Train a Volley Cat agent and track everything in MLflow.

The learner is Double DQN (--algo dqn, the only choice). Everything after
training (callback, evaluation, snapshots, export) only sees
policies.score_net(model).

Stage 1 (vs rule bots):
    uv run volley-train --opponent weak --steps 400000
    uv run volley-train --opponent mix --steps 1000000 --init-from runs:/<id>/sb3/best.zip
Stage 2 (opponent pool: rule bots + frozen past versions of itself):
    uv run volley-train --opponent pool --steps 2000000 --init-from runs:/<id>/sb3/best.zip
With play data (issue #47): --rallies <file> first fills the replay buffer with
the rallies of a rally copy file (rallies.py). That file is the only play data
training reads: it comes from the anonymous copy `training_rallies`, never from
the original replays. The copy has no score, so such a run is score-blind: the
env's two score inputs are 0 too and the first layer's weights for them start
at 0 and stay 0 (rallies.blind_score_inputs).
    uv run volley-rallies export --database-url URL --out rallies.jsonl
    uv run volley-train --opponent mix --steps 400000 --rallies rallies.jsonl

Each run logs params, training curves, periodic evaluation against the rule-bot
anchors (point share, per-point Elo), the best SB3 checkpoint and its ONNX export.
Every evaluation measures each of --eval-temperatures (0 = argmax) and each of
--select-temperatures keeps its own best checkpoint: with one (the default) it
is sb3/best.zip and onnx; with several they are sb3/best_t<T>.zip and onnx_t<T>.
The model at the end of training is kept too, as sb3/last.zip and onnx_last,
so runs can be compared at the same step budget, not only at their best
evaluation. With --register the best ONNX model becomes a new version of the
registered model "volley-agent" in the MLflow Model Registry (one select
temperature only).

In the opponent pool (--opponent pool) frozen snapshots act at
--snapshot-temperature (default 0 = argmax).
A run whose evaluations were all invalid (rallies that never end, see
evaluate.py) has no best checkpoint: it logs sb3/last.zip and the tag best=none,
and exports and registers nothing.
"""

from __future__ import annotations

import argparse
import copy
import json
import tempfile
import time
import zipfile
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.monitor import Monitor
from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv, VecEnv

from .dqn import DoubleDQN
from .env import FRAME_SKIP, VolleyEnv
from .evaluate import evaluate_policy
from .opponents import OpponentPool, make_bots
from .policies import ALGOS, check_relu, check_temperature, load_model, make_policy, score_net, temperature_label
from .rallies import Transitions, blind_score_inputs, load_rallies, prefill, transitions
from .tracking import (
    REGISTERED_MODEL,
    STANDARD_TAGS,
    experiment_name,
    prepare_process,
    setup_mlflow,
    start_run,
    without_token,
)

# Logger values copied to MLflow when the learner records them.
TRAIN_LOG_KEYS = (
    "train/loss",
    "train/q_mean",
)


def make_env_fn(opponent: str, max_decisions: int, touch_reward: float, seed: int, score_blind: bool = False):
    def _init():
        if opponent == "pool":
            import torch

            # Snapshots run one tiny forward pass per decision in every env
            # process; torch's default thread pool per process only oversubscribes the CPU.
            torch.set_num_threads(1)
            pool = OpponentPool(make_bots("mix"), seed=seed)
            env = VolleyEnv(
                pool.sample, max_decisions=max_decisions, touch_reward=touch_reward, pool=pool, score_blind=score_blind
            )
        else:
            bots = make_bots(opponent)
            env = VolleyEnv(
                lambda rng: bots[int(rng.integers(len(bots)))],
                max_decisions=max_decisions,
                touch_reward=touch_reward,
                score_blind=score_blind,
            )
        env.reset(seed=seed)
        return Monitor(env)

    return _init


@dataclass
class Best:
    """The best valid evaluation so far for one select temperature."""

    prefix: str  # metric prefix of this temperature's evaluation, e.g. eval or eval_t1
    name: str  # best, or best_t<T>: metric prefix and checkpoint file stem
    elo: float = -float("inf")
    metrics: dict[str, float] = field(default_factory=dict)

    @property
    def file(self) -> str:
        return f"{self.name}.zip"


def eval_prefix(temperature: float, select_temperatures: Sequence[float]) -> str:
    """eval/ for the single select temperature, eval_t<T>/ for every other case."""
    if len(select_temperatures) == 1 and temperature == select_temperatures[0]:
        return "eval"
    return f"eval_t{temperature_label(temperature)}"


class MlflowCallback(BaseCallback):
    """Logs training stats, anneals the touch bonus, evaluates against the rule
    bots, keeps the best checkpoints and feeds the opponent pool.

    Works with any SB3 model that policies.score_net() understands. Each
    evaluation measures every temperature in `eval_temperatures` (same seed).
    Each temperature in `select_temperatures` keeps its own best checkpoint
    (`self.best[T]`): a single one is logged under eval/ and saved as best.zip
    (the DQN layout); with several, each is logged under eval_t<T>/ and saved
    as best_t<T>.zip. Other temperatures are only logged, under eval_t<T>/.
    Only a valid evaluation (every requested rally decided) can replace a
    best checkpoint.

    Sampling evaluations (T > 0) draw from a generator seeded by the evaluation
    seed (policies.make_policy), never from the global numpy / random / torch
    state, so evaluating does not change what the learner samples next.
    """

    def __init__(
        self,
        out_dir: Path,
        total_steps: int,
        touch_reward: float,
        anneal_frac: float,
        eval_freq: int,
        eval_points: int,
        snapshot_freq: int,
        log_freq: int = 10_000,
        eval_temperatures: Sequence[float] = (0.0,),
        select_temperatures: Sequence[float] = (0.0,),
        snapshot_temperature: float = 0.0,
        eval_max_decisions: int = 30000,
    ) -> None:
        super().__init__()
        self.out_dir = out_dir
        self.total_steps = total_steps
        self.touch_reward = touch_reward
        self.anneal_steps = max(1, int(total_steps * anneal_frac))
        self.eval_freq = eval_freq
        self.eval_points = eval_points
        self.snapshot_freq = snapshot_freq
        self.log_freq = log_freq
        self.eval_temperatures = tuple(eval_temperatures)  # read once, even from an iterator
        if len(set(self.eval_temperatures)) != len(self.eval_temperatures):
            raise ValueError("eval_temperatures must be distinct")
        for t in self.eval_temperatures:
            check_temperature(t)
        self.select_temperatures = tuple(select_temperatures)
        if not self.select_temperatures or len(set(self.select_temperatures)) != len(self.select_temperatures):
            raise ValueError("select_temperatures must be distinct and not empty")
        if any(t not in self.eval_temperatures for t in self.select_temperatures):
            raise ValueError("every select temperature must be one of eval_temperatures")
        many = len(self.select_temperatures) > 1
        self.best = {
            t: Best(eval_prefix(t, self.select_temperatures), f"best_t{temperature_label(t)}" if many else "best")
            for t in self.select_temperatures
        }
        self.snapshot_temperature = snapshot_temperature
        self.eval_max_decisions = eval_max_decisions
        self.ep_rewards: deque[float] = deque(maxlen=100)
        self.ep_lengths: deque[int] = deque(maxlen=100)
        self._next_log = log_freq
        self._next_eval = eval_freq
        self._next_snapshot = snapshot_freq
        self._t0 = time.time()

    def _on_training_start(self) -> None:
        # Seed the pool with the starting network so stage 2 has an opponent at once.
        if self.snapshot_freq > 0:
            self._add_snapshot()

    def _on_step(self) -> bool:
        import mlflow

        for info in self.locals["infos"]:
            if "episode" in info:
                self.ep_rewards.append(info["episode"]["r"])
                self.ep_lengths.append(info["episode"]["l"])

        t = self.num_timesteps
        if t >= self._next_log:
            self._next_log += self.log_freq
            bonus = self.touch_reward * max(0.0, 1 - t / self.anneal_steps)
            self.training_env.env_method("set_touch_reward", bonus)
            metrics = {"train/touch_bonus": bonus}
            if hasattr(self.model, "exploration_rate"):  # DQN only
                metrics["train/exploration_rate"] = self.model.exploration_rate
            metrics["time/steps_per_sec"] = t / max(1e-6, time.time() - self._t0)
            if self.ep_rewards:
                metrics["rollout/ep_rew_mean"] = float(np.mean(self.ep_rewards))
                metrics["rollout/ep_len_mean"] = float(np.mean(self.ep_lengths))
            for key in TRAIN_LOG_KEYS:
                if key in self.model.logger.name_to_value:
                    metrics[key] = float(self.model.logger.name_to_value[key])
            mlflow.log_metrics(metrics, step=t)

        if self.snapshot_freq > 0 and t >= self._next_snapshot:
            self._next_snapshot += self.snapshot_freq
            self._add_snapshot()

        if t >= self._next_eval:
            self._next_eval += self.eval_freq
            self._evaluate()
        return True

    def _on_training_end(self) -> None:
        self._evaluate()

    def _add_snapshot(self) -> None:
        # score_net() shares parameters with the learner: freeze a copy.
        frozen = copy.deepcopy(score_net(self.model)).cpu()
        self.training_env.env_method(
            "add_snapshot", frozen, f"self@{self.num_timesteps}", self.snapshot_temperature
        )

    def _evaluate(self) -> None:
        import mlflow

        net = score_net(self.model)
        seed = 10_000 + self.num_timesteps
        metrics: dict[str, float] = {}
        for temperature in self.eval_temperatures:
            prefix = eval_prefix(temperature, self.select_temperatures)
            m = evaluate_policy(
                lambda s, t=temperature: make_policy(net, t, s),
                n_points=self.eval_points,
                seed=seed,
                max_decisions=self.eval_max_decisions,
                prefix=prefix,
            )
            metrics |= m
            print(f"[eval] step={self.num_timesteps} T={temperature:g} {_describe(m, prefix)}", flush=True)
        mlflow.log_metrics(metrics, step=self.num_timesteps)
        for best in self.best.values():
            if not metrics[f"{best.prefix}/valid"]:
                continue
            elo = metrics[f"{best.prefix}/elo"]
            if elo > best.elo:
                best.elo = elo
                head = f"{best.prefix}/"
                best.metrics = {f"{best.name}/{k[len(head):]}": v for k, v in metrics.items() if k.startswith(head)}
                best.metrics[f"{best.name}/step"] = self.num_timesteps
                self.model.save(self.out_dir / best.file)


def _describe(m: dict[str, float], prefix: str) -> str:
    if not m[f"{prefix}/valid"]:
        return (
            f"invalid: weak {m[f'{prefix}/bot_weak/points']:.0f}/{m[f'{prefix}/bot_weak/points_requested']:.0f}, "
            f"strong {m[f'{prefix}/bot_strong/points']:.0f}/{m[f'{prefix}/bot_strong/points_requested']:.0f} "
            f"rallies after {m[f'{prefix}/retries']:.0f} retries"
        )
    return (
        f"elo={m[f'{prefix}/elo']:.0f} weak={m[f'{prefix}/bot_weak/point_share']:.2f} "
        f"strong={m[f'{prefix}/bot_strong/point_share']:.2f}"
    )


def resolve_checkpoint(ref: str) -> str:
    """A local .zip path, or an MLflow artifact URI like runs:/<id>/sb3/best.zip."""
    if Path(ref).exists():
        return ref
    import mlflow

    return mlflow.artifacts.download_artifacts(ref)


# Defaults of the DQN-only options. They are None on the command line so that
# another learner added later can report them as errors.
DQN_DEFAULTS = {
    "buffer_size": 300_000,
    "learning_starts": 20_000,
    "target_update": 5_000,
    "eps_start": 1.0,
    "eps_end": 0.03,
    "eps_frac": 0.3,
}


ALGO_DEFAULTS = {"dqn": DQN_DEFAULTS}

# Temperatures measured at every evaluation, and those that keep a best checkpoint.
# DQN acts by argmax.
EVAL_DEFAULTS = {"dqn": ("0", "0")}
# How pool snapshots act: a DQN snapshot by argmax.
SNAPSHOT_TEMPERATURE = {"dqn": 0.0}


def _flag(key: str) -> str:
    return f"--{key.replace('_', '-')}"


def resolve_algo_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Fills the defaults of the chosen algorithm and rejects options of another one."""
    for algo, defaults in ALGO_DEFAULTS.items():
        if algo == args.algo:
            continue
        wrong = [_flag(k) for k in defaults if getattr(args, k) is not None]
        if wrong:
            parser.error(f"{', '.join(wrong)}: {algo.upper()}-only option(s), not used by --algo {args.algo}")
    for key, value in ALGO_DEFAULTS[args.algo].items():
        if getattr(args, key) is None:
            setattr(args, key, value)
    eval_default, select_default = EVAL_DEFAULTS[args.algo]
    if args.eval_temperatures is None:
        args.eval_temperatures = eval_default
    if args.select_temperatures is None:
        args.select_temperatures = select_default
    if args.snapshot_temperature is None:
        args.snapshot_temperature = SNAPSHOT_TEMPERATURE[args.algo]


def build_hyper(args: argparse.Namespace) -> dict[str, Any]:
    """SB3 constructor arguments of the chosen algorithm."""
    if args.algo == "dqn":
        return dict(
            learning_rate=args.lr,
            gamma=args.gamma,
            buffer_size=args.buffer_size,
            batch_size=args.batch_size,
            learning_starts=args.learning_starts,
            target_update_interval=args.target_update,
            exploration_initial_eps=args.eps_start,
            exploration_final_eps=args.eps_end,
            exploration_fraction=args.eps_frac,
            train_freq=4,
            gradient_steps=max(1, args.n_envs // 2),
        )
    raise NotImplementedError(args.algo)


def checkpoint_algo(path: str | Path) -> str:
    """The algorithm an SB3 checkpoint was trained with, read from the
    hyperparameters stored in its "data" entry."""
    with zipfile.ZipFile(path) as z:
        data = json.loads(z.read("data"))
    if "target_update_interval" in data:
        return "dqn"
    raise ValueError(f"{path}: not a DQN checkpoint")


def build_model(args: argparse.Namespace, venv: VecEnv) -> Any:
    hyper = build_hyper(args)
    net = [int(x) for x in args.net.split(",")]
    if args.init_from:
        path = resolve_checkpoint(args.init_from)
        # A checkpoint only seeds a run of its own algorithm.
        found = checkpoint_algo(path)
        if found != args.algo:
            raise ValueError(f"--init-from is a {found} checkpoint, cannot continue it with --algo {args.algo}")
        # Loading rebuilds the model and seeds it (and its envs) with the stored
        # `seed`. Without --seed that is the checkpoint's seed, as it always was;
        # --seed replaces the stored value before that point, so passing the
        # checkpoint's own seed reproduces the run without --seed exactly.
        overrides = hyper if args.seed is None else {**hyper, "seed": args.seed}
        model = load_model(path, args.algo, env=venv, device="cpu", custom_objects=overrides)
        args.seed = model.seed  # what the run really uses, for its tags and params
        check_relu(model)
        return model
    if args.seed is None:
        args.seed = 0
    if args.algo == "dqn":
        return DoubleDQN("MlpPolicy", venv, policy_kwargs={"net_arch": net}, seed=args.seed, device="cpu", **hyper)
    raise NotImplementedError(args.algo)


def parse_temperatures(text: str) -> tuple[float, ...]:
    return tuple(check_temperature(float(x)) for x in text.split(","))


# Tags volley-train writes itself (the run's algorithm and comparison conditions,
# and best/best_t<T> markers). --tag cannot set them.
RESERVED_TAGS = {
    "algo", "algo_variant", "opponent", "rulesVersion", "seed", "steps", "n_envs",
    "touch_reward", "anneal_frac", "eval_points", "init_from", "snapshot_temperature",
    "train_data", "score_blind",
}  # fmt: skip


def parse_tags(items: Sequence[str] | None) -> dict[str, str]:
    tags = {}
    for item in items or ():
        key, sep, value = item.partition("=")
        if not sep or not key:
            raise ValueError(f"--tag expects KEY=VALUE, got {item!r}")
        if key in RESERVED_TAGS or key in STANDARD_TAGS or key == "best" or key.startswith(("best_", "mlflow.")):
            raise ValueError(f"--tag {key}: reserved, volley-train records it from the run itself")
        tags[key] = value
    return tags


def main(argv: Sequence[str] | None = None) -> None:
    prepare_process()
    parser = argparse.ArgumentParser(description="Train a Volley Cat agent")
    parser.add_argument("--algo", default="dqn", choices=ALGOS)
    parser.add_argument("--opponent", default="weak", choices=["weak", "strong", "mix", "pool"])
    parser.add_argument("--steps", type=int, default=300_000)
    parser.add_argument("--n-envs", type=int, default=8)
    parser.add_argument(
        "--seed",
        type=int,
        help="default: 0 for a new model; with --init-from, the checkpoint's own seed (the seed tag records it)",
    )
    parser.add_argument("--init-from", help="continue from a checkpoint (.zip path or runs:/... URI)")
    parser.add_argument("--run-name", help="run name after YYYYMMDD- (default: <algo>-<opponent>)")
    parser.add_argument("--experiment", help="MLflow experiment (default: game_cat/dqn-volleyball)")
    parser.add_argument("--register", action="store_true", help=f"register the best ONNX as {REGISTERED_MODEL}")
    parser.add_argument("--tag", action="append", metavar="KEY=VALUE", help="extra MLflow run tag (repeatable)")
    parser.add_argument(
        "--rallies",
        help="rally copy file (volley-rallies export/synth) whose transitions fill the replay buffer first",
    )
    # Shared hyperparameters
    parser.add_argument("--lr", type=float, default=2.5e-4)
    parser.add_argument("--gamma", type=float, default=0.99)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--net", default="256,256")
    # DQN-only hyperparameters (defaults in DQN_DEFAULTS)
    parser.add_argument("--buffer-size", type=int)
    parser.add_argument("--learning-starts", type=int)
    parser.add_argument("--target-update", type=int)
    parser.add_argument("--eps-start", type=float)
    parser.add_argument("--eps-end", type=float)
    parser.add_argument("--eps-frac", type=float)
    # Reward shaping and episodes
    parser.add_argument("--touch-reward", type=float, default=0.05)
    parser.add_argument("--anneal-frac", type=float, default=0.5)
    parser.add_argument("--max-decisions", type=int, default=3000)
    # Evaluation and pool
    parser.add_argument("--eval-freq", type=int, default=50_000)
    parser.add_argument("--eval-points", type=int, default=60)
    parser.add_argument("--eval-max-decisions", type=int, default=30000, help="decision budget per bot and attempt")
    parser.add_argument(
        "--eval-temperatures",
        help="comma-separated temperatures measured at every evaluation (0 = argmax). Default: 0",
    )
    parser.add_argument(
        "--select-temperatures",
        help="comma-separated subset of --eval-temperatures; each keeps its own best checkpoint. "
        "Default: 0 (best.zip)",
    )
    parser.add_argument("--snapshot-freq", type=int, default=100_000, help="pool only")
    parser.add_argument(
        "--snapshot-temperature",
        type=float,
        help="pool only: how frozen snapshots act (0 = argmax). Default: 0",
    )
    args = parser.parse_args(argv)
    if args.eval_points <= 0:
        parser.error("--eval-points must be positive")
    resolve_algo_args(parser, args)
    try:
        eval_temperatures = parse_temperatures(args.eval_temperatures)
        select_temperatures = parse_temperatures(args.select_temperatures)
    except ValueError as e:
        parser.error(f"temperatures: {e}")
    if len(set(eval_temperatures)) != len(eval_temperatures):
        parser.error("--eval-temperatures must be distinct")
    if any(t not in eval_temperatures for t in select_temperatures):
        parser.error("--select-temperatures must be a subset of --eval-temperatures")
    if len(set(select_temperatures)) != len(select_temperatures):
        parser.error("--select-temperatures must be distinct")
    try:
        args.snapshot_temperature = check_temperature(args.snapshot_temperature)
    except ValueError as e:
        parser.error(f"--snapshot-temperature: {e}")
    if args.register and len(select_temperatures) != 1:
        parser.error("--register needs exactly one --select-temperatures value")
    try:
        extra_tags = parse_tags(args.tag)
    except ValueError as e:
        parser.error(str(e))
    play_data = None
    if args.rallies:
        try:
            play_data = load_play_data(args.rallies)
        except (OSError, ValueError) as e:
            parser.error(f"--rallies: {e}")

    import mlflow
    import torch

    torch.set_num_threads(2)
    setup_mlflow(experiment_name(args.algo, args.experiment))

    # Env construction seeds as it always did (0 + i without --seed); a continued
    # model then reseeds the envs with its own seed (build_model).
    env_seed = 0 if args.seed is None else args.seed
    env_fns = [
        make_env_fn(args.opponent, args.max_decisions, args.touch_reward, env_seed + i, score_blind=play_data is not None)
        for i in range(args.n_envs)
    ]
    with without_token():  # env processes never talk to MLflow
        venv: VecEnv = SubprocVecEnv(env_fns) if args.n_envs > 1 else DummyVecEnv(env_fns)
    model = build_model(args, venv)
    added = 0
    if play_data is not None:
        blind_score_inputs(model.q_net)
        blind_score_inputs(model.q_net_target)
        added = prefill(model.replay_buffer, play_data.transitions)
    if added > model.buffer_size:
        print(f"WARNING: {added} rally transitions do not fit --buffer-size {model.buffer_size}; "
              "the first ones were overwritten", flush=True)

    run_tags = {"data_id": play_data.sha256} if play_data is not None else {}  # rally copy file hash only
    with start_run(args.run_name or f"{args.algo}-{args.opponent}", run_tags) as run, \
            tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        # The conditions two runs must share to be compared, as tags so they can be filtered on.
        tags = {
            "algo": args.algo,
            "opponent": args.opponent,
            "rulesVersion": _rules_version(),  # server tag rule
            "seed": args.seed,
            "steps": args.steps,
            "n_envs": args.n_envs,
            "touch_reward": args.touch_reward,
            "anneal_frac": args.anneal_frac,
            "eval_points": args.eval_points,
            "init_from": args.init_from or "none",
            "train_data": "training_rallies" if play_data else "none",
            "score_blind": play_data is not None,
        }
        if args.opponent == "pool":
            tags["snapshot_temperature"] = args.snapshot_temperature
        if args.algo == "dqn":
            tags["algo_variant"] = "double-dqn"
        mlflow.set_tags({**extra_tags, **tags})  # parse_tags keeps the two apart; ours win regardless
        mlflow.log_params({**vars(args), "frame_skip": FRAME_SKIP})
        if play_data is not None:
            # Counts and the file hash only, no rally content.
            mlflow.log_params({"rallies_sha256": play_data.sha256, "rallies_count": play_data.rallies})
            mlflow.log_metrics({"rallies/transitions": len(play_data.transitions), "rallies/prefilled": added})
            print(f"rallies: {play_data.rallies} rallies, {added} of {len(play_data.transitions)} "
                  "transitions in the replay buffer", flush=True)

        callback = MlflowCallback(
            out_dir,
            args.steps,
            args.touch_reward,
            args.anneal_frac,
            args.eval_freq,
            args.eval_points,
            args.snapshot_freq if args.opponent == "pool" else 0,
            eval_temperatures=eval_temperatures,
            select_temperatures=select_temperatures,
            eval_max_decisions=args.eval_max_decisions,
            snapshot_temperature=args.snapshot_temperature,
        )
        model.learn(total_timesteps=args.steps, callback=callback, progress_bar=False)
        venv.close()
        finish_run(model, callback, out_dir, args.algo, args.register, venv.observation_space.shape[0])
        for t, best in callback.best.items():
            if best.metrics:
                print(f"run {run.info.run_id}: {best.name} (T={t:g}) elo {best.elo:.0f} "
                      f"at step {best.metrics[f'{best.name}/step']:.0f}")
            else:
                print(f"run {run.info.run_id}: {best.name} (T={t:g}): no valid evaluation")


@dataclass(frozen=True)
class PlayData:
    rallies: int
    sha256: str
    transitions: Transitions


def load_play_data(path: str | Path) -> PlayData:
    """The rally copy file as transitions (rallies.py). Only this file is read."""
    import hashlib

    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    rallies = load_rallies(path)
    return PlayData(len(rallies), digest, transitions(rallies))


def finish_run(model: Any, callback: MlflowCallback, out_dir: Path, algo: str, register: bool, obs_size: int) -> None:
    """Logs each best checkpoint and its ONNX export (best.zip -> onnx, or
    best_t<T>.zip -> onnx_t<T>), and the model at the end of training
    (last.zip -> onnx_last, never registered). When no evaluation was valid,
    logs only last.zip (so the run can be continued) and the tag best=none; a
    select temperature without a valid evaluation gets the tag <name>=none."""
    import mlflow
    import onnx

    from .export import export_onnx

    found = [b for b in callback.best.values() if b.metrics]
    model.save(out_dir / "last.zip")
    mlflow.log_artifact(str(out_dir / "last.zip"), artifact_path="sb3")
    if not found:
        mlflow.set_tag("best", "none")
        print("WARNING: no valid evaluation in this run; skipping best.zip, ONNX export and registration", flush=True)
        return

    for b in callback.best.values():
        if not b.metrics:
            mlflow.set_tag(b.name, "none")
            print(f"WARNING: no valid evaluation for {b.name}; nothing exported for it", flush=True)
            continue
        mlflow.log_metrics(b.metrics)
        mlflow.log_artifact(str(out_dir / b.file), artifact_path="sb3")
        best = load_model(out_dir / b.file, algo, device="cpu")
        onnx_path = export_onnx(score_net(best), out_dir / f"{b.name}.onnx")
        mlflow.onnx.log_model(
            onnx.load(str(onnx_path)),
            name="onnx" + b.name[len("best"):],
            registered_model_name=REGISTERED_MODEL if register else None,
            input_example=np.zeros((1, obs_size), dtype=np.float32),
            save_as_external_data=False,
        )
    # The model at the step budget, for comparisons at equal steps (not a deploy candidate by itself).
    onnx_path = export_onnx(score_net(model), out_dir / "last.onnx")
    mlflow.onnx.log_model(
        onnx.load(str(onnx_path)),
        name="onnx_last",
        input_example=np.zeros((1, obs_size), dtype=np.float32),
        save_as_external_data=False,
    )


def _rules_version() -> int:
    from volley_core import constants

    return constants.RULES_VERSION


if __name__ == "__main__":
    main()
