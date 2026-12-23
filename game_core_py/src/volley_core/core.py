"""Deterministic Volley Cat rules.

Line-by-line port of packages/game-core-ts/src/core.ts. Integer-only arithmetic,
so both implementations produce identical states (see tests/test_golden.py).
"""

from __future__ import annotations

import math

from . import constants as C

MASK32 = 0xFFFFFFFF


def div(a: int, b: int) -> int:
    """Integer division truncating toward zero (same as JS Math.trunc(a / b))."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def _clamp(v: int, lo: int, hi: int) -> int:
    return lo if v < lo else hi if v > hi else v


def rng_next(s: int) -> int:
    """LCG step; returns the next uint32 state."""
    return (s * 1664525 + 1013904223) & MASK32


class Ball:
    __slots__ = ("x", "y", "vx", "vy")

    def __init__(self, x: int = 0, y: int = 0, vx: int = 0, vy: int = 0) -> None:
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy

    def copy(self) -> Ball:
        return Ball(self.x, self.y, self.vx, self.vy)


class Player:
    __slots__ = ("x", "y", "vy", "state", "dive_dir", "dive_timer", "hit_cooldown")

    def __init__(self, side: int) -> None:
        self.x = C.START_X[side]
        self.y = C.PLAYER_GROUND_Y
        self.vy = 0
        self.state = C.PS_GROUND
        self.dive_dir = 0
        self.dive_timer = 0
        self.hit_cooldown = 0

    def copy(self) -> Player:
        p = Player.__new__(Player)
        for k in Player.__slots__:
            setattr(p, k, getattr(self, k))
        return p


class GameState:
    __slots__ = (
        "frame",
        "phase",
        "timer",
        "score",
        "server",
        "touch_side",
        "touch_count",
        "rng",
        "ball",
        "players",
    )

    frame: int
    phase: int
    timer: int
    score: list[int]
    server: int
    touch_side: int
    touch_count: int
    rng: int
    ball: Ball
    players: list[Player]

    def copy(self) -> GameState:
        s = GameState.__new__(GameState)
        s.frame = self.frame
        s.phase = self.phase
        s.timer = self.timer
        s.score = list(self.score)
        s.server = self.server
        s.touch_side = self.touch_side
        s.touch_count = self.touch_count
        s.rng = self.rng
        s.ball = self.ball.copy()
        s.players = [self.players[0].copy(), self.players[1].copy()]
        return s


def _rand_int(state: GameState, lo: int, hi: int) -> int:
    state.rng = rng_next(state.rng)
    return lo + ((state.rng >> 16) % (hi - lo + 1))


def _reset_rally(state: GameState) -> None:
    state.touch_side = -1
    state.touch_count = 0
    state.players = [Player(0), Player(1)]
    state.ball = Ball(
        C.START_X[state.server],
        C.BALL_SERVE_Y,
        _rand_int(state, -C.BALL_SERVE_VX_RANGE, C.BALL_SERVE_VX_RANGE),
        0,
    )


def init(seed: int) -> GameState:
    s = GameState.__new__(GameState)
    s.frame = 0
    s.phase = C.PHASE_PAUSE
    s.timer = C.POINT_PAUSE_FRAMES
    s.score = [0, 0]
    s.server = 0
    s.touch_side = -1
    s.touch_count = 0
    s.rng = seed & MASK32
    s.ball = Ball()
    s.players = [Player(0), Player(1)]
    _reset_rally(s)
    return s


def _min_x(side: int) -> int:
    return C.PLAYER_R if side == 0 else C.NET_X + C.NET_HALF_W + C.PLAYER_R


def _max_x(side: int) -> int:
    return C.NET_X - C.NET_HALF_W - C.PLAYER_R if side == 0 else C.COURT_W - C.PLAYER_R


def _step_player(p: Player, side: int, inp: int) -> int:
    events = 0
    if p.hit_cooldown > 0:
        p.hit_cooldown -= 1
    dx = (1 if inp & C.IN_RIGHT else 0) - (1 if inp & C.IN_LEFT else 0)

    if p.state == C.PS_DIVE:
        if p.dive_timer > C.DIVE_RECOVER_FRAMES:
            p.x += p.dive_dir * C.DIVE_SPEED
        p.dive_timer -= 1
        if p.dive_timer <= 0:
            p.state = C.PS_GROUND
            p.dive_dir = 0
            p.dive_timer = 0
    elif p.state == C.PS_GROUND:
        if inp & C.IN_SPIKE and dx != 0:
            p.state = C.PS_DIVE
            p.dive_dir = dx
            p.dive_timer = C.DIVE_MOVE_FRAMES + C.DIVE_RECOVER_FRAMES
            events |= C.EV_DIVE
        else:
            if inp & C.IN_JUMP:
                p.state = C.PS_AIR
                p.vy = C.PLAYER_JUMP_VY
                events |= C.EV_JUMP
            p.x += dx * C.PLAYER_SPEED
    else:  # PS_AIR
        p.x += dx * C.PLAYER_SPEED
        p.vy += C.PLAYER_GRAVITY
        p.y += p.vy
        if p.y >= C.PLAYER_GROUND_Y:
            p.y = C.PLAYER_GROUND_Y
            p.vy = 0
            p.state = C.PS_GROUND
    p.x = _clamp(p.x, _min_x(side), _max_x(side))
    return events


def step_ball_free(b: Ball) -> int:
    """Moves the ball one frame (gravity, walls, net), ignoring players."""
    events = 0
    b.vy = _clamp(b.vy + C.BALL_GRAVITY, -C.BALL_MAX_V, C.BALL_MAX_V)
    b.x += b.vx
    b.y += b.vy

    if b.x < C.BALL_R:
        b.x = C.BALL_R
        b.vx = abs(b.vx)
        events |= C.EV_WALL
    elif b.x > C.COURT_W - C.BALL_R:
        b.x = C.COURT_W - C.BALL_R
        b.vx = -abs(b.vx)
        events |= C.EV_WALL

    near_net = abs(b.x - C.NET_X) < C.BALL_R + C.NET_HALF_W
    if near_net and b.y + C.BALL_R > C.NET_TOP:
        if b.y < C.NET_TOP:
            b.y = C.NET_TOP - C.BALL_R
            b.vy = -div(abs(b.vy) * C.NET_BOUNCE_NUM, C.NET_BOUNCE_DEN)
        elif b.x < C.NET_X:
            b.x = C.NET_X - C.NET_HALF_W - C.BALL_R
            b.vx = -abs(b.vx)
        else:
            b.x = C.NET_X + C.NET_HALF_W + C.BALL_R
            b.vx = abs(b.vx)
        events |= C.EV_NET
    return events


def _push_out(b: Ball, p: Player, dx: int, dy: int) -> None:
    """Moves the ball to the edge of the player's hit circle, above the ground."""
    dist = math.isqrt(dx * dx + dy * dy)
    if dist == 0:
        dx, dy, dist = 0, -1, 1
    b.x = _clamp(p.x + div(dx * C.HIT_DIST, dist), C.BALL_R, C.COURT_W - C.BALL_R)
    b.y = p.y + div(dy * C.HIT_DIST, dist)
    if b.y + C.BALL_R >= C.GROUND_Y:
        b.y = C.GROUND_Y - C.BALL_R - 1


