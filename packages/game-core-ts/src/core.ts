// Deterministic Volley Cat rules. Integer-only arithmetic so the TS and Python
// implementations produce bit-identical states (checked by golden replays).
import * as C from "./constants.ts";

export interface Ball {
  x: number;
  y: number;
  vx: number;
  vy: number;
}

export interface Player {
  x: number;
  y: number;
  vy: number;
  state: number; // PS_*
  diveDir: number; // -1 | 0 | 1
  diveTimer: number;
  hitCooldown: number;
}

export interface GameState {
  frame: number;
  phase: number; // PHASE_*
  timer: number;
  score: [number, number];
  server: number; // 0 | 1
  touchSide: number; // side that touched the ball last in this rally, -1 if none
  touchCount: number; // consecutive touches by touchSide
  rng: number; // uint32
  ball: Ball;
  players: [Player, Player];
}

/** Integer division truncating toward zero (same as Python volley_core.div). */
export function div(a: number, b: number): number {
  return Math.trunc(a / b) + 0; // + 0 turns -0 into 0
}

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

/** LCG step; returns the next uint32 state. */
export function rngNext(s: number): number {
  return (Math.imul(s, 1664525) + 1013904223) >>> 0;
}

/** Draws an int in [lo, hi] and advances state.rng. */
function randInt(state: GameState, lo: number, hi: number): number {
  state.rng = rngNext(state.rng);
  return lo + ((state.rng >>> 16) % (hi - lo + 1));
}

function newPlayer(side: number): Player {
  return {
    x: C.START_X[side],
    y: C.PLAYER_GROUND_Y,
    vy: 0,
    state: C.PS_GROUND,
    diveDir: 0,
    diveTimer: 0,
    hitCooldown: 0,
  };
}

function resetRally(state: GameState): void {
  state.touchSide = -1;
  state.touchCount = 0;
  state.players = [newPlayer(0), newPlayer(1)];
  state.ball = {
    x: C.START_X[state.server],
    y: C.BALL_SERVE_Y,
    vx: randInt(state, -C.BALL_SERVE_VX_RANGE, C.BALL_SERVE_VX_RANGE),
    vy: 0,
  };
}

export function init(seed: number): GameState {
  const state: GameState = {
    frame: 0,
    phase: C.PHASE_PAUSE,
    timer: C.POINT_PAUSE_FRAMES,
    score: [0, 0],
    server: 0,
    touchSide: -1,
    touchCount: 0,
    rng: seed >>> 0,
    ball: { x: 0, y: 0, vx: 0, vy: 0 },
    players: [newPlayer(0), newPlayer(1)],
  };
  resetRally(state);
  return state;
}

export function clone(state: GameState): GameState {
  return {
    ...state,
    score: [state.score[0], state.score[1]],
    ball: { ...state.ball },
    players: [{ ...state.players[0] }, { ...state.players[1] }],
  };
}

function minX(side: number): number {
  return side === 0 ? C.PLAYER_R : C.NET_X + C.NET_HALF_W + C.PLAYER_R;
}

function maxX(side: number): number {
  return side === 0 ? C.NET_X - C.NET_HALF_W - C.PLAYER_R : C.COURT_W - C.PLAYER_R;
}

function stepPlayer(p: Player, side: number, input: number): number {
  let events = 0;
  if (p.hitCooldown > 0) p.hitCooldown -= 1;
  const dx = (input & C.IN_RIGHT ? 1 : 0) - (input & C.IN_LEFT ? 1 : 0);

  if (p.state === C.PS_DIVE) {
    if (p.diveTimer > C.DIVE_RECOVER_FRAMES) p.x += p.diveDir * C.DIVE_SPEED;
    p.diveTimer -= 1;
    if (p.diveTimer <= 0) {
      p.state = C.PS_GROUND;
      p.diveDir = 0;
      p.diveTimer = 0;
    }
  } else if (p.state === C.PS_GROUND) {
    if (input & C.IN_SPIKE && dx !== 0) {
      p.state = C.PS_DIVE;
      p.diveDir = dx;
      p.diveTimer = C.DIVE_MOVE_FRAMES + C.DIVE_RECOVER_FRAMES;
      events |= C.EV_DIVE;
    } else {
      if (input & C.IN_JUMP) {
        p.state = C.PS_AIR;
        p.vy = C.PLAYER_JUMP_VY;
        events |= C.EV_JUMP;
      }
      p.x += dx * C.PLAYER_SPEED;
    }
  } else {
    // PS_AIR
    p.x += dx * C.PLAYER_SPEED;
    p.vy += C.PLAYER_GRAVITY;
    p.y += p.vy;
    if (p.y >= C.PLAYER_GROUND_Y) {
      p.y = C.PLAYER_GROUND_Y;
      p.vy = 0;
      p.state = C.PS_GROUND;
    }
  }
  p.x = clamp(p.x, minX(side), maxX(side));
  return events;
}

