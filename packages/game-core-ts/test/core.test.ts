import { readdirSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import {
  BOT_STRONG,
  BOT_WEAK,
  COURT_W,
  EV_HIT,
  EV_SCORE,
  GAME_ID,
  IN_JUMP,
  IN_LEFT,
  IN_RIGHT,
  IN_SPIKE,
  MAX_TOUCHES,
  OBS_SIZE,
  PHASE_PLAYING,
  PS_AIR,
  PS_DIVE,
  REPLAY_VERSION,
  RULES_VERSION,
  actionToInput,
  botInput,
  clone,
  decodeInputs,
  div,
  encodeInputs,
  hashState,
  init,
  isqrt,
  isTerminal,
  makeReplay,
  mirrorInput,
  observe,
  runReplay,
  step,
  winner,
  type GameState,
} from "../src/index.ts";

const goldenDir = join(dirname(fileURLToPath(import.meta.url)), "../../../shared/golden-replays");

function playUntilPlaying(s: GameState) {
  while (s.phase !== PHASE_PLAYING) step(s, 0, 0);
}

describe("integer helpers", () => {
  it("div truncates toward zero and never returns -0", () => {
    expect(div(7, 2)).toBe(3);
    expect(div(-7, 2)).toBe(-3);
    expect(Object.is(div(-1, 5), 0)).toBe(true);
  });
});

describe("core", () => {
  it("is deterministic for the same seed and inputs", () => {
    const a = init(42);
    const b = init(42);
    for (let i = 0; i < 2000; i++) {
      step(a, botInput(a, 0, BOT_STRONG), botInput(a, 1, BOT_WEAK));
      step(b, botInput(b, 0, BOT_STRONG), botInput(b, 1, BOT_WEAK));
    }
    expect(hashState(a)).toBe(hashState(b));
  });

  it("clone is independent of the original", () => {
    const a = init(1);
    playUntilPlaying(a);
    const c = clone(a);
    step(a, IN_RIGHT, IN_LEFT);
    expect(c.players[0].x).not.toBe(a.players[0].x);
  });

  it("jump and dive change player state", () => {
    const s = init(1);
    playUntilPlaying(s);
    step(s, IN_JUMP, IN_SPIKE | IN_LEFT);
    expect(s.players[0].state).toBe(PS_AIR);
    expect(s.players[1].state).toBe(PS_DIVE);
  });

  it("players stay on their own half", () => {
    const s = init(1);
    playUntilPlaying(s);
    for (let i = 0; i < 200; i++) step(s, IN_RIGHT, IN_LEFT);
    expect(s.players[0].x).toBeLessThan(COURT_W / 2);
    expect(s.players[1].x).toBeGreaterThan(COURT_W / 2);
  });

  // Regression: a ball touching the player must never count as landing.
  it("does not score when the ball hits the player in the same frame it crosses the ground line", () => {
    const s = init(1);
    playUntilPlaying(s);
    s.ball = { x: s.players[0].x + 4000, y: 36300, vx: 0, vy: 2155 };
    const ev = step(s, 0, 0);
    expect(ev & EV_HIT).toBeTruthy();
    expect(ev & EV_SCORE).toBeFalsy();
    expect(s.score).toEqual([0, 0]);
    expect(s.ball.vy).toBeLessThan(0);
  });

  it("a ball falling onto the player during hit cooldown is still hit, not passed through", () => {
    const s = init(1);
    playUntilPlaying(s);
    s.players[0].hitCooldown = 10;
    s.ball = { x: s.players[0].x + 1000, y: 33000, vx: 0, vy: 900 };
    let events = 0;
    for (let i = 0; i < 30 && s.score[1] === 0; i++) events |= step(s, 0, 0);
    expect(events & EV_HIT).toBeTruthy();
    expect(s.score).toEqual([0, 0]);
  });

  it("a ball just hit upward is not hit again during cooldown", () => {
    const s = init(1);
    playUntilPlaying(s);
    s.ball = { x: s.players[0].x, y: s.players[0].y - 5000, vx: 0, vy: 300 };
    let hits = 0;
    for (let i = 0; i < 12; i++) if (step(s, 0, 0) & EV_HIT) hits++;
    expect(hits).toBe(1);
    expect(s.touchCount).toBe(1);
  });

  it("isqrt is exact", () => {
    for (const n of [0, 1, 2, 3, 4, 15, 16, 17, 27040000, 27039999, 2 ** 40, 2 ** 40 - 1]) {
      const r = isqrt(n);
      expect(r * r <= n && (r + 1) * (r + 1) > n).toBe(true);
    }
  });

  it("strong bot beats weak bot from either side", () => {
    for (const strongSide of [0, 1]) {
      const s = init(7);
      while (!isTerminal(s) && s.frame < 30000) {
        step(
          s,
          botInput(s, 0, strongSide === 0 ? BOT_STRONG : BOT_WEAK),
          botInput(s, 1, strongSide === 1 ? BOT_STRONG : BOT_WEAK),
        );
      }
      expect(winner(s)).toBe(strongSide);
    }
  });
});

describe("observation", () => {
  it("has a fixed size", () => {
    expect(observe(init(1), 0)).toHaveLength(OBS_SIZE);
  });

  it("is mirror-symmetric between sides", () => {
    const s = init(3);
    playUntilPlaying(s);
    for (let i = 0; i < 50; i++) step(s, botInput(s, 0, BOT_STRONG), botInput(s, 1, BOT_STRONG));
    const m = clone(s);
    m.players = [{ ...s.players[1], x: COURT_W - s.players[1].x }, { ...s.players[0], x: COURT_W - s.players[0].x }];
    m.ball = { ...s.ball, x: COURT_W - s.ball.x, vx: -s.ball.vx };
    m.score = [s.score[1], s.score[0]];
    m.touchSide = s.touchSide === -1 ? -1 : 1 - s.touchSide;
    expect(observe(m, 0)).toEqual(observe(s, 1));
  });

  it("reports touches used in the current possession for each side", () => {
    const s = init(3);
    s.touchSide = 1;
    s.touchCount = 2;
    const n = OBS_SIZE;
    expect(observe(s, 1).slice(n - 2)).toEqual([2 / MAX_TOUCHES, 0]);
    expect(observe(s, 0).slice(n - 2)).toEqual([0, 2 / MAX_TOUCHES]);
    s.touchSide = -1;
    expect(observe(s, 0).slice(n - 2)).toEqual([0, 0]);
  });

  it("mirrorInput swaps left/right only for side 1", () => {
    expect(mirrorInput(IN_LEFT | IN_JUMP, 0)).toBe(IN_LEFT | IN_JUMP);
    expect(mirrorInput(IN_LEFT | IN_JUMP, 1)).toBe(IN_RIGHT | IN_JUMP);
    expect(mirrorInput(IN_RIGHT | IN_SPIKE, 1)).toBe(IN_LEFT | IN_SPIKE);
  });

  it("maps all 9 actions to distinct inputs", () => {
    const inputs = new Set(Array.from({ length: 9 }, (_, a) => actionToInput(a)));
    expect(inputs.size).toBe(9);
  });
});

describe("replay", () => {
  it("round-trips input bytes", () => {
    const bytes = [0, 1, 255, 0x4a, 17];
    expect(Array.from(decodeInputs(encodeInputs(bytes)))).toEqual(bytes);
  });

  it("re-simulates to the same final state", () => {
    const s = init(99);
    const frames: number[] = [];
    while (!isTerminal(s) && s.frame < 3000) {
      const i0 = botInput(s, 0, BOT_STRONG);
      const i1 = botInput(s, 1, BOT_WEAK);
      frames.push(i0 | (i1 << 4));
      step(s, i0, i1);
    }
    const result = runReplay(makeReplay(99, frames));
    expect(hashState(result.state)).toBe(hashState(s));
  });

  it("uses the uploaded replay fields (openapi.yaml Replay)", () => {
    const r = makeReplay(7, [0, 1]);
    expect(Object.keys(r).sort()).toEqual(["game_id", "inputs", "rules_version", "seed", "version"]);
    expect([r.game_id, r.version, r.rules_version, r.seed]).toEqual([GAME_ID, REPLAY_VERSION, RULES_VERSION, 7]);
    expect([GAME_ID, REPLAY_VERSION]).toEqual(["volleyball", 2]);
  });
});

describe("golden fixtures", () => {
  // If a rule change is intended, regenerate with `npm run golden` and commit the fixtures.
  const files = readdirSync(goldenDir).filter((f) => f.endsWith(".json"));
  it("exist", () => expect(files.length).toBeGreaterThan(0));
  // -0 and 0 are the same input to a model, but JSON stores both as 0.
  const obs = (s: GameState, side: number) => observe(s, side).map((v) => v + 0);
  for (const file of files) {
    it(`reproduces ${file}`, () => {
      const g = JSON.parse(readFileSync(join(goldenDir, file), "utf8"));
      if (g.kind === "replay") {
        expect(runReplay(g.replay, g.checkpointEvery).checkpoints).toEqual(g.checkpoints);
      } else {
        const s = init(g.seed);
        const cps: [number, number][] = [];
        // Both sides' observations: state hashes alone do not cover what the models see.
        const expectedObs: [number, number[], number[]][] = g.observations;
        expect(expectedObs.length).toBeGreaterThan(0);
        const obsFrames = new Set(expectedObs.map(([frame]) => frame));
        const observations: [number, number[], number[]][] = [];
        while (!isTerminal(s) && s.frame < g.maxFrames) {
          step(s, botInput(s, 0, g.levels[0]), botInput(s, 1, g.levels[1]));
          if (s.frame % g.checkpointEvery === 0) cps.push([s.frame, hashState(s)]);
          if (obsFrames.has(s.frame)) observations.push([s.frame, obs(s, 0), obs(s, 1)]);
        }
        cps.push([s.frame, hashState(s)]);
        expect(cps).toEqual(g.checkpoints);
        expect(observations).toEqual(expectedObs);
      }
    });
  }
});