def _collide_player(b: Ball, p: Player, side: int, inp: int) -> int:
    dx = b.x - p.x
    dy = b.y - p.y
    if dx * dx + dy * dy > C.HIT_DIST * C.HIT_DIST:
        return 0
    if p.hit_cooldown > 0:
        # A ball coming down onto the player must not pass through it.
        approaching = dx * b.vx + dy * (b.vy - p.vy) < 0
        if not (approaching and dy < 0):
            return 0

    p.hit_cooldown = C.HIT_COOLDOWN
    _push_out(b, p, dx, dy)
    fwd = 1 if side == 0 else -1
    if p.state == C.PS_AIR and inp & C.IN_SPIKE:
        fwd_held = inp & (C.IN_RIGHT if side == 0 else C.IN_LEFT)
        back_held = inp & (C.IN_LEFT if side == 0 else C.IN_RIGHT)
        if fwd_held and not back_held:
            b.vx = fwd * C.SPIKE_FWD_VX
            b.vy = C.SPIKE_FWD_VY
        elif back_held and not fwd_held:
            b.vx = fwd * C.SPIKE_BACK_VX
            b.vy = C.SPIKE_BACK_VY
        else:
            b.vx = fwd * C.SPIKE_NEUTRAL_VX
            b.vy = C.SPIKE_NEUTRAL_VY
        return C.EV_HIT | C.EV_SPIKE
    b.vx = div(dx * C.HIT_MAX_VX, C.HIT_DIST)
    b.vy = C.HIT_VY
    return C.EV_HIT


