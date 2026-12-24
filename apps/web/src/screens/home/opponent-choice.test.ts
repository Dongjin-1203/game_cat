import { describe, expect, it } from "vitest";

import { example } from "@/lib/api/mock-client";

import { nextCardIndex, stageOpponent } from "./opponent-choice";

const list = example("listOpponents", "200", "deployed").items;

describe("무대 상대", () => {
  it("기억한 상대가 없으면 목록의 첫 상대(아기 고양이)", () => {
    expect(stageOpponent(list, null)?.name).toBe("아기 고양이");
  });
  it("기억한 상대가 있으면 그 상대", () => {
    expect(stageOpponent(list, list[1].opponent_id)).toBe(list[1]);
  });
  it("기억한 상대가 배포에서 빠졌으면 첫 상대, 목록이 비면 없음", () => {
    expect(stageOpponent(list, "gone")).toBe(list[0]);
    expect(stageOpponent([], "gone")).toBeNull();
  });
});

describe("화살표 이동", () => {
  it.each([
    // [키, 지금, 열 수, 다음]
    ["ArrowRight", 0, 2, 1],
    ["ArrowDown", 0, 2, 2],
    ["ArrowUp", 3, 2, 1],
    ["ArrowDown", 0, 1, 1],
    ["ArrowLeft", 0, 2, 0],
    ["ArrowDown", 2, 2, 2],
  ])("%s: %i번에서 %i열이면 %i번", (key, index, columns, next) => {
    expect(nextCardIndex(key, index, 4, columns)).toBe(next);
  });
  it("다른 키는 건드리지 않는다", () => {
    expect(nextCardIndex("Tab", 0, 4, 2)).toBeNull();
  });
});
