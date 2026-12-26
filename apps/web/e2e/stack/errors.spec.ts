import { expect, type Page, test } from "@playwright/test";

import { RULES_VERSION } from "../../../../packages/game-core-ts/src/index.ts";
import { apiExamples } from "../../src/lib/api/examples.gen";
import { error, fakeApi, ok } from "./fake-api";
import { shot } from "./shot";
import { useSyntheticGoogle } from "./synthetic-google";

const login = (page: Page) => page.getByRole("dialog", { name: "로그인" });
const result = (page: Page) => page.getByRole("dialog", { name: /승리!|패배/ });
const pause = (page: Page) => page.getByRole("dialog", { name: "일시정지" });
const pending = (page: Page) => page.evaluate(() => JSON.parse(localStorage.getItem("gc.pending_results") ?? "[]").length);
const EXPIRED = "로그인이 만료됐어요. 다시 로그인해 주세요";

/** 가만히 서서 끝까지 진다. 시계를 빨리 돌려 기다리지 않는다. */
async function loseMatch(page: Page) {
  await page.clock.install();
  await page.goto("/play?opponent=volley-easy");
  await expect(page.getByRole("img", { name: "게임 코트" })).toBeVisible();
  await expect(async () => {
    await page.clock.runFor(10_000);
    await expect(page.getByRole("dialog").first()).toBeVisible({ timeout: 100 });
  }).toPass({ timeout: 40_000 });
}

test.describe("불러오기", () => {
  test("서버 오류면 다시 시도로 회복한다", async ({ page }) => {
    let broken = true;
    const flaky = (body: unknown) => () => (broken ? error(500, "INTERNAL_ERROR") : ok(body));
    await fakeApi(page, "member", {
      "GET /me/stats": flaky(apiExamples.getMyStats["200"].active),
      "GET /me/matches": flaky(apiExamples.listMyMatches["200"].page),
    });
    await page.goto("/records");
    await expect(page.getByRole("alert").filter({ hasText: "불러오지 못했어요" })).toHaveCount(2);
    await shot(page, "s01-error");
    broken = false;
    for (const left of [1, 0]) {
      await page.getByRole("button", { name: "다시 시도" }).first().click();
      await expect(page.getByRole("button", { name: "다시 시도" })).toHaveCount(left);
    }
    await expect(page.getByRole("table")).toBeVisible();
  });

  test("연결이 끊겨 로그인 상태를 모르면 게스트로 단정하지 않는다", async ({ page }) => {
    await fakeApi(page, "member", { "GET /me": ({ count }) => (count === 1 ? "offline" : ok(apiExamples.getMe["200"].with_nickname)) });
    await page.goto("/records");
    await expect(page.getByText("전적은 로그인하면 저장돼요")).toHaveCount(0);
    await page.getByRole("button", { name: "다시 시도" }).click();
    await expect(page.getByRole("table")).toBeVisible();
  });

  test("더 보기가 실패하면 받은 목록을 두고 그 자리에서 다시 시도한다", async ({ page }) => {
    const first = apiExamples.listMyMatches["200"].page;
    const next = { items: [{ ...first.items[0], match_id: "c7a4e210-0000-4000-8000-00000000e2e1" }], next_cursor: null };
    let offline = true;
    await fakeApi(page, "member", {
      "GET /me/matches": ({ query }) => (query.get("cursor") === null ? ok({ ...first, next_cursor: "c1" }) : offline ? "offline" : ok(next)),
    });
    await page.goto("/records");
    const rows = page.getByRole("table").getByRole("row");
    await page.getByRole("button", { name: "더 보기" }).click();
    await expect(page.getByRole("alert").filter({ hasText: "불러오지 못했어요" })).toBeVisible();
    await expect(rows).toHaveCount(first.items.length + 1);
    offline = false;
    await page.getByRole("button", { name: "다시 시도" }).click();
    await expect(rows).toHaveCount(first.items.length + 2);
    await expect(page.getByRole("button", { name: "더 보기" })).toHaveCount(0);
  });

  test("빈 목록이면 빈 상태를 보인다", async ({ page }) => {
    await fakeApi(page, "member", {
      "GET /me/stats": ok(apiExamples.getMyStats["200"].no_matches),
      "GET /me/matches": ok(apiExamples.listMyMatches["200"].empty),
      "GET /leaderboard": ok(apiExamples.getLeaderboard["200"].empty),
      "GET /leaderboard/me": ok(apiExamples.getMyLeaderboardCard["200"].unranked),
    });
    await page.goto("/records");
    await expect(page.getByText("아직 경기가 없어요. 첫 판을 해 보세요")).toBeVisible();
    await page.goto("/leaderboard");
    await expect(page.getByText("아직 순위가 없어요").first()).toBeVisible();
  });

  test("없는 리플레이와 규칙 버전이 다른 리플레이는 볼 수 없다고 알린다", async ({ page }) => {
    const view = apiExamples.getMyMatchReplay["200"].replay;
    const otherRules = { ...view, replay: { ...view.replay, rules_version: RULES_VERSION + 1 } };
    await fakeApi(page, "member", {
      "GET /replay": ({ count }) => (count === 1 ? error(404, "NOT_FOUND") : ok(otherRules)),
    });
    for (let i = 0; i < 2; i += 1) {
      await page.goto("/records/c7a4e210-0000-4000-8000-000000001001/replay");
      await expect(page.getByText("볼 수 없는 리플레이예요")).toBeVisible();
    }
  });
});

