import { expect, type Page, test } from "@playwright/test";

import { shot } from "./shot";
import { newAccount, useSyntheticGoogle } from "./synthetic-google";

// 실제 API·DB·게임 코어로 한 판 → 결과 → 전적 → 리플레이 → 리더보드를 끝까지 돈다. 계정과 경기는 모두 합성이다.

const scoreboard = (page: Page) => page.getByLabel(/^점수 /);
const result = (page: Page) => page.getByRole("dialog", { name: /승리!|패배/ });

async function login(page: Page, nickname: string) {
  await page.getByRole("dialog", { name: "로그인" }).getByRole("button", { name: "구글로 계속하기" }).click();
  const dialog = page.getByRole("dialog", { name: "닉네임 정하기" });
  await dialog.getByLabel("닉네임").fill(nickname);
  await shot(page, "l02-nickname");
  await dialog.getByRole("button", { name: "시작하기" }).click();
  await expect(dialog).toHaveCount(0);
}

/** 경기를 시작하고 바로 포기한다(회원 경기는 패배로 저장된다). */
async function forfeitOne(page: Page) {
  await page.goto("/play?opponent=volley-easy");
  await expect(page.getByRole("status")).toHaveCount(0);
  await expect(page.getByRole("alert").filter({ hasText: "불러오지" })).toHaveCount(0);
  await page.waitForTimeout(300);
  await page.keyboard.press("Escape");
  const saved = page.waitForResponse((r) => r.url().endsWith("/result"));
  await page.getByRole("button", { name: "경기 포기하고 홈으로" }).click();
  expect((await saved).status()).toBe(200);
  await expect(page).toHaveURL(/\/$/);
}

test("회원이 한 판을 하고 전적, 리플레이, 리더보드에서 그 기록을 본다", async ({ page, context }) => {
  test.setTimeout(180_000);
  const { account, nickname } = newAccount();
  await useSyntheticGoogle(context, account);

  await page.goto("/");
  await expect(page.locator("#stage-opponent")).toContainText("아기 고양이");
  await page.getByRole("button", { name: "구글로 로그인" }).click();
  await shot(page, "l01-login");
  await login(page, nickname);
  await expect(page.getByRole("button", { name: `내 계정 ${nickname}` })).toBeVisible();
  await expect(page.getByRole("region", { name: "내 기록" })).toContainText("0승 0패");

  await page.goto("/records");
  await expect(page.getByText("아직 경기가 없어요. 첫 판을 해 보세요")).toBeVisible();

  // 가만히 서 있어 진다. 서버가 걸린 시간을 확인하므로 실제 시간으로 끝까지 한다.
  await page.goto("/");
  await page.getByRole("button", { name: "한 판 시작!" }).click();
  await expect(scoreboard(page)).toHaveAccessibleName(/대 [1-9]/, { timeout: 30_000 });
  await shot(page, "g01-play");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "일시정지" })).toBeVisible();
  await shot(page, "g02-pause");
  await page.keyboard.press("Escape");
  await expect(result(page)).toBeVisible({ timeout: 120_000 });
  await expect(result(page)).toContainText(/내 Elo 1000 → \d+ \(-\d+\)/);
  const [mine, theirs] = (await result(page).getByLabel(/^최종 점수/).innerText()).split(":").map((s) => s.trim());
  expect(theirs).toBe("15");
  await shot(page, "r01-result");

  // 리더보드는 5경기부터다. 나머지는 포기로 채운다.
  for (let i = 0; i < 4; i += 1) await forfeitOne(page);

  await page.goto("/records");
  const rows = page.getByRole("table").getByRole("row");
  await expect(rows).toHaveCount(6);
  await expect(page.getByText("0승 5패")).toBeVisible();
  const played = rows.last();
  await expect(played).toContainText(`${mine} : 15`);
  await shot(page, "s01-records");

  await played.getByRole("link", { name: "리플레이" }).click();
  await expect(page.getByText(`최종 ${mine} : 15 패`)).toBeVisible();
  await expect(page.getByLabel("지금 점수 0 대 0")).toBeVisible();
  await page.getByRole("button", { name: "다음 득점" }).click();
  await expect(page.getByLabel(/지금 점수 (1 대 0|0 대 1)/)).toBeVisible();
  await page.getByRole("button", { name: "재생", exact: true }).click();
  const seek = page.getByLabel("재생 위치");
  const from = Number(await seek.inputValue());
  await expect.poll(async () => Number(await seek.inputValue())).toBeGreaterThan(from + 30);
  await page.getByRole("button", { name: "일시정지" }).click();
  await shot(page, "v01-replay");
  // 끝으로 옮기면 저장된 최종 점수와 같다
  await seek.focus();
  await page.keyboard.press("End");
  await expect(page.getByLabel(`지금 점수 ${mine} 대 15`)).toBeVisible();

  await page.goto("/leaderboard");
  await expect(page.getByRole("row", { name: new RegExp(nickname) })).toContainText("나");
  await expect(page.getByText(/^\d+위$/)).toBeVisible();
  await shot(page, "lb01-leaderboard");

  await page.goto("/");
  await expect(page.getByRole("region", { name: "내 기록" })).toContainText("0승 5패");
  await shot(page, "h01-member");

  // 로그아웃하면 새로 고쳐도 게스트다
  await page.getByRole("button", { name: /^내 계정/ }).click();
  await page.getByRole("menuitem", { name: "로그아웃" }).click();
  await expect(page.getByRole("button", { name: "로그인", exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "로그인", exact: true })).toBeVisible();
});

test("게스트 경기는 로그인하면 계정으로 옮겨진다", async ({ page, context }) => {
  test.setTimeout(180_000);
  const { account, nickname } = newAccount();
  await useSyntheticGoogle(context, account);
  await page.goto("/play?opponent=volley-easy");
  await expect(result(page)).toBeVisible({ timeout: 120_000 });
  await expect(result(page)).toContainText("게스트 경기는 전적과 Elo에 반영되지 않습니다");
  await result(page).getByRole("button", { name: "구글로 로그인" }).click();
  await expect(page.getByText("이 브라우저의 게스트 경기 1판을 계정으로 옮깁니다")).toBeVisible();
  await login(page, nickname);
  await expect(result(page)).toContainText("옮긴 경기도 전적에 보이고");
  await page.goto("/records");
  await expect(page.getByText("0승 1패")).toBeVisible();
});
