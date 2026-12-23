// Model parity fixtures (shared/model-parity/, npm run model-parity) must still
// match the TS model code; the Python port is checked against the same files.
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { ModelAgent, ScoreNetwork, chooseAction, decodeInputs, init, step } from "../src/index.ts";

const root = join(dirname(fileURLToPath(import.meta.url)), "../../..");
const modelsDir = join(root, "apps/web/public/models");
const parityDir = join(root, "shared/model-parity");

interface Entry {
  id: string;
  file: string;
  layers: [number, number][];
  frame_skip: number;
  temperature: number;
  reaction_delay: number;
}

const entries = (JSON.parse(readFileSync(join(modelsDir, "manifest.json"), "utf8")) as { models: Entry[] }).models;

function load(e: Entry): ScoreNetwork {
  const bin = readFileSync(join(modelsDir, e.file.replace(/^\/models\//, "")));
  return ScoreNetwork.fromBuffer(bin.buffer.slice(bin.byteOffset, bin.byteOffset + bin.byteLength), e.layers);
}

describe("model parity fixtures", () => {
  it("has one fixture per deployed model", () => {
    const files = readdirSync(parityDir).filter((f) => f.endsWith(".json")).sort();
    expect(files).toEqual(entries.map((e) => `${e.id}.json`).sort());
  });

  for (const e of entries) {
    it(`${e.id}: same scores and AI inputs as the fixture`, () => {
      const fx = JSON.parse(readFileSync(join(parityDir, `${e.id}.json`), "utf8"));
      const net = load(e);
      for (const s of fx.forward) expect(Array.from(net.forward(s.obs))).toEqual(s.scores);
      for (const m of fx.matches) {
        const agent = new ModelAgent(net, {
          frameSkip: e.frame_skip,
          temperature: e.temperature,
          reactionDelay: e.reaction_delay,
        });
        const state = init(m.seed);
        const shift = 4 * m.ai_side;
        let mismatches = 0;
        for (const byte of decodeInputs(m.replay.inputs)) {
          if (agent.next(state, m.ai_side) !== ((byte >> shift) & 0xf)) mismatches++;
          step(state, byte & 0xf, (byte >> 4) & 0xf);
        }
        expect(mismatches).toBe(0);
      }
    });
  }
});

describe("ScoreNetwork and chooseAction", () => {
  it("rejects a weights file of the wrong size", () => {
    expect(() => ScoreNetwork.fromBuffer(new Float32Array(5).buffer, [[2, 2]])).toThrow(/weights size/);
  });

  it("keeps the lowest index on ties", () => {
    expect(chooseAction([1, 3, 3, 2], 0)).toBe(1);
    expect(chooseAction(new Float32Array(9), 0)).toBe(0);
  });

  it("needs a random source to sample", () => {
    expect(() => chooseAction([1, 2], 0.5)).toThrow(/random/);
    expect(chooseAction([0, 0], 1, () => 0.99)).toBe(1);
  });
});
