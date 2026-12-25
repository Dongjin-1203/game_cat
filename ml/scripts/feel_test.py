"""3-3 strength feel test (issue #59): the four web opponents against human stand-ins.

Each web opponent (apps/web/public/models, manifest knobs as shipped) plays
full games (first to 15) against three stand-ins for a human player, sides
alternating every game, every serve varied with compare.vary_serve as in
volley-match (--start-jitter 0 plays the usual serve, as volley-calibrate does):

- bot-weak, bot-strong: the rule bots the Elo anchors use (800 / 1100)
- bot-strong-d12: bot-strong deciding from the state 12 frames (0.2 s) ago,
  about a human's reaction time

The adjacent tiers also play each other. Besides wins and the score margin it
counts what the opponent does per point (spikes, jumps, dives, frames spent
moving) so the taglines can be compared with the behaviour. These counts
depend on the stand-in (in #59 the tier order of dives and spikes flips between
them), so read them per stand-in, never from one alone.
Nothing is trained or written: models and settings are read only.

    uv run --project ml python ml/scripts/feel_test.py --games 40 --out feel.json
"""

from __future__ import annotations

import argparse
import json
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass

import numpy as np
from volley_core import constants as C
from volley_core import init, is_terminal, step
from volley_core.bot import BOT_STRONG, BOT_WEAK, bot_input
from volley_ml.calibrate import MAX_FRAMES_PER_GAME, WebAgent
from volley_ml.compare import START_JITTER, load_model_spec, vary_serve

TIERS = ("volley-easy", "volley-normal", "volley-hard", "volley-champion")
PROXIES = {"bot-weak": (BOT_WEAK, 0), "bot-strong": (BOT_STRONG, 0), "bot-strong-d12": (BOT_STRONG, 12)}
SEED = 5_900


class DelayedBot:
    """A rule bot that decides from the state `delay` frames ago."""

    def __init__(self, level: int, delay: int) -> None:
        self.level, self.history = level, deque(maxlen=delay + 1)

    def next(self, state, side: int) -> int:
        self.history.append(state.copy())
        return bot_input(self.history[0], side, self.level)


@dataclass
class Tally:
    a: str
    b: str
    games: int = 0
    a_wins: int = 0
    b_wins: int = 0
    capped: int = 0
    margin: int = 0  # sum of (a score - b score) over finished games
    points: int = 0
    frames: int = 0  # playing frames
    a_spikes: int = 0
    a_jumps: int = 0
    a_dives: int = 0
    a_move: int = 0  # frames a's player x changed
    b_spikes: int = 0
    b_jumps: int = 0
    b_dives: int = 0
    b_move: int = 0


def make(name: str, rng):
    if name in PROXIES:
        return DelayedBot(*PROXIES[name])
    m = load_model_spec(name, f"web:{name}")
    return WebAgent(m.layers, m.temperatures[0], m.reaction_delay, rng)


def play(task) -> Tally:
    a_name, b_name, games, jitter = task
    t = Tally(a_name, b_name)
    for g in games:
        side_a = g % 2
        rng_a, rng_b, rng_s = (np.random.default_rng(s) for s in np.random.SeedSequence([SEED, g]).spawn(3))
        a, b = make(a_name, rng_a), make(b_name, rng_b)
        s = init(SEED * 1000 + g)
        if jitter:
            vary_serve(s, rng_s, jitter)
        for _ in range(MAX_FRAMES_PER_GAME):
            if is_terminal(s):
                break
            ia, ib = a.next(s, side_a), b.next(s, 1 - side_a)
            before = [(p.state, p.x) for p in s.players]
            playing = s.phase == C.PHASE_PLAYING
            ev = step(s, ia, ib) if side_a == 0 else step(s, ib, ia)
            if playing:
                t.frames += 1
                for side, who in ((side_a, "a"), (1 - side_a, "b")):
                    p, (st, x) = s.players[side], before[side]
                    if st == C.PS_GROUND and p.state == C.PS_AIR:
                        setattr(t, f"{who}_jumps", getattr(t, f"{who}_jumps") + 1)
                    if st == C.PS_GROUND and p.state == C.PS_DIVE:
                        setattr(t, f"{who}_dives", getattr(t, f"{who}_dives") + 1)
                    if p.x != x:
                        setattr(t, f"{who}_move", getattr(t, f"{who}_move") + 1)
                if ev & C.EV_SPIKE and s.touch_side != -1:
                    who = "a" if s.touch_side == side_a else "b"
                    setattr(t, f"{who}_spikes", getattr(t, f"{who}_spikes") + 1)
            if ev & C.EV_SCORE:
                t.points += 1
                if jitter and not is_terminal(s):
                    vary_serve(s, rng_s, jitter)
        t.games += 1
        if not is_terminal(s):
            t.capped += 1
            continue
        sa, sb = s.score[side_a], s.score[1 - side_a]
        t.a_wins += sa > sb
        t.b_wins += sb > sa
        t.margin += sa - sb
    return t


def merge(parts: list[Tally]) -> Tally:
    out = Tally(parts[0].a, parts[0].b)
    for p in parts:
        for k, v in asdict(p).items():
            if isinstance(v, int):
                setattr(out, k, getattr(out, k) + v)
    return out


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--games", type=int, default=40, help="games per pairing")
    parser.add_argument(
        "--start-jitter",
        type=int,
        default=START_JITTER,
        help=f"centi-px each serve is varied by (default {START_JITTER}, 0: the usual serve)",
    )
    parser.add_argument("--workers", type=int)
    parser.add_argument("--out", help="write the tallies as JSON")
    args = parser.parse_args(argv)
    pairs = [(p, m) for p in PROXIES for m in TIERS] + list(zip(TIERS, TIERS[1:]))
    chunks = 8
    tasks = [(a, b, range(i, args.games, chunks), args.start_jitter) for a, b in pairs for i in range(chunks)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        parts = list(pool.map(play, tasks))
    rows = [merge(parts[i * chunks : (i + 1) * chunks]) for i in range(len(pairs))]
    print(f"{'A':<16}{'B':<17}{'A-B wins':>10}{'cap':>5}{'margin':>8}  B per point: spike jump dive move")
    for r in rows:
        done = r.games - r.capped
        pts = max(r.points, 1)
        print(
            f"{r.a:<16}{r.b:<17}{r.a_wins:>5}-{r.b_wins:<4}{r.capped:>5}{r.margin / max(done, 1):>+8.1f}"
            f"  {r.b_spikes / pts:5.2f} {r.b_jumps / pts:4.2f} {r.b_dives / pts:4.2f} {r.b_move / pts:5.0f}"
            f"  rally {r.frames / pts:4.0f}f"
        )
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump([asdict(r) for r in rows], f, indent=2)


if __name__ == "__main__":
    main()