/**
 * Moves the ball one frame with gravity, walls and the net, ignoring players.
 * Shared by step() and the rule bot's landing prediction.
 */
export function stepBallFree(b: Ball): number {
  let events = 0;
  b.vy = clamp(b.vy + C.BALL_GRAVITY, -C.BALL_MAX_V, C.BALL_MAX_V);
  b.x += b.vx;
  b.y += b.vy;

  if (b.x < C.BALL_R) {
    b.x = C.BALL_R;
    b.vx = Math.abs(b.vx);
    events |= C.EV_WALL;
  } else if (b.x > C.COURT_W - C.BALL_R) {
    b.x = C.COURT_W - C.BALL_R;
    b.vx = -Math.abs(b.vx);
    events |= C.EV_WALL;
  }

  const nearNet = Math.abs(b.x - C.NET_X) < C.BALL_R + C.NET_HALF_W;
  if (nearNet && b.y + C.BALL_R > C.NET_TOP) {
    if (b.y < C.NET_TOP) {
      b.y = C.NET_TOP - C.BALL_R;
      b.vy = -div(Math.abs(b.vy) * C.NET_BOUNCE_NUM, C.NET_BOUNCE_DEN);
    } else if (b.x < C.NET_X) {
      b.x = C.NET_X - C.NET_HALF_W - C.BALL_R;
      b.vx = -Math.abs(b.vx);
    } else {
      b.x = C.NET_X + C.NET_HALF_W + C.BALL_R;
      b.vx = Math.abs(b.vx);
    }
    events |= C.EV_NET;
  }
  return events;
}

/** Exact integer square root (floor), same as Python math.isqrt. */
export function isqrt(n: number): number {
  let r = Math.floor(Math.sqrt(n));
  while (r * r > n) r -= 1;
  while ((r + 1) * (r + 1) <= n) r += 1;
  return r;
}

/** Moves the ball to the edge of the player's hit circle and keeps it above the ground. */
function pushOut(b: Ball, p: Player, dx: number, dy: number): void {
  let dist = isqrt(dx * dx + dy * dy);
  if (dist === 0) {
    dx = 0;
    dy = -1;
    dist = 1;
  }
  b.x = clamp(p.x + div(dx * C.HIT_DIST, dist), C.BALL_R, C.COURT_W - C.BALL_R);
  b.y = p.y + div(dy * C.HIT_DIST, dist);
  if (b.y + C.BALL_R >= C.GROUND_Y) b.y = C.GROUND_Y - C.BALL_R - 1;
}

function collidePlayer(b: Ball, p: Player, side: number, input: number): number {
  const dx = b.x - p.x;
  const dy = b.y - p.y;
  if (dx * dx + dy * dy > C.HIT_DIST * C.HIT_DIST) return 0;
  if (p.hitCooldown > 0) {
    // The cooldown stops a ball that was just hit from being hit again, but a
    // ball coming down onto the player must not pass through it.
    const approaching = dx * b.vx + dy * (b.vy - p.vy) < 0;
    if (!(approaching && dy < 0)) return 0;
  }

  p.hitCooldown = C.HIT_COOLDOWN;
  pushOut(b, p, dx, dy);
  const fwd = side === 0 ? 1 : -1;
  if (p.state === C.PS_AIR && input & C.IN_SPIKE) {
    const fwdHeld = input & (side === 0 ? C.IN_RIGHT : C.IN_LEFT);
    const backHeld = input & (side === 0 ? C.IN_LEFT : C.IN_RIGHT);
    if (fwdHeld && !backHeld) {
      b.vx = fwd * C.SPIKE_FWD_VX;
      b.vy = C.SPIKE_FWD_VY;
    } else if (backHeld && !fwdHeld) {
      b.vx = fwd * C.SPIKE_BACK_VX;
      b.vy = C.SPIKE_BACK_VY;
    } else {
      b.vx = fwd * C.SPIKE_NEUTRAL_VX;
      b.vy = C.SPIKE_NEUTRAL_VY;
    }
    return C.EV_HIT | C.EV_SPIKE;
  }
  b.vx = div(dx * C.HIT_MAX_VX, C.HIT_DIST);
  b.vy = C.HIT_VY;
  return C.EV_HIT;
}

