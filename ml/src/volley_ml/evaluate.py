"""Evaluate an agent against the rule-bot anchors and estimate its Elo.

Elo here is measured per point (each rally is one "game"), which gives far more
samples per match than counting whole games. Anchors are the rule bots with
fixed ratings (docs/design.md 4-2), so ratings stay comparable across training
generations.
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from typing import Callable

import numpy as np
from volley_core import BOT_STRONG, BOT_WEAK

from .env import VolleyEnv
from .opponents import Opponent, RuleBotOpponent

# Anchor ratings on the per-point scale. bot-strong is placed from measured
# bot-vs-bot point share: measure_anchor_gap() gave +301 (RULES_VERSION 2).
ANCHOR_ELO = {"bot-weak": 800.0, "bot-strong": 1100.0}

Policy = Callable[[np.ndarray], int]


@dataclass
class MatchResult:
    opponent: str
    points_won: int
    points_lost: int

    @property
    def points(self) -> int:
        return self.points_won + self.points_lost

    @property
    def share(self) -> float:
        return self.points_won / self.points if self.points else 0.5


def play_points(
    policy: Policy,
    opponent: Opponent,
    n_points: int,
    seed: int = 0,
    max_decisions: int = 30000,
) -> MatchResult:
    """Plays until `n_points` rallies are decided (or the decision budget runs out),
    alternating the agent's side every episode."""
    won = lost = decisions = 0
    episode = 0
    while won + lost < n_points and decisions < max_decisions:
        env = VolleyEnv(lambda _rng: opponent, agent_side=episode % 2, max_decisions=max_decisions)
        obs, _ = env.reset(seed=seed + episode)
        done = False
        while not done and won + lost < n_points and decisions < max_decisions:
            obs, _, terminated, truncated, info = env.step(policy(obs))
            decisions += 1
            if info["point"] > 0:
                won += 1
            elif info["point"] < 0:
                lost += 1
            done = terminated or truncated
        episode += 1
    return MatchResult(opponent.name, won, lost)


def elo_from_results(results: list[MatchResult], anchors: dict[str, float] = ANCHOR_ELO) -> float:
    """Joint maximum-likelihood Elo over all anchors.

    Finds the rating R whose expected total points match the points actually won:
    sum_a n_a / (1 + 10^((R_a - R) / 400)) = sum_a won_a. The left side increases
    with R, so for fixed rally counts winning more points never lowers the rating.
    The total is kept half a point away from a shutout, where R would be infinite.
    """
    used = [r for r in results if r.opponent in anchors and r.points > 0]
    if not used:
        return float("nan")
    total = sum(r.points for r in used)
    won = min(max(sum(r.points_won for r in used), 0.5), total - 0.5)

    def expected(elo: float) -> float:
        return sum(r.points / (1 + 10 ** ((anchors[r.opponent] - elo) / 400)) for r in used)

    # The answer lies between the ratings the overall share implies at each anchor.
    offset = 400 * math.log10(won / (total - won))
    lo = min(anchors[r.opponent] for r in used) + offset
    hi = max(anchors[r.opponent] for r in used) + offset
    for _ in range(60):
        mid = (lo + hi) / 2
        if expected(mid) < won:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def evaluate_policy(policy: Policy, n_points: int = 60, seed: int = 12345) -> dict[str, float]:
    results = [
        play_points(policy, RuleBotOpponent(BOT_WEAK), n_points, seed),
        play_points(policy, RuleBotOpponent(BOT_STRONG), n_points, seed + 1000),
    ]
    metrics = {}
    for r in results:
        key = r.opponent.replace("-", "_")
        metrics[f"eval/{key}/point_share"] = r.share
        metrics[f"eval/{key}/points"] = r.points
    metrics["eval/elo"] = elo_from_results(results)
    return metrics


def measure_anchor_gap(n_points: int = 400, seed: int = 7) -> float:
    """Per-point Elo gap between bot-strong and bot-weak, from bot-vs-bot play
    (strong bot alternates sides every game)."""
    from volley_core import bot_input, init, is_terminal, step
    from volley_core import constants as C

    won = lost = 0
    game = 0
    while won + lost < n_points:
        strong_side = game % 2
        s = init(seed + game)
        while not is_terminal(s) and s.frame < 60000 and won + lost < n_points:
            levels = (BOT_STRONG, BOT_WEAK) if strong_side == 0 else (BOT_WEAK, BOT_STRONG)
            before = s.score[strong_side]
            if step(s, bot_input(s, 0, levels[0]), bot_input(s, 1, levels[1])) & C.EV_SCORE:
                if s.score[strong_side] > before:
                    won += 1
                else:
                    lost += 1
        game += 1
    p = min(max(won / (won + lost), 0.01), 0.99)
    return 400 * math.log10(p / (1 - p))


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate a saved DQN model against the rule bots")
    parser.add_argument("model", nargs="?", help="path to an SB3 .zip model")
    parser.add_argument("--points", type=int, default=100)
    parser.add_argument("--anchor-gap", action="store_true", help="measure bot-strong vs bot-weak instead")
    args = parser.parse_args()

    if args.anchor_gap:
        print(f"bot-strong - bot-weak per-point Elo gap: {measure_anchor_gap(args.points):.0f}")
        return
    if not args.model:
        parser.error("model path required")

    from stable_baselines3 import DQN

    model = DQN.load(args.model, device="cpu")
    metrics = evaluate_policy(lambda obs: int(model.predict(obs, deterministic=True)[0]), args.points)
    for k, v in metrics.items():
        print(f"{k}: {v:.3f}")


if __name__ == "__main__":
    main()
