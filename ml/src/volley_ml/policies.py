"""What every algorithm shares once it is trained: a network that maps an
observation to 9 action scores.

- DQN: the scores are Q-values (`model.q_net`).
- PPO: the scores are the policy logits (the actor MLP followed by `action_net`).

Snapshots in the opponent pool, evaluation and ONNX export all go through
score_net(), and actions are picked from the scores with choose_action(), the
same rule as chooseAction() in apps/web/src/game/controllers.ts:
temperature 0 is argmax, otherwise sample from softmax(scores / temperature).
Sampling only uses the generator it is given, never the global numpy, random
or torch state, so evaluating a model does not change what training samples next.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Callable

import numpy as np
import torch

ALGOS = ("dqn", "ppo")

Policy = Callable[[np.ndarray], int]

# Temperatures accepted anywhere (training evaluation, volley-eval, the web manifest).
# Upper bound: the planned grids stop at 0.3 (DQN) and 5 (PPO,
# docs/ppo-integration-plan.md 4). At T=100 a score gap of 10 changes a
# probability by a factor of e^0.1 = 1.1, so the policy is already almost
# uniform for both Q-values (median top-2 gap 0.01) and PPO logits (1.24);
# anything larger only differs from random play in name.
MAX_TEMPERATURE = 100.0
# Temperatures are hand-set knobs (the grids use steps of 0.05); four decimals
# keep every value representable in a short file and metric name.
TEMPERATURE_DECIMALS = 4


def check_algo(algo: str) -> str:
    if algo not in ALGOS:
        raise ValueError(f"unknown algo {algo!r}: expected one of {ALGOS}")
    return algo


def score_net(model: Any) -> torch.nn.Module:
    """The module mapping observations [N, 20] to action scores [N, 9].

    It shares parameters with `model`: deepcopy it before freezing a snapshot.
    """
    from stable_baselines3 import DQN, PPO

    if isinstance(model, DQN):
        return model.q_net
    if isinstance(model, PPO):
        policy = model.policy
        return torch.nn.Sequential(*policy.mlp_extractor.policy_net, policy.action_net)
    raise TypeError(f"no score network for {type(model).__name__}")


def check_relu(model: Any) -> None:
    """The web MLP (export.onnx_to_mlp, models.ts) is Linear layers with ReLU in
    between. SB3's PPO defaults to Tanh, so a PPO actor must be built with
    activation_fn=nn.ReLU; anything else is refused before training on it."""
    leaves = [m for m in score_net(model).modules() if not list(m.children())]
    bad = sorted({type(m).__name__ for m in leaves if not isinstance(m, (torch.nn.Linear, torch.nn.ReLU, torch.nn.Flatten))})
    if bad:
        raise ValueError(f"score network uses {', '.join(bad)}: only ReLU MLPs can be exported to the web app")


def load_model(path: str | Path, algo: str, **kwargs: Any) -> Any:
    """Loads an SB3 checkpoint saved by volley-train."""
    if check_algo(algo) == "dqn":
        from .dqn import DoubleDQN

        return DoubleDQN.load(path, **kwargs)
    from stable_baselines3 import PPO

    return PPO.load(path, **kwargs)


def check_temperature(temperature: float) -> float:
    """The one validation for a softmax temperature: finite, 0 <= T <= MAX_TEMPERATURE,
    at most TEMPERATURE_DECIMALS decimals. Returns it as a float."""
    t = float(temperature)
    if not math.isfinite(t) or not 0 <= t <= MAX_TEMPERATURE:
        raise ValueError(f"temperature must be a finite number in [0, {MAX_TEMPERATURE:g}], got {temperature!r}")
    if round(t, TEMPERATURE_DECIMALS) != t:
        raise ValueError(f"temperature {temperature!r} has more than {TEMPERATURE_DECIMALS} decimals")
    return t


def temperature_label(temperature: float) -> str:
    """A short name part for a checked temperature, letters, digits and "p" only
    (MLflow refuses "." in model names): 0 -> "0", 1 -> "1", 0.5 -> "0p5",
    99.9999 -> "99p9999". Distinct temperatures get distinct labels."""
    t = check_temperature(temperature)
    return f"{t:.{TEMPERATURE_DECIMALS}f}".rstrip("0").rstrip(".").replace(".", "p")


def choose_action(scores: np.ndarray, temperature: float, rng: np.random.Generator) -> int:
    """Same rule as chooseAction() in controllers.ts."""
    best = int(np.argmax(scores))
    if temperature <= 0:
        return best
    p = np.exp((scores - scores[best]) / temperature)
    return int(rng.choice(len(scores), p=p / p.sum()))


def make_policy(net: torch.nn.Module, temperature: float, seed: int) -> Policy:
    """obs -> action. `seed` feeds a generator of its own (used only when temperature > 0)."""
    rng = np.random.default_rng(seed)

    def policy(obs: np.ndarray) -> int:
        with torch.no_grad():
            scores = net(torch.as_tensor(np.asarray(obs, dtype=np.float32))[None])[0].numpy()
        return choose_action(scores, temperature, rng)

    return policy
