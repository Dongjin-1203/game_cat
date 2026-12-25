"""Training data from the anonymous rally copy only (issue #47).

Training never reads an original replay (the stored match files with their seed,
score and match id). Its only input from play is the rally copy the API writes to
the `training_rallies` table (docs/api/back-model.md section 7, issue #45):

    sample_id, game_id, rules_version, opponent_id, period,
    server, serve_vx, inputs, winner, fault

`inputs` holds one byte per playing tick of one rally (low 4 bits P1 = user,
high 4 bits P2 = ai). Every rally starts from the serve position, so `server`,
`serve_vx` and `inputs` replay it exactly; no seed or score is needed.

    uv run volley-rallies export --database-url URL --out rallies.jsonl
    uv run volley-rallies synth --out rallies.jsonl --count 300     # synthetic copy (bots only)
    uv run volley-train --rallies rallies.jsonl ...                  # see train.py

`export` reads only the columns above, only from `training_rallies`. A
PostgreSQL URL needs a driver: `uv run --with "psycopg[binary]" volley-rallies export ...`.
The file has one JSON object per line with exactly these keys (`inputs` in
base64); `load_rallies` rejects any other key, so a file that carries a seed,
a score or a match id cannot be fed to training.

Copy creation is switched off in the API for now (#73), so the table is empty in
practice; `synth` writes a copy of the same shape from bot-vs-bot games, with no
account behind it.

How a rally becomes DQN transitions (`rally_transitions`): it is replayed from
both sides, one decision every FRAME_SKIP ticks as in env.py. The action is the
side's input on the decision's first tick, seen from that side (mirrored); the
reward is +1/-1 on the rally's last decision, which ends the transition chain
(done), since the copy does not say what came next. The two score inputs of the
observation are always 0: the copy has no score, and the deployed AIs do not
see it (#45).
"""

from __future__ import annotations

import argparse
import base64
import binascii
import json
import os
import random
import tempfile
import uuid
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from volley_core import (
    BOT_STRONG,
    BOT_WEAK,
    Ball,
    GameState,
    Player,
    bot_input,
    constants as C,
    init,
    is_terminal,
    mirror_input,
    observe,
    step,
)
from volley_core.replay import GAME_ID

from .env import FRAME_SKIP, SCORE_INPUTS

TABLE = "training_rallies"
# The columns of the copy, in the table's order. Nothing else is read or accepted.
COLUMNS = (
    "sample_id",
    "game_id",
    "rules_version",
    "opponent_id",
    "server",
    "serve_vx",
    "inputs",
    "winner",
    "fault",
    "period",
)
SIDES = ("user", "ai")  # user is P1 (side 0), ai is P2 (side 1)


@dataclass(frozen=True)
class Rally:
    sample_id: str
    game_id: str
    rules_version: int
    opponent_id: str
    server: str
    serve_vx: int
    inputs: bytes
    winner: str
    fault: bool
    period: str

    def to_json(self) -> dict[str, Any]:
        row: dict[str, Any] = {name: getattr(self, name) for name in COLUMNS}
        row["inputs"] = base64.b64encode(self.inputs).decode("ascii")
        return row


def _check(row: dict[str, Any], where: str) -> Rally:
    if set(row) != set(COLUMNS):
        extra = sorted(set(row) - set(COLUMNS))
        missing = sorted(set(COLUMNS) - set(row))
        raise ValueError(f"{where}: keys must be the {TABLE} columns (extra {extra}, missing {missing})")
    inputs = row["inputs"]
    if isinstance(inputs, str):
        try:
            inputs = base64.b64decode(inputs, validate=True)
        except (binascii.Error, ValueError) as e:
            raise ValueError(f"{where}: inputs is not base64") from e
    if isinstance(inputs, memoryview):
        inputs = inputs.tobytes()
    rally = Rally(
        sample_id=str(row["sample_id"]),
        game_id=row["game_id"],
        rules_version=row["rules_version"],
        opponent_id=row["opponent_id"],
        server=row["server"],
        serve_vx=row["serve_vx"],
        inputs=bytes(inputs),
        winner=row["winner"],
        fault=bool(row["fault"]),
        period=row["period"],
    )
    ints = (rally.rules_version, rally.serve_vx)
    if any(isinstance(v, bool) or not isinstance(v, int) for v in ints):
        raise ValueError(f"{where}: rules_version and serve_vx must be integers")
    if rally.server not in SIDES or rally.winner not in SIDES:
        raise ValueError(f"{where}: server and winner must be one of {SIDES}")
    if not isinstance(row["fault"], (bool, int)):
        raise ValueError(f"{where}: fault must be a boolean")
    if not rally.inputs:
        raise ValueError(f"{where}: empty inputs")
    return rally


def load_rallies(path: str | Path) -> list[Rally]:
    """Reads a rally copy file (one JSON object per line, see the module docstring)."""
    rallies = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"{path}:{n}: not a JSON object")
            rallies.append(_check(row, f"{path}:{n}"))
    return rallies


