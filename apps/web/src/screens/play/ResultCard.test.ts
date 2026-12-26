import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { EloRecord, LOSS_ELO_RISE_REASON, WIN_ELO_DROP_REASON } from "./ResultCard";

const render = (result: "win" | "loss", before: number, after: number) =>
  renderToStaticMarkup(createElement(EloRecord, { result, elo: { before, after, delta: after - before } })).replace(/<[^>]+>/g, "");

describe("결과 카드 Elo 줄", () => {
  // #101: 936 상대에게 15:13으로 이겨도 1000 → 988(−12). 랠리 단위 Elo라 이유를 덧붙인다(#111).
  it("이겼는데 Elo가 내려가면 이유를 덧붙인다", () => {
    expect(render("win", 1000, 988)).toBe(`내 Elo 1000 → 988 (-12)${WIN_ELO_DROP_REASON}`);
  });

  // docs/api/ai-plan.md 2-4 예시 D: 2201 상대에게 2:15로 져도 1100 → 1108(+8). 포기(예시 C, result loss)도 같다.
  it("졌는데 Elo가 오르면 이유를 덧붙인다", () => {
    expect(render("loss", 1100, 1108)).toBe(`내 Elo 1100 → 1108 (+8)${LOSS_ELO_RISE_REASON}`);
  });

  it("이겨서 오르거나, 져서 내려가거나, 그대로면 이유를 보이지 않는다", () => {
    for (const [result, after] of [
      ["win", 1016],
      ["win", 1000],
      ["loss", 988],
      ["loss", 1000],
    ] as const) {
      const text = render(result, 1000, after);
      expect(text).not.toContain(WIN_ELO_DROP_REASON);
      expect(text).not.toContain(LOSS_ELO_RISE_REASON);
    }
  });
});
