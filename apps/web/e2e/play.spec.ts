import { expect, type Page, test } from "@playwright/test";

import { withDeployedOpponents } from "./deployed-opponents";

test.beforeEach(({ context }) => withDeployedOpponents(context));

const OPPONENTS = [
  ["volley-easy", "아기 고양이"],
  ["volley-normal", "훈련생 고양이"],
  ["volley-hard", "베테랑 고양이"],
  ["volley-champion", "챔피언 고양이"],
] as const;

/** 가로 넘침과, 상단 표시줄 글자가 줄바꿈되거나 화면 밖으로 나가는지 잰다. */
async function topBarProblems(page: Page, label: string): Promise<string[]> {
  return page.evaluate((label) => {
    const problems: string[] = [];
    const width = window.innerWidth;
    if (document.documentElement.scrollWidth > width) {
      problems.push(`${label}: 가로 넘침 ${document.documentElement.scrollWidth - width}px`);
    }
    const header = document.querySelector("header");
    if (!header) return [`${label}: 상단 표시줄 없음`];
    for (const el of Array.from(header.querySelectorAll<HTMLElement>("span, strong, button"))) {
      const text = el.textContent?.trim();
      if (!text) continue;
      const box = el.getBoundingClientRect();
      if (box.left < 0 || box.right > width) problems.push(`${label}: "${text}" 화면 밖`);
      // 글자 상자의 윗변이 둘 이상이면 줄이 꺾인 것이다.
      const range = document.createRange();
      range.selectNodeContents(el);
      if (new Set(Array.from(range.getClientRects(), (r) => Math.round(r.top))).size > 1) problems.push(`${label}: "${text}" 줄바꿈`);
    }
    return problems;
  }, label);
}

async function openPlay(page: Page, opponent: string, name: string) {
  await page.goto(`/play?opponent=${opponent}&paused=1`);
  await expect(page.locator("header")).toContainText(name);
}

// QA Q-01(#116): 키보드가 있는 좁은 창(360×740 등)에서 상단 표시줄이 꺾이고 가로로 넘쳤다.
// 화면 키보드가 열려 화면 높이가 줄어든 경우도 같이 본다(높이 400).
test("너비 320~375에서 경기 상단 표시줄이 한 줄씩 들어가고 가로로 넘치지 않는다(#116)", async ({ page }) => {
  test.slow();
  const problems: string[] = [];
  for (const [opponent, name] of OPPONENTS) {
    await openPlay(page, opponent, name);
    for (const height of [740, 400]) {
      for (let width = 320; width <= 375; width += 1) {
        await page.setViewportSize({ width, height });
        problems.push(...(await topBarProblems(page, `${name} ${width}×${height}`)));
      }
    }
  }
  expect(problems).toEqual([]);
});

// QA Q-02(#117): 너비 360에서 결과 창 뒤의 상단 표시줄 때문에 문서 폭이 43px 넘쳤다.
const RESULTS = [
  ["guest", "guest_completed"],
  ["guest", "guest_time_limit_forfeit"],
  ["member", "member_win"],
  ["member", "member_forfeit"],
  ["member", "member_time_limit_forfeit"],
] as const;

test("너비 320~375에서 경기 결과 화면이 가로로 넘치지 않는다(#117)", async ({ page }) => {
  test.slow();
  const problems: string[] = [];
  for (const [as, variant] of RESULTS) {
    await page.goto(`/play?opponent=volley-champion&ended=1&as=${as}&variant=${variant}`);
    await expect(page.getByRole("button", { name: "다른 상대" })).toBeVisible();
    for (let width = 320; width <= 375; width += 1) {
      await page.setViewportSize({ width, height: 740 });
      const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      if (over > 0) problems.push(`${variant} ${width}: 가로 넘침 ${over}px`);
    }
  }
  expect(problems).toEqual([]);
});

// 화면 키보드를 쓰는 터치 기기는 경기가 막히고 안내만 보인다. 이 화면도 넘치지 않아야 한다.
test.describe("키보드가 없는 기기", () => {
  test.use({ hasTouch: true, isMobile: true });

  test("너비 320·360·375에서 경기 대신 안내가 보이고 가로로 넘치지 않는다(#116)", async ({ page }) => {
    for (const width of [320, 360, 375]) {
      await page.setViewportSize({ width, height: 640 });
      await page.goto("/play?opponent=volley-easy");
      await expect(page.getByText("게임은 키보드가 있는 컴퓨터에서 할 수 있어요")).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), `${width}`).toBeLessThanOrEqual(0);
    }
  });
});
