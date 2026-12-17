// AI-facing view of the game. Everything is mirrored so the observing player
// always sees itself on the left; mirrorInput() maps its action back.
import * as C from "./constants.ts";
import type { GameState, Player } from "./core.ts";

export const OBS_SIZE = 20;

function mx(x: number, side: number): number {
  return side === 0 ? x : C.COURT_W - x;
}

function mv(v: number, side: number): number {
  return side === 0 ? v : -v;
}

function playerObs(p: Player, side: number): number[] {
  return [
    mx(p.x, side) / C.COURT_W,
    p.y / C.GROUND_Y,
    p.vy / -C.PLAYER_JUMP_VY,
    p.state === C.PS_AIR ? 1 : 0,
    p.state === C.PS_DIVE ? 1 : 0,
    p.hitCooldown / C.HIT_COOLDOWN,
  ];
}

/** Observation vector (length OBS_SIZE) from `side`'s point of view. */
export function observe(state: GameState, side: number): number[] {
  const b = state.ball;
  const me = state.players[side];
  const opp = state.players[1 - side];
  return [
    mx(b.x, side) / C.COURT_W,
    b.y / C.GROUND_Y,
    mv(b.vx, side) / C.BALL_MAX_V,
    b.vy / C.BALL_MAX_V,
    ...playerObs(me, side),
    ...playerObs(opp, side),
    state.score[side] / C.WIN_SCORE,
    state.score[1 - side] / C.WIN_SCORE,
    // Touches used in the current possession (a 4th one is a fault).
    state.touchSide === side ? state.touchCount / C.MAX_TOUCHES : 0,
    state.touchSide === 1 - side ? state.touchCount / C.MAX_TOUCHES : 0,
  ];
}

/** Converts an input chosen in the mirrored (always-left) view to absolute directions. */
export function mirrorInput(input: number, side: number): number {
  if (side === 0) return input;
  const left = input & C.IN_LEFT;
  const right = input & C.IN_RIGHT;
  return (input & ~(C.IN_LEFT | C.IN_RIGHT)) | (left ? C.IN_RIGHT : 0) | (right ? C.IN_LEFT : 0);
}

/**
 * Discrete action space for agents: {stay, left, right} x {none, jump, spike}.
 * Index = move * 3 + action. Directions are in the mirrored view.
 */
export const NUM_ACTIONS = 9;

export function actionToInput(action: number): number {
  const move = Math.trunc(action / 3);
  const act = action % 3;
  let input = 0;
  if (move === 1) input |= C.IN_LEFT;
  if (move === 2) input |= C.IN_RIGHT;
  if (act === 1) input |= C.IN_JUMP;
  if (act === 2) input |= C.IN_SPIKE;
  return input;
}
