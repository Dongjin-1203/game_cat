"""Train a Volley Cat agent and track everything in MLflow.

--algo picks the learner (dqn = Double DQN; ppo arrives in the next PR). Both
share the env, the callback, evaluation, snapshots and export: everything after
training only sees policies.score_net(model).

Stage 1 (vs rule bots):
    uv run volley-train --opponent weak --steps 300000
    uv run volley-train --opponent mix --steps 1000000 --init-from runs:/<id>/sb3/best.zip
Stage 2 (opponent pool: rule bots + frozen past versions of itself):
    uv run volley-train --opponent pool --steps 2000000 --init-from runs:/<id>/sb3/best.zip

Each run logs params, training curves, periodic evaluation against the rule-bot
anchors (point share, per-point Elo), the best SB3 checkpoint and its ONNX export.
With --register the ONNX model becomes a new version of the registered model
"volley-agent" in the MLflow Model Registry. A run whose evaluations were all
invalid (rallies that never end, see evaluate.py) has no best checkpoint: it
logs sb3/last.zip and the tag best=none, and exports and registers nothing.
"""

from __future__ import annotations

import argparse
import copy
import tempfile
import time
from collections import deque
from collections.abc import Sequence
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
from .policies import ALGOS, load_model, make_policy, score_net
from .tracking import REGISTERED_MODEL, experiment_name, setup_mlflow

# Logger values copied to MLflow when the learner records them
# (DQN: loss, q_mean; PPO: the rest).
TRAIN_LOG_KEYS = (
    "train/loss",
    "train/q_mean",
    "train/approx_kl",
    "train/clip_fraction",
    "train/entropy_loss",
    "train/explained_variance",
    "train/value_loss",
    "train/policy_gradient_loss",
)


def make_env_fn(opponent: str, max_decisions: int, touch_reward: float, seed: int):
    def _init():
        if opponent == "pool":
            pool = OpponentPool(make_bots("mix"), seed=seed)
            env = VolleyEnv(pool.sample, max_decisions=max_decisions, touch_reward=touch_reward, pool=pool)
        else:
            bots = make_bots(opponent)
            env = VolleyEnv(
                lambda rng: bots[int(rng.integers(len(bots)))],
                max_decisions=max_decisions,
                touch_reward=touch_reward,
            )
        env.reset(seed=seed)
        return Monitor(env)

    return _init


class MlflowCallback(BaseCallback):
    """Logs training stats, anneals the touch bonus, evaluates against the rule
    bots, keeps the best checkpoint and feeds the opponent pool.

    Works with any SB3 model that policies.score_net() understands. Each
    evaluation measures every temperature in `eval_temperatures` (same seed);
    `select_temperature` is the one logged under eval/ and used to pick
    best.zip, the others go under eval_t<T>/. Only a valid evaluation (every
    requested rally decided) can replace best.zip.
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
        select_temperature: float = 0.0,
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
        if select_temperature not in self.eval_temperatures:
            raise ValueError("select_temperature must be one of eval_temperatures")
        self.select_temperature = select_temperature
        self.snapshot_temperature = snapshot_temperature
        self.eval_max_decisions = eval_max_decisions
        self.ep_rewards: deque[float] = deque(maxlen=100)
        self.ep_lengths: deque[int] = deque(maxlen=100)
        self.best_elo = -float("inf")
        self.best_metrics: dict[str, float] = {}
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
            prefix = "eval" if temperature == self.select_temperature else f"eval_t{temperature:g}"
            metrics |= evaluate_policy(
                lambda s, t=temperature: make_policy(net, t, s),
                n_points=self.eval_points,
                seed=seed,
                max_decisions=self.eval_max_decisions,
                prefix=prefix,
            )
        mlflow.log_metrics(metrics, step=self.num_timesteps)
        if not metrics["eval/valid"]:
            print(
                f"[eval] step={self.num_timesteps} invalid: "
                f"weak {metrics['eval/bot_weak/points']:.0f}/{metrics['eval/bot_weak/points_requested']:.0f}, "
                f"strong {metrics['eval/bot_strong/points']:.0f}/{metrics['eval/bot_strong/points_requested']:.0f} "
                f"rallies after {metrics['eval/retries']:.0f} retries",
                flush=True,
            )
            return
        elo = metrics["eval/elo"]
        print(
            f"[eval] step={self.num_timesteps} elo={elo:.0f} "
            f"weak={metrics['eval/bot_weak/point_share']:.2f} strong={metrics['eval/bot_strong/point_share']:.2f}",
            flush=True,
        )
        if elo > self.best_elo:
            self.best_elo = elo
            self.best_metrics = {k.replace("eval/", "best/"): v for k, v in metrics.items() if k.startswith("eval/")}
            self.best_metrics["best/step"] = self.num_timesteps
            self.model.save(self.out_dir / "best.zip")


def resolve_checkpoint(ref: str) -> str:
    """A local .zip path, or an MLflow artifact URI like runs:/<id>/sb3/best.zip."""
    if Path(ref).exists():
        return ref
    import mlflow

    return mlflow.artifacts.download_artifacts(ref)


# Defaults of the DQN-only options. They are None on the command line so that
# setting one with another algorithm can be reported as an error.
DQN_DEFAULTS = {
    "buffer_size": 300_000,
    "learning_starts": 20_000,
    "target_update": 5_000,
    "eps_start": 1.0,
    "eps_end": 0.03,
    "eps_frac": 0.3,
}


def resolve_algo_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Fills the defaults of the chosen algorithm and rejects options of another one."""
    if args.algo == "dqn":
        for key, value in DQN_DEFAULTS.items():
            if getattr(args, key) is None:
                setattr(args, key, value)
        if args.eval_temperatures is None:
            args.eval_temperatures = "0"
        if args.select_temperature is None:
            args.select_temperature = 0.0
        return
    wrong = [f"--{k.replace('_', '-')}" for k in DQN_DEFAULTS if getattr(args, k) is not None]
    if wrong:
        parser.error(f"{', '.join(wrong)}: DQN-only option(s), not used by --algo {args.algo}")
    parser.error(f"--algo {args.algo} is not implemented yet")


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


