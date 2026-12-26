import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { example } from "../../lib/api/mock-client";
import type { MatchResult } from "../../lib/api/types";
import { EloRecord, LOSS_ELO_RISE_REASON, WIN_ELO_DROP_REASON } from "./ResultCard";

/** 서버 응답(결과 저장 200)에 Elo만 바꿔 Elo 줄을 그린다. */
const renderMatch = (match: MatchResult, before: number, after: number) => {
  const elo = { before, after, delta: after - before };
  return renderToStaticMarkup(createElement(EloRecord, { match: { ...match, elo }, elo })).replace(/<[^>]+>/g, "");
};
const render = (result: "win" | "loss", before: number, after: number) =>
  renderMatch({ ...example("submitMatchResult", "200", "member_win"), result }, before, after);

describe("결과 카드 Elo 줄", () => {
  // #101: 936 상대에게 15:13으로 이겨도 1000 → 988(−12). 랠리 단위 Elo라 이유를 덧붙인다(#111).
  it("이겼는데 Elo가 내려가면 이유를 덧붙인다", () => {
    expect(render("win", 1000, 988)).toBe(`내 Elo 1000 → 988 (-12)${WIN_ELO_DROP_REASON}`);
  });

  // 아기 고양이(936)에게 12:15로 져도 760 → 779(+19). K=4, nE = 7.19 < w = 12.
  it("졌는데 Elo가 오르면 이유를 덧붙인다", () => {
    expect(render("loss", 760, 779)).toBe(`내 Elo 760 → 779 (+19)${LOSS_ELO_RISE_REASON}`);
  });

  // 서버는 포기한 판을 status forfeit, result loss로 준다. 아기 고양이(936)에게 9:5에서 포기하면 9:15로 세어 760 → 770(+10).
  it("포기한 판도 Elo가 오르면 같은 이유를 덧붙인다", () => {
    const forfeit = example("submitMatchResult", "200", "member_forfeit");
    expect(forfeit).toMatchObject({ status: "forfeit", result: "loss" });
    const match = { ...forfeit, record: { ...forfeit.record, user_score: 9, ai_score: 5 } };
    expect(renderMatch(match, 760, 770)).toBe(`내 Elo 760 → 770 (+10)${LOSS_ELO_RISE_REASON}`);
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
