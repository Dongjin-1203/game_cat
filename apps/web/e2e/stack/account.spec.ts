import { type APIRequestContext, type Browser, type BrowserContext, expect, type Page, test } from "@playwright/test";

import { apiExamples } from "../../src/lib/api/examples.gen";
import type { MyMatchList, User } from "../../src/lib/api/types";
import { error, fakeApi } from "./fake-api";
import { shot } from "./shot";
import { newAccount, useSyntheticGoogle as fakeGoogle } from "./synthetic-google";

// A-01 기록 삭제·계정 삭제. 앞은 실제 API·DB에 합성 회원 두 명을 만들어 한 명만 지우고, 뒤는 실제 클라이언트의 실패 처리를 본다.

const GAME = "/api/v1/games/volleyball";
const MISMATCH = "다른 계정으로 로그인되어 있어 삭제하지 않았어요. 창을 닫고 계정을 확인해 주세요";
const PENDING = "gc.pending_results";
const dialog = (page: Page, name: string) => page.getByRole("dialog", { name });
const accountButton = (page: Page) => page.getByRole("button", { name: /^내 계정/ });
const pendingIds = (page: Page) =>
  page.evaluate((key) => (JSON.parse(localStorage.getItem(key) ?? "[]") as { match_id: string }[]).map((e) => e.match_id), PENDING);

/** 저장을 기다리는 결과. 서버에 보내지 않게 다시 보낼 시각을 뒤로 미뤄 둔다. */
async function keepPending(page: Page, entries: { match_id: string; user_id: string }[]) {
  const now = Date.now();
  const rest = {
    game_id: "volleyball", owner: "member", saved_at: new Date(now).toISOString(), retry_at: new Date(now + 3_600_000).toISOString(),
    body: { end_reason: "completed", rules_version: 3, replay: { game_id: "volleyball", version: 2, rules_version: 3, seed: 1, inputs: "AA==" } },
  };
  await page.evaluate(([key, value]) => localStorage.setItem(key, value), [PENDING, JSON.stringify(entries.map((e) => ({ ...rest, ...e })))]);
}

/** 삭제 단추를 누르고 확인 창에서 한 번 더 누른다. */
async function requestDeletion(page: Page, action: "기록 삭제" | "계정 삭제", capture?: string) {
  await page.getByRole("main").getByRole("button", { name: action }).click();
  const confirm = dialog(page, action === "기록 삭제" ? "기록을 삭제할까요?" : "계정을 삭제할까요?");
  await expect(confirm.getByRole("button", { name: "취소" })).toBeFocused();
  if (capture) await shot(page, capture);
  await confirm.getByRole("button", { name: action }).click();
  return confirm;
}