test.describe("로그인", () => {
  test("회원 화면에서 만료되면 안내하고, 다시 로그인하면 이어서 불러온다", async ({ page, context }) => {
    await useSyntheticGoogle(context, "e2e");
    let expired = true;
    await fakeApi(page, "member", {
      "GET /me/stats": () => (expired ? error(401, "UNAUTHORIZED") : ok(apiExamples.getMyStats["200"].active)),
      "POST /auth/google": () => {
        expired = false;
        return ok(apiExamples.loginWithGoogle["200"].returning_user);
      },
    });
    await page.goto("/records");
    await expect(login(page)).toContainText(EXPIRED);
    await shot(page, "l01-expired");
    await login(page).getByRole("button", { name: "구글로 계속하기" }).click();
    await expect(login(page)).toHaveCount(0);
    await expect(page.getByRole("table")).toBeVisible();
  });

  test("앱을 열 때의 401은 만료 안내 없이 게스트다", async ({ page }) => {
    await fakeApi(page, "guest");
    await page.goto("/");
    await expect(page.getByRole("button", { name: "구글로 로그인" })).toBeVisible();
    await expect(login(page)).toHaveCount(0);
  });

  test("숨긴 동안 만료되면, 보관한 회원 결과가 있을 때 다시 보일 때 만료 안내를 연다(#104)", async ({ page }) => {
    let expired = false;
    const member = apiExamples.getMe["200"].with_nickname;
    await fakeApi(page, "member", { "GET /me": () => (expired ? error(401, "UNAUTHORIZED") : ok(member)) });
    // 저장하지 못한 이 회원의 결과 하나(합성). 다시 보낼 때가 아직 안 돼 열 때 보내지 않는다.
    const entry = {
      game_id: "volleyball",
      match_id: "c7a4e210-0000-4000-8000-0000000104e2",
      owner: "member",
      user_id: member.user_id,
      body: { end_reason: "completed", rules_version: RULES_VERSION, replay: { game_id: "volleyball", version: 2, rules_version: RULES_VERSION, seed: 7, inputs: "AA==" } },
      saved_at: new Date().toISOString(),
      retry_at: new Date(Date.now() + 60 * 60_000).toISOString(),
    };
    await page.addInitScript((value) => localStorage.setItem("gc.pending_results", value), JSON.stringify([entry]));
    await page.goto("/");
    await expect(page.getByRole("button", { name: "구글로 로그인" })).toHaveCount(0);

    expired = true;
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await expect(login(page)).toContainText(EXPIRED);
    await shot(page, "web-104-l01-hidden-expired");
    expect(await pending(page)).toBe(1);

    await login(page).getByRole("button", { name: "취소" }).click();
    await expect(page.getByRole("button", { name: "구글로 로그인" })).toBeVisible();
    expect(await pending(page)).toBe(1);
  });

  test("숨긴 동안 만료돼도 보관한 결과가 없으면 앱을 열 때처럼 안내 없이 게스트다", async ({ page }) => {
    let expired = false;
    await fakeApi(page, "member", { "GET /me": () => (expired ? error(401, "UNAUTHORIZED") : ok(apiExamples.getMe["200"].with_nickname)) });
    await page.goto("/");
    await expect(page.getByRole("button", { name: "구글로 로그인" })).toHaveCount(0);
    expired = true;
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await expect(page.getByRole("button", { name: "구글로 로그인" })).toBeVisible();
    await expect(login(page)).toHaveCount(0);
  });

  test("로그인에 실패하거나 너무 잦으면 창에 알린다", async ({ page, context }) => {
    await useSyntheticGoogle(context, "e2e");
    await fakeApi(page, "guest", {
      "POST /auth/google": ({ count }) => (count === 1 ? error(401, "INVALID_CREDENTIALS") : error(429, "RATE_LIMITED")),
    });
    await page.goto("/");
    await page.getByRole("button", { name: "구글로 로그인" }).click();
    const button = login(page).getByRole("button", { name: "구글로 계속하기" });
    await button.click();
    await expect(login(page).getByRole("alert")).toHaveText("로그인하지 못했어요. 다시 시도해 주세요");
    await button.click();
    await expect(login(page).getByRole("alert")).toHaveText("잠시 후 다시 시도해 주세요");
  });

  test("구글을 불러오지 못하면 창에 알린다", async ({ page, context }) => {
    await context.route("https://accounts.google.com/**", (route) => route.abort());
    await fakeApi(page, "guest");
    await page.goto("/");
    await page.getByRole("button", { name: "구글로 로그인" }).click();
    await login(page).getByRole("button", { name: "구글로 계속하기" }).click();
    await expect(login(page).getByRole("alert")).toHaveText("로그인하지 못했어요. 다시 시도해 주세요");
  });

  test("로그아웃 응답이 없어도 게스트가 되고 다시 열어도 그대로다", async ({ page }) => {
    const calls = await fakeApi(page, "member", { "POST /auth/logout": "offline" });
    await page.goto("/");
    await page.getByRole("button", { name: /^내 계정/ }).click();
    await page.getByRole("menuitem", { name: "로그아웃" }).click();
    await expect(page.getByRole("button", { name: "로그인", exact: true })).toBeVisible();
    await page.reload();
    await expect(page.getByRole("button", { name: "로그인", exact: true })).toBeVisible();
    await expect.poll(() => calls.filter((c) => c === "POST /auth/logout").length).toBe(2);
    expect(calls.filter((c) => c === "GET /me")).toHaveLength(1);
  });

  test("가데이터 주소를 붙여도 회원 화면이 나오지 않는다", async ({ page }) => {
    await fakeApi(page, "guest");
    await page.goto("/records?as=member");
    await expect(page.getByText("전적은 로그인하면 저장돼요")).toBeVisible();
  });
});

