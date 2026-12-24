import { expect, type Page, test } from "@playwright/test";

import { apiExamples } from "../src/lib/api/examples.gen";

const PENDING = "gc.pending_results";
const ME = apiExamples.getMe["200"].with_nickname.user_id;
const mine = {
  game_id: "volleyball", match_id: "mine", owner: "member", user_id: ME, saved_at: new Date().toISOString(),
  body: { end_reason: "completed", rules_version: 3, replay: { game_id: "volleyball", version: 2, rules_version: 3, seed: 1, inputs: "AA==" } },
};
const other = { ...mine, match_id: "other", user_id: "00000000-0000-4000-8000-00000000ffff" };

const open = (page: Page, action: string) => page.getByRole("main").getByRole("button", { name: action }).click();
const dialog = (page: Page, name: string) => page.getByRole("dialog", { name });
const pendingIds = (page: Page) =>
  page.evaluate((key) => (JSON.parse(localStorage.getItem(key) ?? "[]") as { match_id: string }[]).map((e) => e.match_id), PENDING);

async function openAccount(page: Page, query = "?as=member") {
  await page.goto(`/account${query}`);
  await page.evaluate(([key, value]) => localStorage.setItem(key, value), [PENDING, JSON.stringify([mine, other])]);
}

test("간판 메뉴에서 계정 관리로 간다", async ({ page }) => {
  await page.goto("/?as=member");
  await page.getByRole("button", { name: /^내 계정/ }).click();
  await page.getByRole("menuitem", { name: "계정 관리" }).click();
  await expect(page).toHaveURL(/\/account\?as=member$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("계정 관리");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test("게스트에게는 삭제 단추 대신 로그인을 보인다", async ({ page }) => {
  await page.goto("/account");
  await expect(page.getByRole("main").getByRole("button")).toHaveText(["구글로 로그인"]);
});

test("닉네임을 정하기 전 회원도 계정을 삭제할 수 있다", async ({ page }) => {
  await openAccount(page, "?as=new_member");
  await open(page, "계정 삭제");
  await expect(dialog(page, "계정을 삭제할까요?")).toBeVisible();
});

test("확인 창은 취소에 초점이 있고, 취소하면 아무것도 지우지 않는다", async ({ page }) => {
  await openAccount(page);
  for (const [action, title] of [["기록 삭제", "기록을 삭제할까요?"], ["계정 삭제", "계정을 삭제할까요?"]]) {
    await open(page, action);
    const confirm = dialog(page, title);
    await expect(confirm).toContainText("되돌릴 수 없습니다");
    await expect(confirm).toContainText("남는 것");
    await expect(confirm.getByRole("link")).toHaveCount(0);
    await expect(confirm.getByRole("button", { name: "취소" })).toBeFocused();
    await expect(confirm.getByRole("button", { name: action })).toBeInViewport({ ratio: 1 });
    await page.keyboard.press("Enter");
    await expect(confirm).toHaveCount(0);
    await expect(page.getByRole("main").getByRole("button", { name: action })).toBeFocused();
  }
  expect(await pendingIds(page)).toEqual(["mine", "other"]);
});

test("기록을 삭제하면 완료를 알리고 계정 화면에 남는다", async ({ page }) => {
  await openAccount(page);
  await open(page, "기록 삭제");
  const confirm = dialog(page, "기록을 삭제할까요?");
  await confirm.getByRole("button", { name: "기록 삭제" }).click();
  // 지우는 중에는 닫히지 않는다
  await expect(confirm.getByRole("button", { name: "기록 삭제" })).toHaveAttribute("aria-busy", "true");
  await page.keyboard.press("Escape");
  await expect(confirm).toBeVisible();

  const done = dialog(page, "기록을 삭제했어요");
  await done.getByRole("button", { name: "확인" }).click();
  await expect(done).toHaveCount(0);
  await expect(page.getByRole("main").getByRole("button", { name: "기록 삭제" })).toBeFocused();
  await expect(page).toHaveURL(/\/account\?as=member$/);
  expect(await pendingIds(page)).toEqual(["other"]);
});

test("계정을 삭제하면 게스트로 홈에 가고 완료를 알린다", async ({ page }) => {
  await openAccount(page);
  await open(page, "계정 삭제");
  await dialog(page, "계정을 삭제할까요?").getByRole("button", { name: "계정 삭제" }).click();

  const done = dialog(page, "계정을 삭제했어요");
  await expect(done).toBeVisible();
  await expect(page).toHaveURL(/\/$/);
  await done.getByRole("button", { name: "확인" }).click();
  await expect(page.getByRole("button", { name: "로그인", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /^내 계정/ })).toHaveCount(0);
  expect(await pendingIds(page)).toEqual(["other"]);
});

for (const [variant, message] of [
  ["not_found", "삭제하지 못했어요. 새로 고침한 뒤 다시 시도해 주세요"],
  ["confirm_required", "삭제하지 못했어요. 새로 고침한 뒤 다시 시도해 주세요"],
  ["user_id_required", "삭제하지 못했어요. 새로 고침한 뒤 다시 시도해 주세요"],
  ["account_mismatch", "다른 계정으로 로그인되어 있어 삭제하지 않았어요. 창을 닫고 계정을 확인해 주세요"],
  ["rate_limited", "잠시 후 다시 시도해 주세요"],
  ["internal_error", "삭제하지 못했어요. 다시 시도해 주세요"],
]) {
  test(`삭제에 실패하면(${variant}) 창을 두고 알린다`, async ({ page }) => {
    await openAccount(page, `?as=member&variant=${variant}`);
    await open(page, "기록 삭제");
    const confirm = dialog(page, "기록을 삭제할까요?");
    await confirm.getByRole("button", { name: "기록 삭제" }).click();
    await expect(confirm.getByRole("alert")).toHaveText(message);
    await expect(confirm.getByRole("button", { name: "기록 삭제" })).toBeInViewport({ ratio: 1 });
    expect(await pendingIds(page)).toEqual(["mine", "other"]);
  });
}

test("삭제할 때 로그인이 만료됐으면 만료 안내와 로그인 창을 연다", async ({ page }) => {
  await openAccount(page, "?as=member&variant=unauthorized");
  await open(page, "계정 삭제");
  await dialog(page, "계정을 삭제할까요?").getByRole("button", { name: "계정 삭제" }).click();
  await expect(dialog(page, "로그인")).toContainText("로그인이 만료됐어요");
  await expect(dialog(page, "계정을 삭제할까요?")).toHaveCount(0);
  expect(await pendingIds(page)).toEqual(["mine", "other"]);
});
