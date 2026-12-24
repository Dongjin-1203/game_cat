import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { example } from "@/lib/api/mock-client";

import { OpponentCard } from "./OpponentCard";

const [opponent] = example("listOpponents", "200", "deployed").items;
const render = (selected: boolean, elo: number | null = 918) =>
  renderToStaticMarkup(createElement(OpponentCard, { opponent: { ...opponent, elo }, selected, onPick: () => {} }));

describe("상대 카드", () => {
  it("이름, 난이도 배지, 소개, Elo만 보이고 학습 방식과 대전 단추는 없다", () => {
    expect(render(false).replace(/<[^>]+>/g, "")).toBe(`${opponent.name}초급 AI${opponent.tagline}Elo 918`);
    expect(render(false).match(/<button/g)).toHaveLength(1);
  });
  it("고른 상대는 글자와 aria-pressed로도 알린다", () => {
    expect(render(true)).toContain("선택됨");
    expect(render(true)).toContain('aria-pressed="true"');
    expect(render(false)).not.toContain("선택됨");
  });
  it("Elo를 재지 않았으면 배포 때 측정", () => {
    expect(render(false, null)).toContain("Elo 배포 때 측정");
  });
});