test.describe("경기", () => {
  test("Esc로 멈췄다가 Esc로 이어 한다", async ({ page }) => {
    await fakeApi(page, "guest");
    await page.goto("/play?opponent=volley-easy");
    await expect(page.getByText("불러오는 중")).toHaveCount(0);
    for (let i = 0; i < 2; i += 1) {
      await page.keyboard.press("Escape");
      await expect(pause(page)).toBeVisible();
      await page.keyboard.press("Escape");
      await expect(pause(page)).toHaveCount(0);
      await page.waitForTimeout(300);
      await expect(pause(page)).toHaveCount(0);
    }
  });

  test("시작하지 못하면 다시 시도하거나 홈으로 간다", async ({ page }) => {
    await fakeApi(page, "guest", {
      "POST /matches": ({ count }) =>
        count === 1 ? error(500, "INTERNAL_ERROR") : error(429, "RATE_LIMITED"),
    });
    await page.goto("/play?opponent=volley-easy");
    const alert = page.getByRole("alert").filter({ hasText: /./ });
    await expect(alert).toContainText("불러오지 못했어요");
    await shot(page, "g01-start-failed");
    await alert.getByRole("button", { name: "다시 시도" }).click();
    await expect(alert).toContainText("잠시 후 다시 시도해 주세요");
    await alert.getByRole("button", { name: "홈으로" }).click();
    await expect(page).toHaveURL(/\/$/);
  });

  test("배포에서 빠진 상대면 목록을 다시 받아 시작한다", async ({ page }) => {
    const calls = await fakeApi(page, "guest", {
      "POST /matches": ({ count }) => (count === 1 ? error(422, "VALIDATION_ERROR", { opponent_id: "UNKNOWN" }) : error(500, "INTERNAL_ERROR")),
    });
    await page.goto("/play?opponent=volley-easy");
    const lists = () => calls.filter((c) => c === "GET /opponents").length;
    const retry = page.getByRole("button", { name: "다시 시도" });
    await expect(retry).toBeVisible();
    const before = lists();
    await retry.click();
    await expect.poll(lists).toBeGreaterThan(before);
  });

  test("저장에 실패하면 결과를 보관하고 다시 시도로 저장한다", async ({ page }) => {
    await fakeApi(page, "member", {
      "POST /result": ({ count }) => (count === 1 ? "offline" : ok(apiExamples.submitMatchResult["200"].member_win)),
    });
    await loseMatch(page);
    // 승패와 점수는 저장을 기다리지 않는다
    await expect(result(page).getByLabel(/^최종 점수/)).toContainText("15");
    await expect(result(page).getByRole("alert")).toContainText("기록을 저장하지 못했어요");
    expect(await pending(page)).toBe(1);
    await shot(page, "r01-save-failed");
    await result(page).getByRole("button", { name: "다시 시도" }).click();
    await expect(result(page)).toContainText("내 Elo");
    expect(await pending(page)).toBe(0);
  });

  test("500이면 보관했다가 새로 고친 뒤 다시 보낸다", async ({ page }) => {
    const calls = await fakeApi(page, "guest", {
      "POST /result": ({ count }) => (count === 1 ? error(500, "INTERNAL_ERROR") : ok(apiExamples.submitMatchResult["200"].guest_completed)),
    });
    await loseMatch(page);
    await expect(result(page).getByRole("alert")).toContainText("기록을 저장하지 못했어요");
    await page.reload();
    await expect.poll(() => pending(page)).toBe(0);
    expect(calls.filter((c) => c === "POST /result")).toHaveLength(2);
  });

  test("429면 Retry-After가 끝날 때까지 새로 고쳐도 기다렸다가 저절로 저장한다", async ({ page }) => {
    const calls = await fakeApi(page, "guest", {
      "POST /result": ({ count }) =>
        count === 1
          ? { ...error(429, "RATE_LIMITED"), headers: { "Retry-After": "600" } }
          : ok(apiExamples.submitMatchResult["200"].guest_completed),
    });
    const sent = () => calls.filter((c) => c === "POST /result").length;
    await loseMatch(page);
    const alert = result(page).getByRole("alert");
    await expect(alert).toContainText("잠시 후 다시 시도해 주세요");
    await expect(alert.getByRole("button", { name: "다시 시도" })).toHaveAttribute("aria-disabled", "true");
    await alert.getByRole("button", { name: "다시 시도" }).click({ force: true });
    await shot(page, "r01-rate-limited");
    await page.goto("/");
    await expect(page.getByRole("button", { name: "구글로 로그인" })).toBeVisible();
    await page.clock.runFor(60_000);
    expect(sent()).toBe(1);
    expect(await pending(page)).toBe(1);
    await page.clock.fastForward(600_000);
    await expect.poll(() => pending(page)).toBe(0);
    expect(sent()).toBe(2);
  });

  test("게스트 결과가 429로 기다리는 중에 로그인하면 저장되지 않았다고 한 번만 알린다", async ({ page, context }) => {
    await useSyntheticGoogle(context, "e2e");
    const calls = await fakeApi(page, "guest", {
      "POST /result": { ...error(429, "RATE_LIMITED"), headers: { "Retry-After": "600" } },
    });
    await loseMatch(page);
    await expect(result(page).getByRole("alert")).toContainText("잠시 후 다시 시도해 주세요");
    await result(page).getByRole("button", { name: "구글로 로그인" }).click();
    await login(page).getByRole("button", { name: "구글로 계속하기" }).click();
    await expect(login(page)).toContainText("로그인 전 경기 결과 1건은 저장되지 않았어요");
    expect(await pending(page)).toBe(0);
    await shot(page, "l01-guest-results-lost");
    await login(page).getByRole("button", { name: "확인" }).click();
    await expect(login(page)).toHaveCount(0);
    await expect(result(page).getByRole("alert")).toContainText("기록을 저장하지 못했어요");
    await expect(result(page).getByRole("alert").getByRole("button")).toHaveCount(0);
    expect(calls.filter((c) => c === "POST /result")).toHaveLength(1);
    await page.reload();
    await expect(login(page)).toHaveCount(0);
  });

  test("경기 중 만료: 결과 위에 로그인 창을 열고, 다시 로그인하면 저절로 저장한다", async ({ page, context }) => {
    await useSyntheticGoogle(context, "e2e");
    await fakeApi(page, "member", {
      "POST /result": ({ count }) => (count === 1 ? error(401, "UNAUTHORIZED") : ok(apiExamples.submitMatchResult["200"].member_win)),
    });
    await loseMatch(page);
    await expect(login(page)).toContainText(EXPIRED);
    await shot(page, "r01-expired");
    await login(page).getByRole("button", { name: "구글로 계속하기" }).click();
    await expect(result(page)).toContainText("내 Elo");
    expect(await pending(page)).toBe(0);
  });

  test("경기 중 만료: 취소하면 결과를 보관하고 다음 로그인을 기다린다", async ({ page }) => {
    await fakeApi(page, "member", { "POST /result": error(401, "UNAUTHORIZED") });
    await loseMatch(page);
    await login(page).getByRole("button", { name: "취소" }).click();
    await expect(result(page)).toContainText("다음 로그인 때 기록이 저장돼요");
    expect(await pending(page)).toBe(1);
  });

  for (const [name, reply, message, button] of [
    ["규칙 버전이 다르면(409) 새로 고침을 안내하고 보관한 결과를 지운다", error(409, "RULES_OUTDATED"), "새 버전이 나왔어요. 새로 고침해 주세요", "새로 고침"],
    ["리플레이가 거부되면(422) 다시 시도 없이 알리고 보관한 결과를 지운다", error(422, "REPLAY_REJECTED", { replay: "MISMATCH" }), "기록을 저장하지 못했어요", null],
  ] as const) {
    test(`${name}`, async ({ page }) => {
      await fakeApi(page, "member", { "POST /result": reply });
      await loseMatch(page);
      const alert = result(page).getByRole("alert");
      await expect(alert).toContainText(message);
      await expect(alert.getByRole("button")).toHaveText(button ? [button] : []);
      expect(await pending(page)).toBe(0);
    });
  }

  test("회원이 처음부터 다시 하면 확인을 받고 포기를 저장한 뒤 새 경기를 연다", async ({ page }) => {
    const reasons: unknown[] = [];
    const calls = await fakeApi(page, "member", {
      "POST /result": ({ body }) => {
        reasons.push((body as { end_reason: string }).end_reason);
        return ok(apiExamples.submitMatchResult["200"].member_win);
      },
    });
    await page.goto("/play?opponent=volley-easy");
    await expect(page.getByText("불러오는 중")).toHaveCount(0);
    await page.keyboard.press("Escape");
    await pause(page).getByRole("button", { name: "처음부터 다시" }).click();
    await page.getByRole("button", { name: "포기하고 다시 시작" }).click();
    await expect.poll(() => calls.filter((c) => c === "POST /matches").length).toBe(2);
    expect(reasons).toEqual(["forfeit"]);
  });
});
