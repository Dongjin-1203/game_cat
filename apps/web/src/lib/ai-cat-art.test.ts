import { describe, expect, it } from "vitest";

import { aiCatArt } from "./ai-cat-art";
import type { Difficulty } from "./api/types";

const art = (character_key: string, difficulty: string) => aiCatArt({ character_key, difficulty: difficulty as Difficulty });

describe("AI 고양이 그림", () => {
  it.each([
    ["kitten", "easy"],
    ["trainee", "normal"],
    ["veteran", "hard"],
    ["champion", "champion"],
  ])("character_key %s의 그림을 고른다", (key, file) => {
    // 난이도가 달라도 character_key가 먼저다.
    expect(art(key, key === "kitten" ? "hard" : "easy")).toBe(`/art/ai-cat-${file}.svg`);
  });

  it.each(["easy", "normal", "hard", "champion"])("character_key 자리에 opponent_id가 오면 난이도 %s의 그림을 고른다", (difficulty) => {
    expect(art(`volley-${difficulty}`, difficulty)).toBe(`/art/ai-cat-${difficulty}.svg`);
  });

  it("character_key가 아예 없어도 난이도로 고른다", () => {
    expect(aiCatArt({ difficulty: "hard" } as Parameters<typeof aiCatArt>[0])).toBe("/art/ai-cat-hard.svg");
  });

  it("둘 다 모르는 값이거나 상대가 없으면 기본 그림을 쓴다", () => {
    expect(art("constructor", "unknown")).toBe("/art/ai-cat-easy.svg");
    expect(aiCatArt(null)).toBe("/art/ai-cat-easy.svg");
  });
});
