import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { EloRecord, WIN_ELO_DROP_REASON } from "./ResultCard";

const render = (result: "win" | "loss", before: number, after: number) =>
  renderToStaticMarkup(createElement(EloRecord, { result, elo: { before, after, delta: after - before } })).replace(/<[^>]+>/g, "");

describe("결과 카드 Elo 줄", () => {
  // #101: 936 상대에게 15:13으로 이겨도 1000 → 988(−12). 랠리 단위 Elo라 이유를 덧붙인다(#111).
  it("이겼는데 Elo가 내려가면 이유를 덧붙인다", () => {
    expect(render("win", 1000, 988)).toBe(`내 Elo 1000 → 988 (-12)${WIN_ELO_DROP_REASON}`);
  });

  it("이겨서 오르거나, 져서 오르내리거나, 그대로면 이유를 보이지 않는다", () => {
    for (const [result, after] of [
      ["win", 1016],
      ["win", 1000],
      ["loss", 988],
      ["loss", 1008],
    ] as const) {
      expect(render(result, 1000, after)).not.toContain(WIN_ELO_DROP_REASON);
    }
  });
});