def _award_point(state: GameState, scorer: int) -> None:
    state.score[scorer] += 1
    state.server = scorer
    if state.score[scorer] >= C.WIN_SCORE:
        state.phase = C.PHASE_OVER
    else:
        state.phase = C.PHASE_PAUSE
        state.timer = C.POINT_PAUSE_FRAMES
        _reset_rally(state)


def step(state: GameState, input0: int, input1: int) -> int:
    """Advances one frame. Mutates `state` and returns EV_* flags."""
    if state.phase == C.PHASE_OVER:
        return 0
    state.frame += 1

    if state.phase == C.PHASE_PAUSE:
        state.timer -= 1
        if state.timer <= 0:
            state.phase = C.PHASE_PLAYING
            state.timer = 0
        return 0

    inputs = (input0, input1)
    events = 0
    events |= _step_player(state.players[0], 0, input0)
    events |= _step_player(state.players[1], 1, input1)

    b = state.ball
    events |= step_ball_free(b)

    ball_side = 0 if b.x < C.NET_X else 1
    if state.touch_side != -1 and ball_side != state.touch_side:
        state.touch_side = -1
        state.touch_count = 0

    for side in (0, 1):
        hit = _collide_player(b, state.players[side], side, inputs[side])
        if hit == 0:
            continue
        events |= hit
        if state.touch_side == side:
            state.touch_count += 1
        else:
            state.touch_side = side
            state.touch_count = 1
        if state.touch_count > C.MAX_TOUCHES:
            _award_point(state, 1 - side)
            return events | C.EV_SCORE | C.EV_FAULT
    b.vx = _clamp(b.vx, -C.BALL_MAX_V, C.BALL_MAX_V)
    b.vy = _clamp(b.vy, -C.BALL_MAX_V, C.BALL_MAX_V)

    if b.y + C.BALL_R >= C.GROUND_Y:
        b.y = C.GROUND_Y - C.BALL_R
        _award_point(state, 1 if b.x < C.NET_X else 0)
        events |= C.EV_SCORE
    return events


def is_terminal(state: GameState) -> bool:
    return state.phase == C.PHASE_OVER


def winner(state: GameState) -> int:
    if not is_terminal(state):
        return -1
    return 0 if state.score[0] > state.score[1] else 1


def to_array(state: GameState) -> list[int]:
    out = [
        state.frame,
        state.phase,
        state.timer,
        state.score[0],
        state.score[1],
        state.server,
        state.touch_side,
        state.touch_count,
        state.rng,
        state.ball.x,
        state.ball.y,
        state.ball.vx,
        state.ball.vy,
    ]
    for p in state.players:
        out += [p.x, p.y, p.vy, p.state, p.dive_dir, p.dive_timer, p.hit_cooldown]
    return out


def hash_state(state: GameState) -> int:
    """FNV-1a 32-bit over the little-endian bytes of to_array(state)."""
    h = 0x811C9DC5
    for v in to_array(state):
        u = v & MASK32
        for i in range(4):
            h ^= (u >> (8 * i)) & 0xFF
            h = (h * 16777619) & MASK32
    return h
