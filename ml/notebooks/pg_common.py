"""Shared plumbing for the policy-gradient notebooks.

Only environment batching, evaluation and plotting live here. Networks, losses,
advantage estimation and update loops are written out in the notebooks.
Everything imports the existing volley_ml package without changing it.
"""

from __future__ import annotations

import json
import platform
import subprocess
from collections.abc import Callable
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import torch
from matplotlib import font_manager
from volley_core import NUM_ACTIONS, OBS_SIZE

from volley_ml.env import VolleyEnv
from volley_ml.evaluate import MatchResult, play_points
from volley_ml.export import WEB_MODELS_DIR, mlp_forward
from volley_ml.opponents import make_bots

# Validated categorical order (color-vision safe); assign by entity, never by rank.
COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
MUTED = "#6b6a66"

_installed = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams.update({
    # First Korean font that exists here (Windows, macOS, Linux), then the default for symbols.
    "font.family": [f for f in ("Malgun Gothic", "AppleGothic", "NanumGothic") if f in _installed] + ["DejaVu Sans"],
    "axes.unicode_minus": False,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.color": "#e6e5e0",
    "grid.linewidth": 0.8,
    "axes.axisbelow": True,
    "lines.linewidth": 2,
    "figure.dpi": 90,
})


class VecVolley:
    """Steps `n_envs` VolleyEnv copies in one process and auto-resets finished ones.

    step() returns (obs, reward, terminated, truncated, next_obs).
    - obs: what the policy acts on next (already the new game's first observation
      when the old game ended).
    - next_obs: the true successor s_{t+1} of this transition. It differs from
      `obs` only where a game ended, and is what V(s_{t+1}) must be computed from.
    """

    def __init__(self, n_envs: int, seed: int, opponent: str = "weak", max_decisions: int = 3000) -> None:
        bots = make_bots(opponent)
        self.envs = [
            VolleyEnv(lambda rng: bots[int(rng.integers(len(bots)))], max_decisions=max_decisions)
            for _ in range(n_envs)
        ]
        self.n_envs = n_envs
        self.obs = np.stack([e.reset(seed=seed * 1000 + i)[0] for i, e in enumerate(self.envs)])
        self.steps = 0  # env steps (= agent decisions) over all copies
        self.points: list[tuple[int, int]] = []  # (env steps so far, 1 if the agent won the rally)
        self.n_terminated = self.n_truncated = 0

    def step(self, actions: np.ndarray, active: np.ndarray | None = None):
        """active: optional bool mask; copies set to False are left untouched."""
        n = self.n_envs
        rewards = np.zeros(n, dtype=np.float32)
        terminated = np.zeros(n, dtype=bool)
        truncated = np.zeros(n, dtype=bool)
        next_obs = self.obs.copy()
        obs = self.obs.copy()
        for i, env in enumerate(self.envs):
            if active is not None and not active[i]:
                continue
            next_obs[i], rewards[i], terminated[i], truncated[i], info = env.step(actions[i])
            self.steps += 1
            if info["point"]:
                self.points.append((self.steps, int(info["point"] > 0)))
            obs[i] = env.reset()[0] if terminated[i] or truncated[i] else next_obs[i]
        self.n_terminated += int(terminated.sum())
        self.n_truncated += int(truncated.sum())
        self.obs = obs
        return obs, rewards, terminated, truncated, next_obs


def seed_everything(seed: int) -> None:
    np.random.seed(seed)
    torch.manual_seed(seed)


def softmax_policy(actor: torch.nn.Module | Callable, seed: int, temperature: float = 1.0):
    """obs -> action for evaluation. temperature 0 = argmax, 1 = the policy as trained."""
    rng = np.random.default_rng(seed)

    def act(obs: np.ndarray) -> int:
        if isinstance(actor, torch.nn.Module):
            with torch.no_grad():
                z = actor(torch.from_numpy(obs)[None])[0].numpy().astype(np.float64)
        else:
            z = actor(obs).astype(np.float64)
        if temperature <= 0:
            return int(z.argmax())
        p = np.exp((z - z.max()) / temperature)
        return int(rng.choice(len(p), p=p / p.sum()))

    return act


def random_policy(seed: int):
    rng = np.random.default_rng(seed)
    return lambda _obs: int(rng.integers(NUM_ACTIONS))


def evaluate(policy, n_points: int = 300, opponent: str = "weak", seed: int = 50_000) -> MatchResult:
    """Plays rallies with the repo's own evaluator (volley_ml.evaluate.play_points).

    Two deterministic players can rally forever, so there is a decision budget;
    check `.points` when a result may have fallen short of `n_points`.
    """
    return play_points(policy, make_bots(opponent)[0], n_points, seed=seed, max_decisions=60_000)


