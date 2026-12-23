"""Server-side replay verification: re-simulate an uploaded replay and count the result.

The browser sends only the replay (openapi.yaml `Replay`, docs/api/ai-plan.md
6-2), never a score. The server re-runs it with this core from the seed it gave
at match start and takes what this module counts as the result
(docs/api/ai-plan.md 3-4): scores, ticks and rallies.

verify_replay() checks, in this order:
1. `version` is REPLAY_VERSION, else UNSUPPORTED_VERSION;
2. `inputs` is strict base64, else INVALID_FORMAT;
3. at most MAX_REPLAY_FRAMES frames, else TOO_LONG;
4. `game_id`, `rules_version` and `seed` equal the match start record, and no
   input is left after the match has ended, else MISMATCH.

verify_ai_inputs() checks that the AI side of the replay pressed exactly what
the deployed model (volley_core.model) chooses on every tick, else MISMATCH.
The API loads the opponent of the match start record and calls it after
verify_replay(). Other checks that need more than the replay (server clock)
belong to the API. Every value here is a deterministic function of (seed,
inputs, model).
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from typing import Any

from . import constants as C
from .core import hash_state, init, is_terminal, step
from .model import Model
from .replay import GAME_ID, REPLAY_VERSION

# 30 minutes at 60 ticks per second (openapi.yaml: longer is TOO_LONG).
MAX_REPLAY_FRAMES = 30 * 60 * 60

MISMATCH = "MISMATCH"
UNSUPPORTED_VERSION = "UNSUPPORTED_VERSION"
TOO_LONG = "TOO_LONG"
INVALID_FORMAT = "INVALID_FORMAT"


class ReplayRejected(ValueError):
    """The replay cannot be accepted. `reason` is one of the module constants;
    `detail` is for server logs only (the API does not return it)."""

    def __init__(self, reason: str, detail: str) -> None:
        super().__init__(f"{reason}: {detail}")
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class Rally:
    """One rally. Ticks are 1-based frame numbers (GameState.frame after step).

    serve_tick: the first tick the ball is in play; end_tick: the tick of the
    point (None if the replay stops mid-rally); winner: side 0 (P1) or 1 (P2),
    None if unfinished; fault: the point came from a 4th touch.
    """

    serve_tick: int
    end_tick: int | None
    winner: int | None
    fault: bool


@dataclass(frozen=True)
class ReplaySummary:
    """What the server records for a verified replay, by side (0 = P1, 1 = P2)."""

    score: tuple[int, int]
    # 0 or 1 when a side reached WIN_SCORE, None otherwise (forfeit or the length cap).
    winner: int | None
    # Every tick of the replay, serve pauses included (pauses of the browser make no ticks).
    total_ticks: int
    rallies: tuple[Rally, ...]
    final_hash: int

    @property
    def completed(self) -> bool:
        return self.winner is not None


def _decode_strict(b64: Any) -> bytes:
    if not isinstance(b64, str):
        raise ReplayRejected(INVALID_FORMAT, "inputs is not a string")
    try:
        return base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError) as e:
        raise ReplayRejected(INVALID_FORMAT, f"inputs is not base64 ({e})") from None


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def verify_replay(
    replay: dict[str, Any],
    *,
    seed: int,
    rules_version: int = C.RULES_VERSION,
    game_id: str = GAME_ID,
) -> ReplaySummary:
    """Checks `replay` against the match start record (`seed`, `rules_version`,
    `game_id`) and re-simulates it. Raises ReplayRejected, never returns a
    partial result."""
    if replay.get("version") != REPLAY_VERSION or not _is_int(replay.get("version")):
        raise ReplayRejected(UNSUPPORTED_VERSION, f"replay version {replay.get('version')!r}")
    frames = _decode_strict(replay.get("inputs"))
    if len(frames) > MAX_REPLAY_FRAMES:
        raise ReplayRejected(TOO_LONG, f"{len(frames)} frames > {MAX_REPLAY_FRAMES}")
    for key, expected in (("game_id", game_id), ("rules_version", rules_version), ("seed", seed)):
        got = replay.get(key)
        if got != expected or (key != "game_id" and not _is_int(got)):
            raise ReplayRejected(MISMATCH, f"{key} {got!r} != match start {expected!r}")
    return simulate(seed, frames)


def simulate(seed: int, frames: bytes) -> ReplaySummary:
    """Re-runs `frames` from `seed` and counts the result. Input left over after
    the match has ended is a MISMATCH: the browser stops recording at the end."""
    state = init(seed)
    rallies: list[Rally] = []
    serve_tick: int | None = None
    for i, byte in enumerate(frames):
        if is_terminal(state):
            raise ReplayRejected(MISMATCH, f"{len(frames) - i} input frames after the match ended")
        playing = state.phase == C.PHASE_PLAYING
        events = step(state, byte & 0xF, (byte >> 4) & 0xF)
        if playing and serve_tick is None:
            serve_tick = state.frame
        if events & C.EV_SCORE:
            assert serve_tick is not None  # a point is only scored while playing
            scorer = state.server  # _award_point gives the serve to the scorer
            rallies.append(Rally(serve_tick, state.frame, scorer, bool(events & C.EV_FAULT)))
            serve_tick = None
    if serve_tick is not None:
        rallies.append(Rally(serve_tick, None, None, False))
    score = (state.score[0], state.score[1])
    won = 0 if score[0] >= C.WIN_SCORE else 1 if score[1] >= C.WIN_SCORE else None
    return ReplaySummary(score, won, state.frame, tuple(rallies), hash_state(state))


def verify_ai_inputs(frames: bytes, *, seed: int, model: Model, ai_side: int) -> None:
    """Re-runs `frames` from `seed` with a fresh `model.agent()` and raises
    ReplayRejected(MISMATCH) at the first tick where the `ai_side` input
    (0 = P1 low nibble, 1 = P2 high nibble) is not what the model chooses.
    Call after verify_replay() has accepted the replay, with the decoded inputs."""
    if ai_side not in (0, 1):
        raise ValueError(f"ai_side {ai_side!r} is not 0 or 1")
    shift = 4 * ai_side
    agent = model.agent()
    state = init(seed)
    for i, byte in enumerate(frames):
        if is_terminal(state):
            raise ReplayRejected(MISMATCH, f"{len(frames) - i} input frames after the match ended")
        expected = agent.next(state, ai_side)
        got = (byte >> shift) & 0xF
        if got != expected:
            raise ReplayRejected(
                MISMATCH, f"AI input at tick {i + 1} is {got:#x}, model {model.id} chooses {expected:#x}"
            )
        step(state, byte & 0xF, (byte >> 4) & 0xF)
