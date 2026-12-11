"""AI-facing view, mirrored so the observing player is always on the left.

Port of packages/game-core-ts/src/observe.ts.
"""

from __future__ import annotations

from . import constants as C
from .core import GameState, Player

OBS_SIZE = 20
NUM_ACTIONS = 9


def _mx(x: int, side: int) -> int:
    return x if side == 0 else C.COURT_W - x


def _mv(v: int, side: int) -> int:
    return v if side == 0 else -v


def _player_obs(p: Player, side: int) -> list[float]:
    return [
        _mx(p.x, side) / C.COURT_W,
        p.y / C.GROUND_Y,
        p.vy / -C.PLAYER_JUMP_VY,
        1 if p.state == C.PS_AIR else 0,
        1 if p.state == C.PS_DIVE else 0,
        p.hit_cooldown / C.HIT_COOLDOWN,
    ]


def observe(state: GameState, side: int) -> list[float]:
    b = state.ball
    return [
        _mx(b.x, side) / C.COURT_W,
        b.y / C.GROUND_Y,
        _mv(b.vx, side) / C.BALL_MAX_V,
        b.vy / C.BALL_MAX_V,
        *_player_obs(state.players[side], side),
        *_player_obs(state.players[1 - side], side),
        state.score[side] / C.WIN_SCORE,
        state.score[1 - side] / C.WIN_SCORE,
        # Touches used in the current possession (a 4th one is a fault).
        state.touch_count / C.MAX_TOUCHES if state.touch_side == side else 0,
        state.touch_count / C.MAX_TOUCHES if state.touch_side == 1 - side else 0,
    ]


def mirror_input(inp: int, side: int) -> int:
    """Converts an input chosen in the mirrored view to absolute directions."""
    if side == 0:
        return inp
    left = inp & C.IN_LEFT
    right = inp & C.IN_RIGHT
    return (
        (inp & ~(C.IN_LEFT | C.IN_RIGHT))
        | (C.IN_RIGHT if left else 0)
        | (C.IN_LEFT if right else 0)
    )


def action_to_input(action: int) -> int:
    """{stay, left, right} x {none, jump, spike}; index = move * 3 + act."""
    move, act = divmod(action, 3)
    inp = 0
    if move == 1:
        inp |= C.IN_LEFT
    if move == 2:
        inp |= C.IN_RIGHT
    if act == 1:
        inp |= C.IN_JUMP
    if act == 2:
        inp |= C.IN_SPIKE
    return inp
