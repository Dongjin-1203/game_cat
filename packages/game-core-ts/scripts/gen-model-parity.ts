// Generates model parity fixtures in shared/model-parity/ from the TS model code
// (src/model.ts) and the deployed web models (apps/web/public/models/).
// The Python port (game_core_py/src/volley_core/model.py) must reproduce every
// score and every AI input (game_core_py/tests/test_model_parity.py).
// Matches are synthetic: a seeded rule bot with seeded random inputs against the model.
// Rerun after deploying new models: npm run model-parity
import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import {
  BOT_STRONG,
  BOT_WEAK,
  GAME_ID,
  ModelAgent,
  NUM_ACTIONS,
  OBS_SIZE,
  PHASE_PLAYING,
  RULES_VERSION,
  ScoreNetwork,
  botInput,
  hashState,
  init,
  isTerminal,
  makeReplay,
  packInputs,
  rngNext,
  step,
} from "../src/index.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const modelsDir = join(root, "apps/web/public/models");
const outDir = join(root, "shared/model-parity");

const MAX_FRAMES = 5400; // 90 s of play per match
const FORWARD_SAMPLES = 32;

interface Entry {
  game_id: string;
  id: string;
  file: string;
  layers: [number, number][];
  rules_version: number;
  obs_size: number;
  num_actions: number;
  frame_skip: number;
  temperature: number;
  reaction_delay: number;
}

/** Synthetic observations in [-1.5, 1.5), exact in float64 so JSON round-trips them. */
function syntheticObs(seed: number): number[][] {
  let r = seed >>> 0;
  const out: number[][] = [];
  for (let i = 0; i < FORWARD_SAMPLES; i++) {
    const obs: number[] = [];
    for (let k = 0; k < OBS_SIZE; k++) {
      r = rngNext(r);
      // Every 5th value is 0, as many real observations are (flags, touches).
      obs.push((r >>> 16) % 5 === 0 ? 0 : ((r >>> 8) / 2 ** 24) * 3 - 1.5);
    }
    out.push(obs);
  }
  return out;
}

/** The model plays `aiSide` against a rule bot that presses random keys on about 1/4 of the frames. */
function match(net: ScoreNetwork, e: Entry, seed: number, aiSide: number, botLevel: number) {
  const agent = new ModelAgent(net, {
    frameSkip: e.frame_skip,
    temperature: e.temperature,
    reactionDelay: e.reaction_delay,
  });
  const state = init(seed);
  let noise = (seed * 7919) >>> 0;
  const frames: number[] = [];
  let decisions = 0;
  let counter = 0;
  while (!isTerminal(state) && state.frame < MAX_FRAMES) {
    const ai = agent.next(state, aiSide);
    // Count forward passes the same way ModelAgent decides (for the report only).
    if (state.phase === PHASE_PLAYING) {
      if (counter % e.frame_skip === 0) decisions++;
      counter++;
    } else counter = 0;
    noise = rngNext(noise);
    let other: number;
    if ((noise >>> 16) % 4 === 0) {
      noise = rngNext(noise);
      other = (noise >>> 16) & 0xf;
    } else other = botInput(state, 1 - aiSide, botLevel);
    const inputs = aiSide === 0 ? [ai, other] : [other, ai];
    frames.push(packInputs(inputs[0], inputs[1]));
    step(state, inputs[0], inputs[1]);
  }
  return {
    seed,
    ai_side: aiSide,
    bot_level: botLevel,
    ticks: frames.length,
    decisions,
    final_score: state.score,
    final_hash: hashState(state),
    replay: makeReplay(seed, frames),
  };
}

const manifest = JSON.parse(readFileSync(join(modelsDir, "manifest.json"), "utf8")) as { models: Entry[] };
rmSync(outDir, { recursive: true, force: true });
mkdirSync(outDir, { recursive: true });
manifest.models.forEach((e, i) => {
  if (e.game_id !== GAME_ID || e.rules_version !== RULES_VERSION || e.obs_size !== OBS_SIZE || e.num_actions !== NUM_ACTIONS) {
    throw new Error(`${e.id}: manifest entry does not match this core`);
  }
  if (e.temperature > 0) throw new Error(`${e.id}: temperature > 0 is not reproducible on the server`);
  const bin = readFileSync(join(modelsDir, e.file.replace(/^\/models\//, "")));
  const net = ScoreNetwork.fromBuffer(bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.byteLength), e.layers);
  const forward = syntheticObs(1000 + i).map((obs) => ({ obs, scores: Array.from(net.forward(obs)) }));
  const matches = [match(net, e, 101 + i, 1, BOT_STRONG), match(net, e, 201 + i, 0, BOT_WEAK)];
  const fixture = {
    model: {
      id: e.id,
      file: e.file,
      sha256: createHash("sha256").update(bin).digest("hex"),
      frame_skip: e.frame_skip,
      temperature: e.temperature,
      reaction_delay: e.reaction_delay,
    },
    game_id: GAME_ID,
    rules_version: RULES_VERSION,
    forward,
    matches,
  };
  writeFileSync(join(outDir, `${e.id}.json`), JSON.stringify(fixture) + "\n");
  const ticks = matches.map((m) => m.ticks).join("+");
  const decisions = matches.map((m) => m.decisions).join("+");
  console.log(`${e.id}: forward=${forward.length} ticks=${ticks} decisions=${decisions}`);
});
