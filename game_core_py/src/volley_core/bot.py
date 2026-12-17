"""Rule-based opponents (Elo anchors). Port of packages/game-core-ts/src/bot.ts."""

from __future__ import annotations

from . import constants as C
from .core import Ball, GameState, div, step_ball_free
from .observe import mirror_input

BOT_WEAK = 0
BOT_STRONG = 1

_CONTACT_Y = 32000
_PREDICT_FRAMES = 120
_ATTACK_MIN_X = 24000


def _clamp(v: int, lo: int, hi: int) -> int:
    return lo if v < lo else hi if v > hi else v


def _mx(x: int, side: int) -> int:
    return x if side == 0 else C.COURT_W - x


def predict_landing_x(state: GameState, side: int) -> int:
    b = state.ball.copy()
    for _ in range(_PREDICT_FRAMES):
        step_ball_free(b)
        if b.vy > 0 and b.y >= _CONTACT_Y:
            break
    return _mx(b.x, side)


def spike_clears_net(state: GameState, side: int) -> bool:
    fwd = 1 if side == 0 else -1
    b = Ball(state.ball.x, state.ball.y, fwd * C.SPIKE_FWD_VX, C.SPIKE_FWD_VY)
    for _ in range(40):
        if step_ball_free(b) & C.EV_NET:
            return False
        if _mx(b.x, side) > C.NET_X:
            return True
    return False


def bot_input(state: GameState, side: int, level: int) -> int:
    """Returns an absolute IN_* bitmask for the bot playing `side`."""
    if state.phase != C.PHASE_PLAYING:
        return 0
    me = state.players[side]
    b = state.ball
    strong = level >= BOT_STRONG
    bx = _mx(b.x, side)
    px = _mx(me.x, side)

    target_ball = predict_landing_x(state, side) if strong else bx
    attack = strong and _ATTACK_MIN_X < target_ball < C.NET_X
    if attack:
        target = target_ball - 600
    elif target_ball < C.NET_X:
        need = div((C.NET_X + 8000 - target_ball) * C.HIT_DIST, C.HIT_MAX_VX * 62)
        offset = need if strong else div(need, 2)
        target = target_ball - _clamp(offset, 400, 4500)
    else:
        target = 15000 if strong else 20000

    inp = 0
    if me.state != C.PS_DIVE:
        if px < target - 400:
            inp |= C.IN_RIGHT
        elif px > target + 400:
            inp |= C.IN_LEFT

    if me.state == C.PS_GROUND and bx < C.NET_X and b.vy > 0:
        dist = abs(bx - px)
        lob = dist < (2500 if strong else 1500) and 18000 < b.y < (30000 if strong else 28000)
        jump_attack = attack and dist < 3000 and 10000 < b.y < 22000
        if lob or jump_attack:
            inp |= C.IN_JUMP

    if strong and me.state == C.PS_AIR and spike_clears_net(state, side):
        dx = b.x - me.x
        dy = b.y - me.y
        r = C.HIT_DIST + 800
        if dx * dx + dy * dy < r * r:
            inp = (inp & ~(C.IN_LEFT | C.IN_RIGHT)) | C.IN_SPIKE | C.IN_RIGHT

    return mirror_input(inp, side)