test.describe("실제 API", () => {
  async function newMember(browser: Browser) {
    const { account, nickname } = newAccount();
    /** 새 브라우저에서 로그인한다. `context`를 주면 그 브라우저의 새 탭에서 한다. */
    const signIn = async (context?: BrowserContext) => {
      context ??= await browser.newContext();
      await fakeGoogle(context, account);
      const page = await context.newPage();
      await page.goto("/");
      await page.getByRole("button", { name: "로그인", exact: true }).click();
      await dialog(page, "로그인").getByRole("button", { name: "구글로 계속하기" }).click();
      return page;
    };
    const page = await signIn();
    const naming = dialog(page, "닉네임 정하기");
    await naming.getByLabel("닉네임").fill(nickname);
    await naming.getByRole("button", { name: "시작하기" }).click();
    await expect(accountButton(page)).toContainText(nickname);
    const me = (await (await page.request.get("/api/v1/me")).json()) as User;
    return { page, nickname, signIn, userId: me.user_id };
  }

  /** 시작하고 바로 포기한다. 패배로 저장되고, 5경기부터 리더보드에 오른다. */
  async function forfeit(page: Page, times: number) {
    for (let i = 0; i < times; i += 1) {
      await page.goto("/play?opponent=volley-easy");
      await expect(page.getByRole("img", { name: "게임 코트" })).toBeVisible();
      await expect(page.getByRole("status")).toHaveCount(0);
      await page.waitForTimeout(300);
      await page.keyboard.press("Escape");
      const saved = page.waitForResponse((r) => r.url().endsWith("/result"));
      await page.getByRole("button", { name: "경기 포기하고 홈으로" }).click();
      expect((await saved).status()).toBe(200);
      await expect(page).toHaveURL(/\/$/);
    }
  }

  const listMatches = async (request: APIRequestContext) =>
    ((await (await request.get(`${GAME}/me/matches?limit=20`)).json()) as MyMatchList).items;

  /** 그 회원이 자기 것으로 볼 수 있는 모든 것. 순위는 다른 회원이 빠지면 바뀌므로 넣지 않는다. */
  async function everything(request: APIRequestContext) {
    const matches = await listMatches(request);
    const replays = await Promise.all(matches.map(async (m) => (await request.get(`${GAME}/me/matches/${m.match_id}/replay`)).json()));
    const [me, stats] = await Promise.all(["/api/v1/me", `${GAME}/me/stats`].map(async (url) => (await request.get(url)).json()));
    return { me, stats, matches, replays };
  }

  test("한 회원이 기록과 계정을 지워도 다른 회원은 그대로다", async ({ browser }) => {
    test.setTimeout(240_000);
    const [mine, other] = await Promise.all([newMember(browser), newMember(browser)]);
    const { page } = mine;
    const second = await mine.signIn();
    await expect(accountButton(second)).toContainText(mine.nickname);
    await Promise.all([forfeit(page, 5), forfeit(other.page, 5)]);
    const before = await everything(other.page.request);
    expect(before.matches).toHaveLength(5);
    const [deleted] = await listMatches(page.request);

    const onLeaderboard = async (nickname: string, count: number) => {
      await other.page.goto("/leaderboard");
      await expect(other.page.getByRole("row", { name: new RegExp(other.nickname) })).toHaveCount(1);
      await expect(other.page.getByRole("row", { name: new RegExp(nickname) })).toHaveCount(count);
    };
    await onLeaderboard(mine.nickname, 1);

    // 기록 삭제: 계정은 남고 전적·리플레이·리더보드에서 빠진다
    await accountButton(page).click();
    await shot(page, "web-50-a01-menu");
    await page.getByRole("menuitem", { name: "계정 관리" }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("계정 관리");
    await shot(page, "web-50-a01-account");
    await keepPending(page, [{ match_id: "mine", user_id: mine.userId }, { match_id: "other", user_id: other.userId }]);
    await requestDeletion(page, "기록 삭제", "web-50-a01-confirm-records");
    const done = dialog(page, "기록을 삭제했어요");
    await expect(done).toBeVisible();
    await shot(page, "web-50-a01-done-records");
    await done.getByRole("button", { name: "확인" }).click();
    expect(await pendingIds(page)).toEqual(["other"]);
    expect(await listMatches(page.request)).toEqual([]);
    expect((await page.request.get(`${GAME}/me/matches/${deleted.match_id}/replay`)).status()).toBe(404);
    await page.getByRole("link", { name: "전적" }).click();
    await expect(page.getByText("아직 경기가 없어요. 첫 판을 해 보세요")).toBeVisible();
    await expect(accountButton(page)).toContainText(mine.nickname);
    await onLeaderboard(mine.nickname, 0);
    expect(await everything(other.page.request)).toEqual(before);

    // 계정 삭제: 새로 쌓은 기록까지 지우고 게스트로 홈에 간다. 다른 기기의 로그인도 끊긴다
    await forfeit(page, 1);
    await page.goto("/account");
    await keepPending(page, [{ match_id: "mine", user_id: mine.userId }, { match_id: "other", user_id: other.userId }]);
    await requestDeletion(page, "계정 삭제", "web-50-a01-confirm-account");
    const goodbye = dialog(page, "계정을 삭제했어요");
    await expect(goodbye).toBeVisible();
    await expect(page).toHaveURL(/\/$/);
    await shot(page, "web-50-h01-done-account");
    await goodbye.getByRole("button", { name: "확인" }).click();
    await expect(page.getByRole("button", { name: "로그인", exact: true })).toBeVisible();
    expect(await pendingIds(page)).toEqual(["other"]);
    await expect.poll(() => page.evaluate(() => localStorage.getItem("gc.logged_out"))).toBeNull();
    for (const { request } of [page, second]) expect((await request.get("/api/v1/me")).status()).toBe(401);
    expect(await everything(other.page.request)).toEqual(before);

    // 같은 구글 계정으로 다시 로그인하면 새 회원이다
    const again = await mine.signIn();
    await expect(dialog(again, "닉네임 정하기")).toBeVisible();
    const me = (await (await again.request.get("/api/v1/me")).json()) as User;
    expect(me).toMatchObject({ nickname: null });
    expect(me.user_id).not.toBe(mine.userId);
    // 닉네임 전 회원도 계정 화면에서 지울 수 있다. 남는 합성 회원은 다른 회원 하나뿐이다.
    // 서버는 지웠는데 응답만 끊겨도 다시 확인해 완료로 알린다
    await again.goto("/account");
    await again.route("**/api/v1/me", async (route) => {
      if (route.request().method() !== "DELETE") return route.continue();
      expect((await route.fetch()).status()).toBe(204);
      await route.abort("connectionreset");
    });
    await requestDeletion(again, "계정 삭제");
    await expect(dialog(again, "계정을 삭제했어요")).toBeVisible();
    expect(await everything(other.page.request)).toEqual(before);
  });

  test("삭제를 보내는 순간 다른 탭에서 계정이 바뀌면 어느 계정도 지우지 않는다", async ({ browser }) => {
    test.setTimeout(240_000);
    const [mine, other] = await Promise.all([newMember(browser), newMember(browser)]);
    await Promise.all([forfeit(mine.page, 1), forfeit(other.page, 1)]);
    // 계정마다 따로 로그인한 브라우저로 서버에 남은 것을 본다
    const watch = await mine.signIn();
    await expect(accountButton(watch)).toContainText(mine.nickname);
    const before = [await everything(watch.request), await everything(other.page.request)];

    for (const [action, path] of [["기록 삭제", "/games/volleyball/me/matches"], ["계정 삭제", "/me"]] as const) {
      const page = await mine.signIn();
      await expect(accountButton(page)).toContainText(mine.nickname);
      await page.goto("/account");
      await expect(page.getByRole("main")).toContainText(mine.nickname);
      await keepPending(page, [{ match_id: "mine", user_id: mine.userId }, { match_id: "other", user_id: other.userId }]);

      // 이 탭의 GET /me 확인은 끝났고 DELETE는 아직 서버에 가지 않은 때, 다른 탭에서 로그아웃하고 다른 회원으로 로그인한다
      const sent: unknown[] = [];
      await page.route(`**/api/v1${path}`, async (route) => {
        if (route.request().method() !== "DELETE") return route.continue();
        sent.push(route.request().postDataJSON());
        const tab = await page.context().newPage();
        await tab.goto("/");
        await accountButton(tab).click();
        await tab.getByRole("menuitem", { name: "로그아웃" }).click();
        await expect(tab.getByRole("button", { name: "로그인", exact: true })).toBeVisible();
        await expect.poll(() => tab.evaluate(() => localStorage.getItem("gc.logged_out"))).toBeNull();
        await expect(accountButton(await other.signIn(page.context()))).toContainText(other.nickname);
        await route.continue();
      });
      const answered = page.waitForResponse((r) => r.request().method() === "DELETE", { timeout: 60_000 });
      const confirm = await requestDeletion(page, action);
      const answer = await answered;
      expect(answer.status()).toBe(409);
      expect(await answer.json()).toMatchObject({ code: "ACCOUNT_MISMATCH" });
      expect(sent).toEqual([{ confirm: true, user_id: mine.userId }]);
      await expect(confirm.getByRole("alert")).toHaveText(MISMATCH);
      await shot(page, action === "기록 삭제" ? "web-50-a01-error-mismatch-records" : "web-50-a01-error-mismatch-account");

      // 창을 닫으면 지금 계정이 보인다. 보관한 결과와 두 회원의 기록은 그대로다
      await confirm.getByRole("button", { name: "취소" }).click();
      await expect(page.getByRole("main")).toContainText(other.nickname);
      expect(await pendingIds(page)).toEqual(["mine", "other"]);
      expect([await everything(watch.request), await everything(other.page.request)]).toEqual(before);
      await page.context().close();
    }
  });
});

test.describe("실패 처리", () => {
  const ME = apiExamples.getMe["200"].with_nickname;
  const RELOAD = "삭제하지 못했어요. 새로 고침한 뒤 다시 시도해 주세요";
  const RETRY = "삭제하지 못했어요. 다시 시도해 주세요";
  const UNCONFIRMED = "삭제됐는지 확인하지 못했어요. 새로 고침해서 계정과 기록이 남아 있는지 확인해 주세요";
  const open = async (page: Page, overrides: Parameters<typeof fakeApi>[2]) => {
    const calls = await fakeApi(page, "member", overrides);
    await page.goto("/account");
    await expect(accountButton(page)).toBeVisible();
    await keepPending(page, [{ match_id: "mine", user_id: ME.user_id }]);
    return calls;
  };

  for (const [name, reply, message] of [
    ["429", error(429, "RATE_LIMITED"), "잠시 후 다시 시도해 주세요"],
    ["500", error(500, "INTERNAL_ERROR"), RETRY],
    ["연결 끊김", "offline", UNCONFIRMED],
    ["404", error(404, "NOT_FOUND"), RELOAD],
    ["422", error(422, "VALIDATION_ERROR", { confirm: "REQUIRED" }), RELOAD],
    ["409 계정 불일치", error(409, "ACCOUNT_MISMATCH"), MISMATCH],
  ] as const) {
    test(`${name}: 창 안에 알리고 다시 누를 수 있다`, async ({ page }) => {
      const calls = await open(page, { "DELETE /me/matches": reply, "DELETE /me": reply });
      for (const action of ["기록 삭제", "계정 삭제"] as const) {
        const confirm = await requestDeletion(page, action);
        await expect(confirm.getByRole("alert")).toHaveText(message);
        if (name === "429" && action === "기록 삭제") await shot(page, "web-50-a01-error-429");
        if (name === "연결 끊김" && action === "계정 삭제") await shot(page, "web-50-a01-error-unconfirmed");
        await expect(confirm.getByRole("button", { name: action })).not.toHaveAttribute("aria-busy", "true");
        await confirm.getByRole("button", { name: "취소" }).click();
        await expect(confirm).toHaveCount(0);
      }
      expect(calls.filter((c) => c.startsWith("DELETE"))).toEqual(["DELETE /me/matches", "DELETE /me"]);
      expect(await pendingIds(page)).toEqual(["mine"]);
      await expect(accountButton(page)).toBeVisible();
    });
  }

  test("401: 확인 창을 닫고 로그인 만료를 알린다", async ({ page }) => {
    await open(page, { "DELETE /me": error(401, "UNAUTHORIZED") });
    await requestDeletion(page, "계정 삭제");
    await expect(dialog(page, "로그인")).toContainText("로그인이 만료됐어요");
    await expect(dialog(page, "계정을 삭제할까요?")).toHaveCount(0);
    expect(await pendingIds(page)).toEqual(["mine"]);
  });

  test("다른 탭에서 계정이 바뀌었으면 삭제 요청을 보내지 않는다", async ({ page }) => {
    let user = ME;
    const calls = await open(page, { "GET /me": () => ({ status: 200, body: user }) });
    user = { ...ME, user_id: "00000000-0000-4000-8000-00000000ffff", nickname: "다른냥" };
    const confirm = await requestDeletion(page, "계정 삭제");
    await expect(confirm.getByRole("alert")).toHaveText(MISMATCH);
    await confirm.getByRole("button", { name: "취소" }).click();
    await expect(page.getByRole("main")).toContainText("다른냥");
    expect(calls.filter((c) => c.startsWith("DELETE"))).toEqual([]);
  });

  test("로그인 상태를 모르면 게스트로 단정하지 않고 다시 확인한다", async ({ page }) => {
    await fakeApi(page, "member", { "GET /me": ({ count }) => (count === 1 ? "offline" : { status: 200, body: ME }) });
    await page.goto("/account");
    await expect(page.getByText("로그인하면 계정을 관리할 수 있어요")).toHaveCount(0);
    await page.getByRole("button", { name: "다시 시도" }).click();
    await expect(page.getByRole("main").getByRole("button", { name: "계정 삭제" })).toBeVisible();
  });
});
