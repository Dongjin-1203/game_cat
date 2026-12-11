"""Train a Volley Cat agent with Double DQN and track everything in MLflow.

Stage 1 (vs rule bots):
    uv run volley-train --opponent weak --steps 300000
    uv run volley-train --opponent mix --steps 1000000 --init-from runs:/<id>/sb3/best.zip
Stage 2 (opponent pool: rule bots + frozen past versions of itself):
    uv run volley-train --opponent pool --steps 2000000 --init-from runs:/<id>/sb3/best.zip

Each run logs params, training curves, periodic evaluation against the rule-bot
anchors (point share, per-point Elo), the best SB3 checkpoint and its ONNX export.
With --register the ONNX model becomes a new version of the registered model
"volley-agent" in the MLflow Model Registry.
"""

from __future__ import annotations

import argparse
import copy
import tempfile
import time
from collections import deque
from pathlib import Path

import numpy as np
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.monitor import Monitor
from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv, VecEnv

from .dqn import DoubleDQN
from .env import FRAME_SKIP, VolleyEnv
from .evaluate import evaluate_policy
from .opponents import OpponentPool, make_bots
from .tracking import REGISTERED_MODEL, setup_mlflow


def make_env_fn(opponent: str, max_decisions: int, touch_reward: float, seed: int):
    def _init():
        if opponent == "pool":
            pool = OpponentPool(make_bots("mix"))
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
    bots, keeps the best checkpoint and feeds the opponent pool."""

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
            metrics = {
                "train/touch_bonus": bonus,
                "train/exploration_rate": self.model.exploration_rate,
                "time/steps_per_sec": t / max(1e-6, time.time() - self._t0),
            }
            if self.ep_rewards:
                metrics["rollout/ep_rew_mean"] = float(np.mean(self.ep_rewards))
                metrics["rollout/ep_len_mean"] = float(np.mean(self.ep_lengths))
            for key in ("train/loss", "train/q_mean"):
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
        frozen = copy.deepcopy(self.model.q_net).cpu()
        self.training_env.env_method("add_snapshot", frozen, f"self@{self.num_timesteps}")

    def _evaluate(self) -> None:
        import mlflow

        metrics = evaluate_policy(
            lambda obs: int(self.model.predict(obs, deterministic=True)[0]),
            n_points=self.eval_points,
            seed=10_000 + self.num_timesteps,
        )
        mlflow.log_metrics(metrics, step=self.num_timesteps)
        elo = metrics["eval/elo"]
        print(
            f"[eval] step={self.num_timesteps} elo={elo:.0f} "
            f"weak={metrics['eval/bot_weak/point_share']:.2f} strong={metrics['eval/bot_strong/point_share']:.2f}",
            flush=True,
        )
        if elo > self.best_elo:
            self.best_elo = elo
            self.best_metrics = {k.replace("eval/", "best/"): v for k, v in metrics.items()}
            self.best_metrics["best/step"] = self.num_timesteps
            self.model.save(self.out_dir / "best.zip")


def resolve_checkpoint(ref: str) -> str:
    """A local .zip path, or an MLflow artifact URI like runs:/<id>/sb3/best.zip."""
    if Path(ref).exists():
        return ref
    import mlflow

    return mlflow.artifacts.download_artifacts(ref)


def main() -> None:
    parser = argparse.ArgumentParser(description="Train a Volley Cat agent (Double DQN)")
    parser.add_argument("--opponent", default="weak", choices=["weak", "strong", "mix", "pool"])
    parser.add_argument("--steps", type=int, default=300_000)
    parser.add_argument("--n-envs", type=int, default=8)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--init-from", help="continue from a checkpoint (.zip path or runs:/... URI)")
    parser.add_argument("--run-name")
    parser.add_argument("--register", action="store_true", help=f"register the best ONNX as {REGISTERED_MODEL}")
    # DQN hyperparameters
    parser.add_argument("--lr", type=float, default=2.5e-4)
    parser.add_argument("--gamma", type=float, default=0.99)
    parser.add_argument("--buffer-size", type=int, default=300_000)
    parser.add_argument("--batch-size", type=int, default=256)
    parser.add_argument("--learning-starts", type=int, default=20_000)
    parser.add_argument("--target-update", type=int, default=5_000)
    parser.add_argument("--eps-start", type=float, default=1.0)
    parser.add_argument("--eps-end", type=float, default=0.03)
    parser.add_argument("--eps-frac", type=float, default=0.3)
    parser.add_argument("--net", default="256,256")
    # Reward shaping and episodes
    parser.add_argument("--touch-reward", type=float, default=0.05)
    parser.add_argument("--anneal-frac", type=float, default=0.5)
    parser.add_argument("--max-decisions", type=int, default=3000)
    # Evaluation and pool
    parser.add_argument("--eval-freq", type=int, default=50_000)
    parser.add_argument("--eval-points", type=int, default=60)
    parser.add_argument("--snapshot-freq", type=int, default=100_000, help="pool only")
    args = parser.parse_args()

    import mlflow
    import onnx
    import torch

    from .export import export_onnx

    torch.set_num_threads(2)
    setup_mlflow()

    env_fns = [
        make_env_fn(args.opponent, args.max_decisions, args.touch_reward, args.seed + i) for i in range(args.n_envs)
    ]
    venv: VecEnv = SubprocVecEnv(env_fns) if args.n_envs > 1 else DummyVecEnv(env_fns)

    hyper = dict(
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
    if args.init_from:
        model = DoubleDQN.load(resolve_checkpoint(args.init_from), env=venv, device="cpu", custom_objects=hyper)
    else:
        net = [int(x) for x in args.net.split(",")]
        model = DoubleDQN("MlpPolicy", venv, policy_kwargs={"net_arch": net}, seed=args.seed, device="cpu", **hyper)

    with mlflow.start_run(run_name=args.run_name) as run, tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        mlflow.set_tags({"algo": "double-dqn", "opponent": args.opponent, "rules_version": _rules_version()})
        mlflow.log_params({**vars(args), "frame_skip": FRAME_SKIP})

        callback = MlflowCallback(
            out_dir,
            args.steps,
            args.touch_reward,
            args.anneal_frac,
            args.eval_freq,
            args.eval_points,
            args.snapshot_freq if args.opponent == "pool" else 0,
        )
        model.learn(total_timesteps=args.steps, callback=callback, progress_bar=False)
        venv.close()

        mlflow.log_metrics(callback.best_metrics)
        mlflow.log_artifact(str(out_dir / "best.zip"), artifact_path="sb3")
        best = DoubleDQN.load(out_dir / "best.zip", device="cpu")
        onnx_path = export_onnx(best.q_net, out_dir / "volley_agent.onnx")
        mlflow.onnx.log_model(
            onnx.load(str(onnx_path)),
            name="onnx",
            registered_model_name=REGISTERED_MODEL if args.register else None,
            input_example=np.zeros((1, venv.observation_space.shape[0]), dtype=np.float32),
            save_as_external_data=False,
        )
        print(f"run {run.info.run_id}: best elo {callback.best_elo:.0f} at step {callback.best_metrics.get('best/step')}")


def _rules_version() -> int:
    from volley_core import constants

    return constants.RULES_VERSION


if __name__ == "__main__":
    main()
