// Plays a deployed model against bot-strong on the TS core through the same
// ModelAgentController the game uses, so its point share can be compared with
// the Python evaluation (`uv run volley-eval`).
// With --knobs the model's reaction delay and temperature from the manifest
// are applied, to compare with `uv run volley-calibrate`.
// Usage: npm run check-model -w @game-cat/web -- <model-id> [points] [--knobs]
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { BOT_STRONG, botInput, init, isTerminal, step } from "@game-cat/volley-core";

import { ModelAgentController } from "../src/game/controllers.ts";
import { ScoreNetwork, type ModelEntry } from "../src/game/models.ts";

const args = process.argv.slice(2);
const knobs = args.includes("--knobs");
const [id, pointsArg] = args.filter((a) => !a.startsWith("--"));
const modelsDir = join(import.meta.dirname, "..", "public", "models");
const manifest = JSON.parse(readFileSync(join(modelsDir, "manifest.json"), "utf-8")) as { models: ModelEntry[] };
const entry = manifest.models.find((m) => m.id === id);
if (!entry) throw new Error(`model ${id} not in manifest`);
const buf = readFileSync(join(modelsDir, entry.file.replace(/^\/models\//, "")));
const net = ScoreNetwork.fromBuffer(buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength), entry.layers);

const target = Number(pointsArg ?? 200);
let aiPts = 0;
let botPts = 0;
for (let seed = 1; aiPts + botPts < target; seed++) {
  const aiSide = seed % 2;
  const ai = new ModelAgentController(net, {
    frameSkip: entry.frameSkip,
    temperature: knobs ? entry.temperature : 0,
    reactionDelay: knobs ? entry.reactionDelay : 0,
  });
  const s = init(seed);
  for (let f = 0; !isTerminal(s) && f < 60 * 60 * 10 && aiPts + botPts < target; f++) {
    const a = ai.next(s, aiSide);
    const b = botInput(s, 1 - aiSide, BOT_STRONG);
    const before = [s.score[0], s.score[1]];
    if (aiSide === 0) step(s, a, b);
    else step(s, b, a);
    if (s.score[aiSide] > before[aiSide]) aiPts++;
    if (s.score[1 - aiSide] > before[1 - aiSide]) botPts++;
  }
}
console.log(`${id}${knobs ? ` (delay ${entry.reactionDelay}, temp ${entry.temperature})` : ""} vs bot-strong: ${aiPts}-${botPts} (point share ${(aiPts / (aiPts + botPts)).toFixed(2)})`);