/**
 * Advances the game by one frame. Mutates `state` and returns EV_* flags.
 * Inputs are IN_* bitmasks in absolute screen directions.
 */
export function step(state: GameState, input0: number, input1: number): number {
  if (state.phase === C.PHASE_OVER) return 0;
  state.frame += 1;

  if (state.phase === C.PHASE_PAUSE) {
    state.timer -= 1;
    if (state.timer <= 0) {
      state.phase = C.PHASE_PLAYING;
      state.timer = 0;
    }
    return 0;
  }

  const inputs = [input0, input1];
  let events = 0;
  events |= stepPlayer(state.players[0], 0, input0);
  events |= stepPlayer(state.players[1], 1, input1);

  const b = state.ball;
  events |= stepBallFree(b);

  // Ball crossing to the other half clears the touch count.
  const ballSide = b.x < C.NET_X ? 0 : 1;
  if (state.touchSide !== -1 && ballSide !== state.touchSide) {
    state.touchSide = -1;
    state.touchCount = 0;
  }

  for (let side = 0; side < 2; side++) {
    const hit = collidePlayer(b, state.players[side], side, inputs[side]);
    if (hit === 0) continue;
    events |= hit;
    if (state.touchSide === side) {
      state.touchCount += 1;
    } else {
      state.touchSide = side;
      state.touchCount = 1;
    }
    if (state.touchCount > C.MAX_TOUCHES) {
      awardPoint(state, 1 - side);
      return events | C.EV_SCORE | C.EV_FAULT;
    }
  }
  b.vx = clamp(b.vx, -C.BALL_MAX_V, C.BALL_MAX_V);
  b.vy = clamp(b.vy, -C.BALL_MAX_V, C.BALL_MAX_V);

  if (b.y + C.BALL_R >= C.GROUND_Y) {
    b.y = C.GROUND_Y - C.BALL_R;
    awardPoint(state, b.x < C.NET_X ? 1 : 0);
    events |= C.EV_SCORE;
  }
  return events;
}

function awardPoint(state: GameState, scorer: number): void {
  state.score[scorer] += 1;
  state.server = scorer;
  if (state.score[scorer] >= C.WIN_SCORE) {
    state.phase = C.PHASE_OVER;
  } else {
    state.phase = C.PHASE_PAUSE;
    state.timer = C.POINT_PAUSE_FRAMES;
    resetRally(state);
  }
}

export function isTerminal(state: GameState): boolean {
  return state.phase === C.PHASE_OVER;
}

export function winner(state: GameState): number {
  if (!isTerminal(state)) return -1;
  return state.score[0] > state.score[1] ? 0 : 1;
}

/** Canonical integer serialization, used for hashing and cross-language checks. */
export function toArray(state: GameState): number[] {
  const out = [
    state.frame,
    state.phase,
    state.timer,
    state.score[0],
    state.score[1],
    state.server,
    state.touchSide,
    state.touchCount,
    state.rng,
    state.ball.x,
    state.ball.y,
    state.ball.vx,
    state.ball.vy,
  ];
  for (const p of state.players) {
    out.push(p.x, p.y, p.vy, p.state, p.diveDir, p.diveTimer, p.hitCooldown);
  }
  return out;
}

/** FNV-1a 32-bit over the little-endian bytes of toArray(state). */
export function hashState(state: GameState): number {
  let h = 0x811c9dc5;
  for (const v of toArray(state)) {
    const u = v >>> 0;
    for (let i = 0; i < 4; i++) {
      h ^= (u >>> (8 * i)) & 0xff;
      h = Math.imul(h, 16777619) >>> 0;
    }
  }
  return h >>> 0;
}
