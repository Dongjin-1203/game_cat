"""Evaluate an agent against the rule-bot anchors and estimate its Elo.

Elo here is measured per point (each rally is one "game"), which gives far more
samples per match than counting whole games. Anchors are the rule bots with
fixed ratings (docs/design.md 4-2), so ratings stay comparable across training
generations.

Two deterministic players can rally forever, so an evaluation may stop before
every requested rally is decided. Such a result is incomplete: it is measured
again with a shifted seed (at most MAX_EVAL_RETRIES times) and, if it is still
incomplete, reported as invalid with no Elo (docs/ppo-integration-plan.md 5-1).
"""

from __future__ import annotations

import argparse
import math
from dataclasses import dataclass
from typing import Callable

from volley_core import BOT_STRONG, BOT_WEAK

from .env import VolleyEnv
from .opponents import Opponent, RuleBotOpponent
from .policies import ALGOS, Policy, check_temperature, load_model, make_policy, score_net

# Anchor ratings on the per-point scale. bot-strong is placed from measured
# bot-vs-bot point share: measure_anchor_gap() gave +301 (RULES_VERSION 2).
ANCHOR_ELO = {"bot-weak": 800.0, "bot-strong": 1100.0}

# An incomplete evaluation is measured again this many times at most, each time
# with the seed moved by RETRY_SEED_STEP.
MAX_EVAL_RETRIES = 2
RETRY_SEED_STEP = 1_000_000


@dataclass
class MatchResult:
    opponent: str
    points_won: int
    points_lost: int
    points_requested: int = 0
    # Games stopped by a frame or decision limit with the rally still going.
    capped_games: int = 0
    # How many such games the measurement tolerates: their unfinished rally is
    # left out (calibrate.MAX_CAPPED_SHARE). 0 everywhere training evaluates.
    max_capped_games: int = 0

    @property
    def points(self) -> int:
        return self.points_won + self.points_lost

    @property
    def share(self) -> float:
        return self.points_won / self.points if self.points else 0.5

    @property
    def complete(self) -> bool:
        """Every requested rally decided, with at most `max_capped_games` games
        capped on the way. A result that asked for no rally is never complete:
        it carries no information and must not count as valid."""
        return (self.points_requested > 0 and self.points >= self.points_requested
                and self.capped_games <= self.max_capped_games)


def play_points(
    policy: Policy,
    opponent: Opponent,
    n_points: int,
    seed: int = 0,
    max_decisions: int = 30000,
) -> MatchResult:
    """Plays until `n_points` rallies are decided (or the decision budget runs out),
    alternating the agent's side every episode. A result cut short by the budget
    is not `complete`."""
    won = lost = decisions = capped = 0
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
            capped += truncated and won + lost < n_points
        episode += 1
    if won + lost < n_points and not capped:
        capped = 1  # the budget ran out mid-game
    return MatchResult(opponent.name, won, lost, n_points, capped)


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


def check_points(n_points: int) -> None:
    """Rallies requested per bot must be positive: 0 would give no result to judge."""
    if n_points <= 0:
        raise ValueError(f"rallies per bot must be positive, got {n_points}")


def evaluate_policy(
    make_policy: Callable[[int], Policy],
    n_points: int = 60,
    seed: int = 12345,
    max_decisions: int = 30000,
    max_retries: int = MAX_EVAL_RETRIES,
    prefix: str = "eval",
) -> dict[str, float]:
    """Plays `n_points` rallies against each rule bot and fits one Elo.

    make_policy(seed) builds the policy for one attempt; a sampling policy
    seeds its own generator from it, so the result depends only on `seed`.
    `{prefix}/valid` is 1 when every requested rally was decided, possibly
    after retries (`{prefix}/retries`). An invalid evaluation logs only its
    completion counts: no point share and no Elo.
    """
    check_points(n_points)
    for attempt in range(max_retries + 1):
        s = seed + attempt * RETRY_SEED_STEP
        policy = make_policy(s)
        results = [
            play_points(policy, RuleBotOpponent(BOT_WEAK), n_points, s, max_decisions),
            play_points(policy, RuleBotOpponent(BOT_STRONG), n_points, s + 1000, max_decisions),
        ]
        valid = all(r.complete for r in results)
        if valid:
            break
    metrics: dict[str, float] = {}
    for r in results:
        key = f"{prefix}/{r.opponent.replace('-', '_')}"
        if valid:
            metrics[f"{key}/point_share"] = r.share
        metrics[f"{key}/points"] = r.points
        metrics[f"{key}/points_requested"] = r.points_requested
        metrics[f"{key}/capped_games"] = r.capped_games
    metrics[f"{prefix}/valid"] = float(valid)
    metrics[f"{prefix}/retries"] = attempt
    if valid:
        metrics[f"{prefix}/elo"] = elo_from_results(results)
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
    parser = argparse.ArgumentParser(description="Evaluate a saved model against the rule bots")
    parser.add_argument("model", nargs="?", help="path to an SB3 .zip model")
    parser.add_argument("--algo", default="dqn", choices=ALGOS)
    parser.add_argument(
        "--temperature",
        type=float,
        action="append",
        help="0 = argmax, >0 = sample from softmax(scores / T); repeat to measure several. "
        "Default 0 for dqn; required for ppo",
    )
    parser.add_argument("--points", type=int, default=100)
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--anchor-gap", action="store_true", help="measure bot-strong vs bot-weak instead")
    args = parser.parse_args()

    if args.points <= 0:
        parser.error("--points must be positive")
    if args.anchor_gap:
        print(f"bot-strong - bot-weak per-point Elo gap: {measure_anchor_gap(args.points):.0f}")
        return
    if not args.model:
        parser.error("model path required")
    temperatures = args.temperature
    if temperatures is None:
        if args.algo != "dqn":
            parser.error("--temperature is required for ppo (0 = argmax, 1 = the trained distribution)")
        temperatures = [0.0]
    try:
        temperatures = [check_temperature(t) for t in temperatures]
    except ValueError as e:
        parser.error(str(e))

    net = score_net(load_model(args.model, args.algo, device="cpu"))
    for t in temperatures:
        metrics = evaluate_policy(lambda s, t=t: make_policy(net, t, s), args.points, args.seed)
        print(f"temperature {t:g}")
        for k, v in metrics.items():
            print(f"  {k}: {v:.3f}")


if __name__ == "__main__":
    main()
