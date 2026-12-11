// Generates golden fixtures in shared/golden-replays/ from the TS core.
// The Python core must reproduce every checkpoint hash (game_core_py/tests).
// Usage: npm run golden -w @game-cat/volley-core
import { mkdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  botInput,
  hashState,
  init,
  isTerminal,
  makeReplay,
  observe,
  packInputs,
  rngNext,
  runReplay,
  step,
} from "../src/index.ts";

const CHECKPOINT_EVERY = 30;
const OBS_EVERY = 97;
const outDir = join(dirname(fileURLToPath(import.meta.url)), "../../../shared/golden-replays");
mkdirSync(outDir, { recursive: true });

function botMatch(seed: number, levels: [number, number], maxFrames: number) {
  const state = init(seed);
  const checkpoints: [number, number][] = [];
  // Sampled observations, to check the Python observe() matches float-for-float.
  const observations: [number, number[], number[]][] = [];
  while (!isTerminal(state) && state.frame < maxFrames) {
    step(state, botInput(state, 0, levels[0]), botInput(state, 1, levels[1]));
    if (state.frame % CHECKPOINT_EVERY === 0) checkpoints.push([state.frame, hashState(state)]);
    if (state.frame % OBS_EVERY === 0) observations.push([state.frame, observe(state, 0), observe(state, 1)]);
  }
  checkpoints.push([state.frame, hashState(state)]);
  return {
    kind: "botmatch" as const,
    seed,
    levels,
    maxFrames,
    checkpointEvery: CHECKPOINT_EVERY,
    checkpoints,
    observations,
    finalScore: state.score,
  };
}

/** Bots plus random inputs, so dives, spikes and odd positions are covered. */
function noisyReplay(seed: number, maxFrames: number) {
  const state = init(seed);
  let noise = (seed * 7919) >>> 0;
  const frames: number[] = [];
  while (!isTerminal(state) && state.frame < maxFrames) {
    const inputs = [0, 1].map((side) => {
      noise = rngNext(noise);
      if ((noise >>> 16) % 4 === 0) {
        noise = rngNext(noise);
        return (noise >>> 16) & 0xf;
      }
      return botInput(state, side, side);
    });
    frames.push(packInputs(inputs[0], inputs[1]));
    step(state, inputs[0], inputs[1]);
  }
  const replay = makeReplay(seed, frames);
  const result = runReplay(replay, CHECKPOINT_EVERY);
  return { kind: "replay" as const, replay, checkpointEvery: CHECKPOINT_EVERY, checkpoints: result.checkpoints, finalScore: result.state.score };
}

const fixtures = [
  botMatch(1, [1, 1], 20000),
  botMatch(2, [0, 1], 20000),
  botMatch(3, [1, 0], 20000),
  botMatch(4, [0, 0], 20000),
  noisyReplay(11, 6000),
  noisyReplay(12, 6000),
  noisyReplay(13, 6000),
];

for (const f of fixtures) {
  const name = `${f.kind}-${f.kind === "replay" ? f.replay.seed : f.seed}.json`;
  writeFileSync(join(outDir, name), JSON.stringify(f) + "\n");
  const last = f.checkpoints[f.checkpoints.length - 1];
  console.log(`${name}: frames=${last[0]} score=${f.finalScore.join(":")}`);
}
