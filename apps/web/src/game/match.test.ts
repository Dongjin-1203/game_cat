import { botInput, decodeInputs, hashState, IN_JUMP, IN_LEFT, IN_RIGHT, runReplay } from "@game-cat/volley-core";
import { describe, expect, it } from "vitest";

import { KeyboardInput } from "./keyboard";
import { type InputSource, Match, MAX_TICKS, ticksToMs } from "./match";
import { isPlayable, ReplayTimeline } from "./replay-timeline";

const idle: InputSource = { next: () => 0 };
const bot: InputSource = { next: (state, side) => botInput(state, side, 2) };

function play(user: InputSource, ai: InputSource, seed = 7): Match {
  const match = new Match(seed, user, ai);
  while (!match.finished) match.tick();
  return match;
}

describe("경기", () => {
  it("가만히 있으면 지고, 올린 리플레이를 다시 돌리면 같은 결과가 나온다", () => {
    const match = play(idle, bot);
    const outcome = match.outcome();
    expect(outcome).toMatchObject({ won: false, aiScore: 15, timeLimit: false });
    const { end_reason, rules_version, replay } = match.result("completed");
    expect({ end_reason, rules_version }).toEqual({ end_reason: "completed", rules_version: replay.rules_version });
    const { state } = runReplay(replay);
    expect(hashState(state)).toBe(hashState(match.state));
    expect(outcome.durationMs).toBe(ticksToMs(decodeInputs(replay.inputs).length));
  });

  it("끝난 경기는 더 진행하지 않는다", () => {
    const match = play(idle, bot);
    const { frame } = match.state;
    expect(match.tick()).toBe(0);
    expect(match.state.frame).toBe(frame);
  });

  it("포기는 그때까지의 입력만 보낸다", () => {
    const match = new Match(7, idle, bot);
    for (let i = 0; i < 100; i += 1) match.tick();
    const { end_reason, replay } = match.result("forfeit");
    expect(end_reason).toBe("forfeit");
    expect(decodeInputs(replay.inputs)).toHaveLength(100);
  });

  it("30분(108,000틱)이면 점수가 덜 났어도 멈춘다", () => {
    const match = new Match(7, idle, idle);
    // 점수가 나지 않는 경기를 흉내 낸다: 틱마다 공을 처음 자리로 되돌린다.
    while (!match.finished) {
      match.tick();
      Object.assign(match.state.ball, { x: 60000, y: 10000, vx: 0, vy: 0 });
    }
    expect(match.outcome()).toMatchObject({ timeLimit: true, won: false, durationMs: 30 * 60 * 1000 });
    expect(decodeInputs(match.result("completed").replay.inputs)).toHaveLength(MAX_TICKS);
  });
});

describe("리플레이 재생", () => {
  it("어느 프레임으로 옮겨도 처음부터 돌린 상태와 같다", () => {
    const { replay } = play(bot, bot, 11).result("completed");
    const timeline = new ReplayTimeline(replay);
    const expected = (frame: number) => {
      const fresh = new ReplayTimeline(replay);
      let state = fresh.stateAt(0);
      for (let i = 1; i <= frame; i += 1) state = fresh.stateAt(i);
      return hashState(state);
    };
    for (const frame of [0, 1, 299, 300, 301, 950, 40, 700, timeline.total]) {
      const state = timeline.stateAt(frame);
      expect(hashState(state), `${frame}`).toBe(expected(frame));
      expect(timeline.scoreAt(frame), `${frame}`).toEqual(state.score);
    }
    expect(timeline.stateAt(-5).frame).toBe(0);
    expect(timeline.stateAt(timeline.total + 5).frame).toBe(timeline.total);
  });

  it("규칙이나 형식 버전이 다르면 재생하지 않는다", () => {
    const { replay } = play(idle, bot).result("completed");
    expect(isPlayable(replay)).toBe(true);
    expect(isPlayable({ ...replay, rules_version: replay.rules_version - 1 })).toBe(false);
    expect(isPlayable({ ...replay, version: replay.version + 1 })).toBe(false);
    expect(isPlayable({ ...replay, game_id: "other" })).toBe(false);
  });
});

describe("키보드", () => {
  it("누르고 있는 키를 합치고, 짧게 누른 키도 한 번은 넣는다", () => {
    const keyboard = new KeyboardInput();
    keyboard.down("ArrowRight");
    keyboard.down("ArrowUp");
    keyboard.up("ArrowUp");
    keyboard.down("KeyQ");
    expect(keyboard.next()).toBe(IN_RIGHT | IN_JUMP);
    expect(keyboard.next()).toBe(IN_RIGHT);
    keyboard.down("ArrowLeft");
    keyboard.release();
    expect(keyboard.next() & IN_LEFT).toBe(0);
  });
});
