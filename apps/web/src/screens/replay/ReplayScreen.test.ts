import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { OutcomeBadgeView } from "@/components/common";
import { example } from "@/lib/api/mock-client";
import type { ReplayView } from "@/lib/api/types";
import { outcomeBadge } from "@/lib/format";

import { ReplayScoreboard } from "./ReplayScreen";

const text = (html: string) => html.replace(/<[^>]+>/g, "");
const render = (replay: ReplayView, score: [number, number] = [3, 1]) =>
  renderToStaticMarkup(createElement(ReplayScoreboard, { replay, score }));

const cases = [
  ["승", example("getMyMatchReplay", "200", "replay"), "최종 15 : 12 승"],
  ["패", { ...example("getMyMatchReplay", "200", "user_forfeit"), status: "completed" }, "최종 7 : 5 패"],
  ["포기", example("getMyMatchReplay", "200", "user_forfeit"), "최종 7 : 5 포기"],
  ["포기", example("getMyMatchReplay", "200", "time_limit_forfeit"), "최종 11 : 13 포기 · 30분 종료"],
] satisfies [string, ReplayView, string][];

// 명세의 user_side는 지금 left뿐이다. right는 값이 늘어도 내 점수가 앞에 오는지 본다.
const sides = [
  ["left", "3 : 1", "지금 점수 3 대 1"],
  ["right", "1 : 3", "지금 점수 1 대 3"],
] as const;

describe("리플레이 점수판", () => {
  for (const [side, now, label] of sides) {
    for (const [word, replay, final] of cases) {
      it(`${side}, ${final}: 전적과 같은 말이고 내 점수가 앞이다`, () => {
        const html = render({ ...replay, user_side: side as ReplayView["user_side"] });
        expect(text(html)).toBe(`${now}${final}`);
        expect(html).toContain(`aria-label="${label}"`);
        const badge = renderToStaticMarkup(createElement(OutcomeBadgeView, { outcome: outcomeBadge(replay.result, replay.status) }));
        expect(text(badge)).toBe(word);
      });
    }
  }
});
