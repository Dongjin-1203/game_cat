// Replay format: seed + one byte per frame (low nibble = P1 input, high nibble = P2).
// The API re-simulates this with the Python core to verify match results
// (game_core_py/src/volley_core/verify.py). Field names are the uploaded
// replay's (openapi.yaml `Replay`, docs/api/ai-plan.md 6-2).
import * as C from "./constants.ts";
import { hashState, init, isTerminal, step, type GameState } from "./core.ts";

/** Replay format version. 2 = format 1 plus `game_id`, with snake_case keys. */
export const REPLAY_VERSION = 2;
export const GAME_ID = "volleyball";

export interface Replay {
  game_id: string;
  version: number;
  rules_version: number;
  seed: number;
  /** base64 of one byte per frame: input0 | (input1 << 4) */
  inputs: string;
}

export function packInputs(input0: number, input1: number): number {
  return (input0 & 0xf) | ((input1 & 0xf) << 4);
}

export function encodeInputs(frames: Uint8Array | number[]): string {
  let s = "";
  for (const b of frames) s += String.fromCharCode(b & 0xff);
  return btoa(s);
}

export function decodeInputs(b64: string): Uint8Array {
  const s = atob(b64);
  const out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}

export interface ReplayResult {
  state: GameState;
  /** [frame, hash] every `checkpointEvery` frames, plus the final frame */
  checkpoints: [number, number][];
}

export function runReplay(replay: Replay, checkpointEvery = 30): ReplayResult {
  const frames = decodeInputs(replay.inputs);
  const state = init(replay.seed);
  const checkpoints: [number, number][] = [];
  for (let i = 0; i < frames.length; i++) {
    if (isTerminal(state)) break;
    step(state, frames[i] & 0xf, (frames[i] >> 4) & 0xf);
    if (state.frame % checkpointEvery === 0) checkpoints.push([state.frame, hashState(state)]);
  }
  checkpoints.push([state.frame, hashState(state)]);
  return { state, checkpoints };
}

export function makeReplay(seed: number, frames: Uint8Array | number[]): Replay {
  return {
    game_id: GAME_ID,
    version: REPLAY_VERSION,
    rules_version: C.RULES_VERSION,
    seed,
    inputs: encodeInputs(frames),
  };
}
