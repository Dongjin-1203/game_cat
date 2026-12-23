// Rule-based opponents. Deterministic (integer-only) so they behave the same
// in TS and Python; they serve as fixed Elo anchors for model evaluation.
import * as C from "./constants.ts";
import { div, stepBallFree, type GameState } from "./core.ts";
import { mirrorInput } from "./observe.ts";

export const BOT_WEAK = 0;
export const BOT_STRONG = 1;

const CONTACT_Y = 32000;
const PREDICT_FRAMES = 120;
const ATTACK_MIN_X = 24000;

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

function mx(x: number, side: number): number {
  return side === 0 ? x : C.COURT_W - x;
}

/** Ball x (mirrored to `side`) when it next falls to contact height. */
export function predictLandingX(state: GameState, side: number): number {
  const b = { ...state.ball };
  for (let i = 0; i < PREDICT_FRAMES; i++) {
    stepBallFree(b);
    if (b.vy > 0 && b.y >= CONTACT_Y) break;
  }
  return mx(b.x, side);
}

/** True if a forward spike from the ball's current position clears the net. */
export function spikeClearsNet(state: GameState, side: number): boolean {
  const fwd = side === 0 ? 1 : -1;
  const b = { x: state.ball.x, y: state.ball.y, vx: fwd * C.SPIKE_FWD_VX, vy: C.SPIKE_FWD_VY };
  for (let i = 0; i < 40; i++) {
    if (stepBallFree(b) & C.EV_NET) return false;
    if (mx(b.x, side) > C.NET_X) return true;
  }
  return false;
}

/** Returns an absolute IN_* bitmask for the bot playing `side`. */
export function botInput(state: GameState, side: number, level: number): number {
  if (state.phase !== C.PHASE_PLAYING) return 0;
  const me = state.players[side];
  const b = state.ball;
  const strong = level >= BOT_STRONG;
  const bx = mx(b.x, side);
  const px = mx(me.x, side);

  const targetBall = strong ? predictLandingX(state, side) : bx;
  // Strong bots attack balls that come down near the net instead of lobbing them.
  const attack = strong && targetBall > ATTACK_MIN_X && targetBall < C.NET_X;
  let target: number;
  if (attack) {
    target = targetBall - 600;
  } else if (targetBall < C.NET_X) {
    // Stand behind the ball so the hit sends it forward; farther from the net
    // needs a harder (more off-centre) hit. Weak bots under-hit.
    const need = div((C.NET_X + 8000 - targetBall) * C.HIT_DIST, C.HIT_MAX_VX * 62);
    const offset = strong ? need : div(need, 2);
    target = targetBall - clamp(offset, 400, 4500);
  } else {
    target = strong ? 15000 : 20000;
  }

  let input = 0;
  if (me.state !== C.PS_DIVE) {
    if (px < target - 400) input |= C.IN_RIGHT;
    else if (px > target + 400) input |= C.IN_LEFT;
  }

  if (me.state === C.PS_GROUND && bx < C.NET_X && b.vy > 0) {
    const dist = Math.abs(bx - px);
    const lob = dist < (strong ? 2500 : 1500) && b.y > 18000 && b.y < (strong ? 30000 : 28000);
    const jumpAttack = attack && dist < 3000 && b.y > 10000 && b.y < 22000;
    if (lob || jumpAttack) input |= C.IN_JUMP;
  }

  if (strong && me.state === C.PS_AIR && spikeClearsNet(state, side)) {
    const dx = b.x - me.x;
    const dy = b.y - me.y;
    const r = C.HIT_DIST + 800;
    if (dx * dx + dy * dy < r * r) {
      input = (input & ~(C.IN_LEFT | C.IN_RIGHT)) | C.IN_SPIKE | C.IN_RIGHT;
    }
  }

  return mirrorInput(input, side);
}
