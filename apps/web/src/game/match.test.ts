import { botInput, decodeInputs, hashState, IN_JUMP, IN_LEFT, IN_RIGHT, runReplay } from "@game-cat/volley-core";
import { describe, expect, it } from "vitest";

import { KeyboardInput } from "./keyboard";
import { type InputSource, Match, MAX_TICKS, scored, ticksToMs } from "./match";
import { isPlayable, ReplayTimeline } from "./replay-timeline";

const idle: InputSource = { next: () => 0 };
const bot: InputSource = { next: (state, side) => botInput(state, side, 2) };
const weakBot: InputSource = { next: (state, side) => botInput(state, side, 0) };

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
    // 강한 봇끼리 두면 랠리가 끝나지 않아 30분 상한(108,000틱)까지 간다. 약한 봇을 상대로 두면
    // 1만여 틱 안에 15점이 나고, 580틱에 첫 득점이 있어 아래 프레임들이 득점 전후에 걸친다.
    const frames = [0, 1, 299, 300, 301, 950, 40, 700];
    const match = new Match(11, bot, weakBot);
    // 기대값은 실제 경기를 처음부터 한 틱씩 돌리며 그 프레임에서 잰 상태와 점수다.
    const live = new Map<number, { hash: number; score: number[] }>();
    const record = (frame: number) => live.set(frame, { hash: hashState(match.state), score: [...match.state.score] });
    // 득점한 틱마다 그 직전과 직후 점수도 남겨, 점수가 정확히 그 프레임에 바뀌는지 본다.
    const points: { frame: number; before: number[]; after: number[] }[] = [];
    record(0);
    for (let tick = 1; !match.finished; tick += 1) {
      const before = [...match.state.score];
      if (scored(match.tick())) points.push({ frame: tick, before, after: [...match.state.score] });
      if (frames.includes(tick) || match.finished) record(tick);
    }
    const timeline = new ReplayTimeline(match.result("completed").replay);
    expect(live.has(timeline.total)).toBe(true);
    expect(live.get(950)?.score).not.toEqual([0, 0]);
    for (const frame of [...frames, timeline.total]) {
      const state = timeline.stateAt(frame);
      expect(hashState(state), `${frame}`).toBe(live.get(frame)?.hash);
      expect(timeline.scoreAt(frame), `${frame}`).toEqual(live.get(frame)?.score);
    }
    expect(points.length).toBeGreaterThan(1);
    for (const { frame, before, after } of points) {
      expect(timeline.scoreAt(frame - 1), `${frame - 1}`).toEqual(before);
      expect(timeline.scoreAt(frame), `${frame}`).toEqual(after);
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