def write_rallies(rallies: Iterable[Rally], out: str | Path) -> int:
    """Writes the file in one step (a temporary file, then a rename). Returns the row count."""
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    fd, tmp = tempfile.mkstemp(dir=out.parent, prefix=out.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            for rally in rallies:
                f.write(json.dumps(rally.to_json(), ensure_ascii=False) + "\n")
                count += 1
        os.replace(tmp, out)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return count


def read_table(database_url: str, game_id: str = GAME_ID) -> list[Rally]:
    """All rows of `training_rallies` for `game_id`, in sample_id order (random, not insertion order)."""
    from sqlalchemy import create_engine, text

    query = text(f"SELECT {', '.join(COLUMNS)} FROM {TABLE} WHERE game_id = :game_id ORDER BY sample_id")
    engine = create_engine(database_url)
    try:
        with engine.connect() as conn:
            rows = conn.execute(query, {"game_id": game_id}).mappings().all()
    finally:
        engine.dispose()
    return [_check(dict(row), f"{TABLE} row {n}") for n, row in enumerate(rows, 1)]


def export_rallies(database_url: str, out: str | Path, game_id: str = GAME_ID) -> int:
    """The training export: `training_rallies` to a rally copy file. Returns the row count."""
    return write_rallies(read_table(database_url, game_id), out)


def _start(server: int, serve_vx: int) -> GameState:
    """The state on a rally's first playing tick: both players and the ball at the serve position."""
    s = init(0)
    s.phase = C.PHASE_PLAYING
    s.timer = 0
    s.server = server
    s.touch_side = -1
    s.touch_count = 0
    s.players = [Player(0), Player(1)]
    s.ball = Ball(C.START_X[server], C.BALL_SERVE_Y, serve_vx, 0)
    return s


def _side_input(byte: int, side: int) -> int:
    return byte & 0xF if side == 0 else byte >> 4


def input_to_action(inp: int) -> int:
    """Inverse of volley_core.action_to_input for an input seen from the player's own side.

    Left and right together cancel out (the core moves by right - left). Jump and
    spike together count as spike: the action space has one of the two.
    """
    dx = (1 if inp & C.IN_RIGHT else 0) - (1 if inp & C.IN_LEFT else 0)
    move = {0: 0, -1: 1, 1: 2}[dx]
    act = 2 if inp & C.IN_SPIKE else 1 if inp & C.IN_JUMP else 0
    return move * 3 + act


def _obs(state: GameState, side: int) -> np.ndarray:
    obs = np.asarray(observe(state, side), dtype=np.float32)
    obs[list(SCORE_INPUTS)] = 0.0
    return obs


@dataclass(frozen=True)
class Transitions:
    obs: np.ndarray  # (n, OBS_SIZE) float32
    actions: np.ndarray  # (n,) int64
    rewards: np.ndarray  # (n,) float32
    next_obs: np.ndarray  # (n, OBS_SIZE) float32
    dones: np.ndarray  # (n,) float32

    def __len__(self) -> int:
        return len(self.actions)


def check_rally(rally: Rally) -> None:
    """Replays the rally; it must be of this game and rules, end with its last tick, and match its winner and fault."""
    if rally.game_id != GAME_ID:
        raise ValueError(f"{rally.sample_id}: game_id {rally.game_id!r}, expected {GAME_ID!r}")
    if rally.rules_version != C.RULES_VERSION:
        raise ValueError(f"{rally.sample_id}: rules_version {rally.rules_version}, the core is {C.RULES_VERSION}")
    s = _start(SIDES.index(rally.server), rally.serve_vx)
    last = len(rally.inputs) - 1
    for tick, byte in enumerate(rally.inputs):
        events = step(s, byte & 0xF, byte >> 4)
        if events & C.EV_SCORE:
            if tick != last:
                raise ValueError(f"{rally.sample_id}: point at tick {tick} before the last input ({last})")
            if SIDES[s.server] != rally.winner or bool(events & C.EV_FAULT) != rally.fault:
                raise ValueError(f"{rally.sample_id}: winner or fault does not match the replay")
            return
    raise ValueError(f"{rally.sample_id}: no point at the end of the inputs")


def rally_transitions(rally: Rally, side: int, frame_skip: int = FRAME_SKIP) -> Transitions:
    """The rally as transitions of the player on `side`, one per decision (see the module docstring)."""
    check_rally(rally)
    s = _start(SIDES.index(rally.server), rally.serve_vx)
    me_won = SIDES.index(rally.winner) == side
    obs, actions, rewards, next_obs, dones = [], [], [], [], []
    for begin in range(0, len(rally.inputs), frame_skip):
        chunk = rally.inputs[begin : begin + frame_skip]
        obs.append(_obs(s, side))
        actions.append(input_to_action(mirror_input(_side_input(chunk[0], side), side)))
        point = False
        for byte in chunk:
            if step(s, byte & 0xF, byte >> 4) & C.EV_SCORE:
                point = True
                break
        next_obs.append(_obs(s, side))
        rewards.append((1.0 if me_won else -1.0) if point else 0.0)
        dones.append(1.0 if point else 0.0)
    return Transitions(
        np.stack(obs),
        np.asarray(actions, dtype=np.int64),
        np.asarray(rewards, dtype=np.float32),
        np.stack(next_obs),
        np.asarray(dones, dtype=np.float32),
    )


def transitions(rallies: Sequence[Rally], frame_skip: int = FRAME_SKIP) -> Transitions:
    """Every rally from both sides."""
    parts = [rally_transitions(r, side, frame_skip) for r in rallies for side in (0, 1)]
    if not parts:
        raise ValueError("no rallies")
    return Transitions(*(np.concatenate([getattr(p, f) for p in parts]) for f in Transitions.__dataclass_fields__))


def prefill(buffer: Any, data: Transitions) -> int:
    """Adds the transitions to an SB3 replay buffer, one full row of `buffer.n_envs` at a time.

    Returns how many were added; the last len(data) % n_envs do not fill a row and are left out.
    """
    n = buffer.n_envs
    rows = len(data) // n
    for r in range(rows):
        i = slice(r * n, (r + 1) * n)
        buffer.add(
            data.obs[i],
            data.next_obs[i],
            data.actions[i].reshape(n, 1),
            data.rewards[i],
            data.dones[i],
            [{} for _ in range(n)],
        )
    return rows * n


def blind_score_inputs(net: Any) -> None:
    """Sets the first layer's weights for the two score inputs to 0.

    Trained on observations whose score inputs are always 0 (score_blind env and
    rally transitions), these weights get no gradient, so they stay 0 through
    training and the exported network does not read the score (as #45 requires).
    """
    import torch

    first = next(m for m in net.modules() if isinstance(m, torch.nn.Linear))
    with torch.no_grad():
        first.weight[:, list(SCORE_INPUTS)] = 0.0


def _synthetic_rallies(seed: int) -> Iterator[tuple[int, int, bytes, int, bool]]:
    """(server, serve_vx, inputs, winner, fault) of every rally of one bot-vs-bot game."""
    rng = random.Random(seed)
    levels = (rng.choice((BOT_WEAK, BOT_STRONG)), rng.choice((BOT_WEAK, BOT_STRONG)))
    s = init(rng.getrandbits(32))
    begin_server = begin_vx = 0
    inputs = bytearray()
    while not is_terminal(s) and s.frame < 60 * 60 * 30:
        if s.phase != C.PHASE_PLAYING:
            step(s, 0, 0)
            continue
        if not inputs:
            begin_server, begin_vx = s.server, s.ball.vx
        p1, p2 = bot_input(s, 0, levels[0]), bot_input(s, 1, levels[1])
        inputs.append(p1 | p2 << 4)
        events = step(s, p1, p2)
        if events & C.EV_SCORE:
            yield begin_server, begin_vx, bytes(inputs), s.server, bool(events & C.EV_FAULT)
            inputs = bytearray()


def synthetic_rallies(
    count: int, seed: int = 0, opponent_id: str = "volley-normal", period: str = "2026-12"
) -> list[Rally]:
    """`count` rallies cut from bot-vs-bot games, shaped like the copy. No player or account is involved."""
    rng = random.Random(seed)
    out: list[Rally] = []
    game = 0
    while len(out) < count:
        for server, vx, inputs, winner, fault in _synthetic_rallies(seed * 1_000_003 + game):
            out.append(
                Rally(
                    sample_id=str(uuid.UUID(int=rng.getrandbits(128), version=4)),
                    game_id=GAME_ID,
                    rules_version=C.RULES_VERSION,
                    opponent_id=opponent_id,
                    server=SIDES[server],
                    serve_vx=vx,
                    inputs=inputs,
                    winner=SIDES[winner],
                    fault=fault,
                    period=period,
                )
            )
            if len(out) == count:
                break
        game += 1
    # As in the table: no order left from the games they came from.
    rng.shuffle(out)
    return out


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Training data from the anonymous rally copy (training_rallies)")
    sub = parser.add_subparsers(dest="command", required=True)
    export = sub.add_parser("export", help=f"write {TABLE} to a rally copy file")
    export.add_argument(
        "--database-url",
        default=os.environ.get("TRAINING_DATABASE_URL"),
        help="SQLAlchemy URL (default: $TRAINING_DATABASE_URL)",
    )
    export.add_argument("--out", required=True)
    export.add_argument("--game-id", default=GAME_ID)
    synth = sub.add_parser("synth", help="write a synthetic rally copy from bot-vs-bot games")
    synth.add_argument("--out", required=True)
    synth.add_argument("--count", type=int, default=300)
    synth.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    if args.command == "export":
        if not args.database_url:
            parser.error("--database-url or TRAINING_DATABASE_URL is required")
        n = export_rallies(args.database_url, args.out, args.game_id)
    else:
        if args.count <= 0:
            parser.error("--count must be positive")
        n = write_rallies(synthetic_rallies(args.count, args.seed), args.out)
    # Counts only: no row content in the log.
    print(f"{args.command}: wrote {n} rallies")


if __name__ == "__main__":
    main()