def fmt(r: MatchResult, n_points: int = 300) -> str:
    return f"{r.share:.3f}" + ("" if r.points == n_points else f" ({r.points}랠리만 끝남)")


def results_table(runs: dict[str, list[dict]], n_points: int = 300, opponent: str = "weak") -> dict[str, np.ndarray]:
    """Evaluates every trained actor the same way. Returns label -> sampled share per seed."""
    print(f"평가: {opponent} 봇 상대 {n_points}랠리씩, 평가 시드 공통. 표집 = 정책에서 샘플링, greedy = argmax")
    print(f"{'방법':<26}{'시드':>4}{'스텝':>9}{'업데이트':>7}{'절단':>5}{'엔트로피':>7}{'표집':>8}{'greedy':>8}")
    out = {}
    for label, seeds in runs.items():
        sampled = []
        for r in seeds:
            s = evaluate(softmax_policy(r["actor"], seed=0), n_points, opponent)
            g = evaluate(softmax_policy(r["actor"], seed=0, temperature=0), n_points, opponent)
            sampled.append(s.share)
            print(f"{label:<26}{r['seed']:>4}{r['steps']:>11,}{len(r['entropy']):>9}{r['n_truncated']:>7}"
                  f"{r['entropy'][-1]:>10.2f}{fmt(s, n_points):>10}{fmt(g, n_points):>9}")
        out[label] = np.array(sampled)
    print()
    for label, x in out.items():
        print(f"{label:<26} 표집 득점률 평균 {x.mean():.3f}  (최소 {x.min():.3f}, 최대 {x.max():.3f}, 시드 {len(x)}개)")
    return out


def describe_run() -> None:
    """Prints what this notebook ran on, so saved outputs can be traced."""
    commit = subprocess.run(["git", "log", "-1", "--format=%h %cs", "--", "../src"], check=False, capture_output=True,
                            text=True, cwd=Path(__file__).parent).stdout.strip()
    print(f"ml/src 마지막 커밋: {commit}")
    print(f"Python {platform.python_version()}, torch {torch.__version__} (CPU, 스레드 {torch.get_num_threads()}개), "
          f"{platform.system()}")


def load_web_q(model_id: str):
    """Q(obs) of a DQN already deployed to the web app (read only)."""
    manifest = json.loads((WEB_MODELS_DIR / "manifest.json").read_text(encoding="utf-8"))
    entry = next(m for m in manifest["models"] if m["id"] == model_id)
    data = np.fromfile(WEB_MODELS_DIR / f"{model_id}.bin", dtype="<f4")
    layers, off = [], 0
    for n_in, n_out in entry["layers"]:
        w = data[off : off + n_in * n_out].reshape(n_out, n_in)
        off += n_in * n_out
        layers.append((w, data[off : off + n_out]))
        off += n_out
    assert off == data.size and entry["layers"][0][0] == OBS_SIZE
    return lambda obs: mlp_forward(layers, obs[None])[0]


def share_curve(points: list[tuple[int, int]], total_steps: int, n_bins: int = 15):
    """Training rallies binned by env steps -> (bin centres, share of rallies won)."""
    steps, won = np.array(points).T
    edges = np.linspace(0, total_steps, n_bins + 1)
    idx = np.clip(np.digitize(steps, edges) - 1, 0, n_bins - 1)
    share = np.array([won[idx == b].mean() if (idx == b).any() else np.nan for b in range(n_bins)])
    return (edges[:-1] + edges[1:]) / 2, share


def plot_learning(runs: dict[str, list[dict]], total_steps: int, title: str, refs: dict[str, float] | None = None,
                  colors: dict[str, str] | None = None):
    """runs: label -> one dict per seed with a "points" log. Thin lines = seeds, thick = mean."""
    _, ax = plt.subplots(figsize=(8.5, 4))
    for i, (label, seeds) in enumerate(runs.items()):
        color = (colors or {}).get(label, COLORS[i])
        curves = [share_curve(r["points"], total_steps) for r in seeds]
        x = curves[0][0] / 1000
        ys = np.array([c[1] for c in curves])
        for y in ys:
            ax.plot(x, y, color=color, lw=0.9, alpha=0.35)
        ax.plot(x, ys.mean(0), color=color, label=f"{label} (시드 {len(seeds)}개 평균)")
    for name, value in (refs or {}).items():
        ax.axhline(value, color=MUTED, lw=1.2, ls="--")
        ax.annotate(name, (1.0, value), xycoords=("axes fraction", "data"), xytext=(0, 4),
                    textcoords="offset points", ha="right", color=MUTED, fontsize=9)
    ax.set(xlabel="환경 스텝 (천)", ylabel="학습 중 득점률", ylim=(0, 1))
    ax.set_title(title, loc="left", pad=28)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncols=len(runs), frameon=False, fontsize=9, borderaxespad=0.2)
    plt.show()
