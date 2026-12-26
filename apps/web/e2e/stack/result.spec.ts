import { expect, type Page, test } from "@playwright/test";

import { apiExamples } from "../../src/lib/api/examples.gen";
import { fakeApi, ok } from "./fake-api";
import { shot } from "./shot";

const result = (page: Page) => page.getByRole("dialog", { name: /승리!|패배/ });
const REASON = "Elo는 랠리마다 매겨요. 이겨도 내 Elo로 기대한 점수보다 적게 따면 내려가요";

/** 가만히 서서 끝까지 진다. 결과 카드는 서버가 준 결과로 바뀐다. 시계를 빨리 돌려 기다리지 않는다. */
async function finishMatch(page: Page) {
  await page.clock.install();
  await page.goto("/play?opponent=volley-easy");
  await expect(page.getByRole("img", { name: "게임 코트" })).toBeVisible();
  await expect(async () => {
    await page.clock.runFor(10_000);
    await expect(page.getByRole("dialog").first()).toBeVisible({ timeout: 100 });
  }).toPass({ timeout: 40_000 });
}

// #111: #101의 사례(936 상대에게 15:13 승리, 1000 → 988)를 서버 응답으로 준다. 값은 합성이다.
const WIN_WITH_DROP = {
  ...apiExamples.submitMatchResult["200"].member_win,
  record: { ...apiExamples.submitMatchResult["200"].member_win.record, user_score: 15, ai_score: 13 },
  elo: { before: 1000, after: 988, delta: -12 },
};

for (const [name, width, height] of [
  ["wide", 1280, 822],
  ["narrow", 375, 739],
] as const) {
  test(`${name}: 이긴 판에서 Elo가 내려가면 결과 카드에 이유를 보인다(#111)`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await fakeApi(page, "member", { "POST /result": ok(WIN_WITH_DROP) });
    await finishMatch(page);
    await expect(result(page)).toContainText("승리!");
    await expect(result(page)).toContainText("내 Elo 1000 → 988 (-12)");
    await expect(result(page)).toContainText(REASON);
    await shot(page, `web-111-r01-win-elo-drop-${name}`);
  });
}

test("이겨서 Elo가 오르면 이유를 보이지 않는다", async ({ page }) => {
  await fakeApi(page, "member");
  await finishMatch(page);
  await expect(result(page)).toContainText("내 Elo 1180 → 1196 (+16)");
  await expect(result(page)).not.toContainText(REASON);
});

// #111: 진 판에서 Elo가 오른 경우를 서버 응답으로 준다. 값은 합성이고, 화면의 상대(아기 고양이, 고정 Elo 936)와 맞춘다.
// 12:15 패: K=4, E = 0.2664, nE = 7.19 < w = 12 → 760 → 779(+19).
const LOSS_WITH_RISE = {
  ...apiExamples.submitMatchResult["200"].member_win,
  result: "loss",
  record: { ...apiExamples.submitMatchResult["200"].member_win.record, won: false, user_score: 12, ai_score: 15 },
  elo: { before: 760, after: 779, delta: 19 },
};
// 9:5에서 포기: 서버는 status forfeit, result loss로 주고 Elo는 9:15로 센다. nE = 6.39 < w = 9 → 760 → 770(+10).
const FORFEIT_WITH_RISE = {
  ...apiExamples.submitMatchResult["200"].member_forfeit,
  record: { ...apiExamples.submitMatchResult["200"].member_forfeit.record, user_score: 9, ai_score: 5 },
  elo: { before: 760, after: 770, delta: 10 },
};
const LOSS_REASON = "Elo는 랠리마다 매겨요. 져도 내 Elo로 기대한 점수보다 많이 따면 올라요";

for (const [name, width, height] of [
  ["wide", 1280, 822],
  ["narrow", 375, 739],
] as const) {
  test(`${name}: 진 판에서 Elo가 오르면 결과 카드에 이유를 보인다(#111)`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await fakeApi(page, "member", { "POST /result": ok(LOSS_WITH_RISE) });
    await finishMatch(page);
    await expect(result(page)).toContainText("패배");
    await expect(result(page)).toContainText("내 Elo 760 → 779 (+19)");
    await expect(result(page)).toContainText(LOSS_REASON);
    await expect(result(page)).not.toContainText(REASON);
    await shot(page, `web-111-r01-loss-elo-rise-${name}`);
  });
}

test("포기한 판에서도 Elo가 오르면 결과 카드에 이유를 보인다(#111)", async ({ page }) => {
  await fakeApi(page, "member", { "POST /result": ok(FORFEIT_WITH_RISE) });
  await finishMatch(page);
  await expect(result(page)).toContainText("패배");
  await expect(result(page)).toContainText("내 Elo 760 → 770 (+10)");
  await expect(result(page)).toContainText(LOSS_REASON);
});