def build_model(args: argparse.Namespace, venv: VecEnv) -> Any:
    hyper = build_hyper(args)
    if args.algo == "dqn":
        if args.init_from:
            return DoubleDQN.load(resolve_checkpoint(args.init_from), env=venv, device="cpu", custom_objects=hyper)
        net = [int(x) for x in args.net.split(",")]
        return DoubleDQN("MlpPolicy", venv, policy_kwargs={"net_arch": net}, seed=args.seed, device="cpu", **hyper)
    raise NotImplementedError(args.algo)


def parse_temperatures(text: str) -> tuple[float, ...]:
    return tuple(float(x) for x in text.split(","))


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Train a Volley Cat agent")
    parser.add_argument("--algo", default="dqn", choices=ALGOS)
    parser.add_argument("--opponent", default="weak", choices=["weak", "strong", "mix", "pool"])
    parser.add_argument("--steps", type=int, default=300_000)
    parser.add_argument("--n-envs", type=int, default=8)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--init-from", help="continue from a checkpoint (.zip path or runs:/... URI)")
    parser.add_argument("--run-name")
    parser.add_argument("--experiment", help="MLflow experiment (default: volley-dqn / volley-ppo by --algo)")
    parser.add_argument("--register", action="store_true", help=f"register the best ONNX as {REGISTERED_MODEL}")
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
        help="comma-separated temperatures measured at every evaluation (0 = argmax). dqn default: 0",
    )
    parser.add_argument(
        "--select-temperature", type=float, help="the one that picks best.zip (one of --eval-temperatures)"
    )
    parser.add_argument("--snapshot-freq", type=int, default=100_000, help="pool only")
    args = parser.parse_args(argv)
    if args.eval_points <= 0:
        parser.error("--eval-points must be positive")
    resolve_algo_args(parser, args)
    eval_temperatures = parse_temperatures(args.eval_temperatures)
    if args.select_temperature not in eval_temperatures:
        parser.error("--select-temperature must be one of --eval-temperatures")

    import mlflow
    import torch

    torch.set_num_threads(2)
    setup_mlflow(experiment_name(args.algo, args.experiment))

    env_fns = [
        make_env_fn(args.opponent, args.max_decisions, args.touch_reward, args.seed + i) for i in range(args.n_envs)
    ]
    venv: VecEnv = SubprocVecEnv(env_fns) if args.n_envs > 1 else DummyVecEnv(env_fns)
    model = build_model(args, venv)

    with mlflow.start_run(run_name=args.run_name) as run, tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        tags = {"algo": args.algo, "opponent": args.opponent, "rules_version": _rules_version()}
        if args.algo == "dqn":
            tags["algo_variant"] = "double-dqn"
        mlflow.set_tags(tags)
        mlflow.log_params({**vars(args), "frame_skip": FRAME_SKIP})

        callback = MlflowCallback(
            out_dir,
            args.steps,
            args.touch_reward,
            args.anneal_frac,
            args.eval_freq,
            args.eval_points,
            args.snapshot_freq if args.opponent == "pool" else 0,
            eval_temperatures=eval_temperatures,
            select_temperature=args.select_temperature,
            eval_max_decisions=args.eval_max_decisions,
        )
        model.learn(total_timesteps=args.steps, callback=callback, progress_bar=False)
        venv.close()
        finish_run(model, callback, out_dir, args.algo, args.register, venv.observation_space.shape[0])
        if callback.best_metrics:
            print(
                f"run {run.info.run_id}: best elo {callback.best_elo:.0f} at step {callback.best_metrics.get('best/step')}"
            )
        else:
            print(f"run {run.info.run_id}: no valid evaluation, saved sb3/last.zip only")


def finish_run(model: Any, callback: MlflowCallback, out_dir: Path, algo: str, register: bool, obs_size: int) -> None:
    """Logs the best checkpoint and its ONNX export, or, when no evaluation was
    valid, only the last checkpoint (so the run can be continued)."""
    import mlflow
    import onnx

    from .export import export_onnx

    if not callback.best_metrics:
        model.save(out_dir / "last.zip")
        mlflow.log_artifact(str(out_dir / "last.zip"), artifact_path="sb3")
        mlflow.set_tag("best", "none")
        print("WARNING: no valid evaluation in this run; skipping best.zip, ONNX export and registration", flush=True)
        return

    mlflow.log_metrics(callback.best_metrics)
    mlflow.log_artifact(str(out_dir / "best.zip"), artifact_path="sb3")
    best = load_model(out_dir / "best.zip", algo, device="cpu")
    onnx_path = export_onnx(score_net(best), out_dir / "volley_agent.onnx")
    mlflow.onnx.log_model(
        onnx.load(str(onnx_path)),
        name="onnx",
        registered_model_name=REGISTERED_MODEL if register else None,
        input_example=np.zeros((1, obs_size), dtype=np.float32),
        save_as_external_data=False,
    )


def _rules_version() -> int:
    from volley_core import constants

    return constants.RULES_VERSION


if __name__ == "__main__":
    main()
