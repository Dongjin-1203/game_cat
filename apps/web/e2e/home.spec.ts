import { expect, type Page, test } from "@playwright/test";

import { withDeployedOpponents, withNickname } from "./deployed-opponents";

test.beforeEach(({ context }) => withDeployedOpponents(context));

const start = (page: Page) => page.getByRole("button", { name: "한 판 시작!" });
const change = (page: Page) => page.getByRole("button", { name: "상대 바꾸기" });
const tag = (page: Page) => page.locator("#stage-opponent");
const picker = (page: Page) => page.getByRole("dialog", { name: "상대 고르기" });
const card = (page: Page, name: string) => picker(page).getByRole("button", { name });

async function openHome(page: Page, query = "") {
  await page.goto(`/${query}`);
  await expect(tag(page)).toContainText("고양이");
}

async function openPicker(page: Page) {
  await change(page).click();
  await expect(card(page, "아기 고양이")).toBeFocused();
}

test("홈에는 시작 단추가 하나뿐이고 팝업은 저절로 열리지 않는다", async ({ page }) => {
  await openHome(page);
  await expect(page.getByRole("button", { name: /시작|대전/ })).toHaveCount(1);
  await expect(picker(page)).toHaveCount(0);
  await expect(tag(page)).toContainText("아기 고양이초급 AI");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Volley Cat");
  await expect(page.locator("body")).not.toContainText(/DQN|PPO/);
});

test("시작하면 무대의 상대와 경기한다", async ({ page }) => {
  await openHome(page);
  // 주소는 경기 화면 코드를 내려받아 그린 뒤에야 바뀐다. 검사를 여럿 함께 돌리면 이게 5초를 넘겨 실패했다(#143).
  // 그래서 단추가 어느 화면을 여는지는 누르자마자 나가는 경기 화면 이동 요청과 그 응답으로 본다.
  // 미리받기(next-router-prefetch) 요청은 클릭과 상관없이 나갈 수 있어 뺀다.
  const play = page.waitForResponse(async (response) => {
    const url = new URL(response.url());
    url.searchParams.delete("_rsc"); // Next가 붙이는 요청 구분값
    if (url.pathname !== "/play" || url.search !== "?opponent=volley-easy") return false;
    return (await response.request().headerValue("next-router-prefetch")) === null;
  });
  await start(page).click();
  expect((await play).ok()).toBe(true);
});

test("이름표로도 팝업이 열리고, 고르면 닫히고 무대 상대만 바뀌며 초점은 시작 단추로 간다", async ({ page }) => {
  await openHome(page);
  await tag(page).click();
  await expect(card(page, "아기 고양이")).toHaveAttribute("aria-pressed", "true");
  await expect(picker(page).getByRole("button", { name: /시작|대전/ })).toHaveCount(0);
  await expect(picker(page)).not.toContainText(/DQN|PPO/);

  await card(page, "베테랑 고양이").click();
  await expect(picker(page)).toHaveCount(0);
  await expect(page).toHaveURL(/\/$/);
  await expect(tag(page)).toContainText("베테랑 고양이고급 AI");
  await expect(page.getByTestId("stage-opponent-art")).toHaveAttribute("data-opponent", "volley-hard");
  await expect(start(page)).toBeFocused();

  // 이 기기에 기억한다
  await page.reload();
  await expect(tag(page)).toContainText("베테랑 고양이");
  await change(page).click();
  await expect(card(page, "베테랑 고양이")).toBeFocused();
});

const CATS = ["아기 고양이", "훈련생 고양이", "베테랑 고양이", "챔피언 고양이"];
const artCases: [string, (string | null)[] | undefined, string[]][] = [
  ["배포 manifest 그대로면 상대마다 제 그림이다", undefined, ["easy", "normal", "hard", "champion"]],
  ["character_key가 있으면 난이도와 달라도 키대로 고른다", ["champion", "veteran", "trainee", "kitten"], ["champion", "hard", "normal", "easy"]],
  ["character_key가 없으면 난이도로 고른다", [null, null, null, null], ["easy", "normal", "hard", "champion"]],
];
for (const [name, keys, files] of artCases) {
  test(`고양이 그림: ${name}`, async ({ page, context }) => {
    await withDeployedOpponents(context, keys);
    await openHome(page);
    for (const [i, cat] of CATS.entries()) {
      const src = new RegExp(`/art/ai-cat-${files[i]}\\.svg`);
      await change(page).click();
      await expect(card(page, cat).locator("img:visible")).toHaveAttribute("src", src);
      await card(page, cat).click();
      await expect(page.getByTestId("stage-opponent-art").locator("img:visible")).toHaveAttribute("src", src);
    }
  });
}

const closers: [string, (page: Page) => Promise<void>][] = [
  ["×", (page) => picker(page).getByRole("button", { name: "닫기" }).click()],
  ["Esc", (page) => page.keyboard.press("Escape")],
  ["바깥 누르기", (page) => page.mouse.click(5, 5)],
];
for (const [name, close] of closers) {
  test(`${name}(으)로 닫으면 상대는 그대로이고 초점은 연 단추로 돌아간다`, async ({ page }) => {
    await openHome(page);
    await openPicker(page);
    await close(page);
    await expect(picker(page)).toHaveCount(0);
    await expect(tag(page)).toContainText("아기 고양이");
    await expect(change(page)).toBeFocused();
  });
}

test("Tab은 팝업 안에서만 돈다", async ({ page }) => {
  await openHome(page);
  await openPicker(page);
  for (const key of ["Tab", "Shift+Tab"]) {
    for (let i = 0; i < 7; i += 1) {
      await page.keyboard.press(key);
      expect(await picker(page).evaluate((el) => el.contains(document.activeElement))).toBe(true);
    }
  }
});

test("화살표로 카드를 옮기고 Enter로 고른다", async ({ page }, info) => {
  await openHome(page);
  await openPicker(page);
  await page.keyboard.press("ArrowDown");
  // 넓은 화면은 2×2라 아래가 셋째 카드, 좁은 화면은 한 줄이라 둘째 카드다
  await expect(card(page, info.project.name === "wide" ? "베테랑 고양이" : "훈련생 고양이")).toBeFocused();
  await page.keyboard.press("ArrowUp");
  await page.keyboard.press("ArrowRight");
  await expect(card(page, "훈련생 고양이")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(tag(page)).toContainText("훈련생 고양이중급 AI");
  await expect(start(page)).toBeFocused();
});

test("어떤 상대를 골라도 카드의 높이와 위치가 같다", async ({ page }) => {
  await openHome(page);
  const boxes = () =>
    picker(page)
      .locator("[data-opponent-card]")
      .evaluateAll((cards) => cards.map((c) => [(c as HTMLElement).offsetLeft, (c as HTMLElement).offsetTop, (c as HTMLElement).offsetHeight]));
  await openPicker(page);
  const before = await boxes();
  expect(new Set(before.map((b) => b[2])).size).toBe(1);
  await card(page, "챔피언 고양이").click();
  await change(page).click();
  await expect(card(page, "챔피언 고양이")).toBeFocused();
  expect(await boxes()).toEqual(before);
});

test("낮은 화면에서는 제목과 닫기는 남고 카드만 스크롤한다", async ({ page }, info) => {
  const width = info.project.use.viewport!.width;
  await page.setViewportSize({ width, height: 420 });
  await openHome(page);
  await openPicker(page);
  await expect
    .poll(async () => {
      const box = (await picker(page).boundingBox())!;
      return width > 768 ? box.y >= 16 && box.y + box.height <= 404 : box.height <= 420 * 0.85 + 1 && Math.abs(box.y + box.height - 420) < 1;
    })
    .toBe(true);
  await card(page, "챔피언 고양이").focus();
  await expect(card(page, "챔피언 고양이")).toBeInViewport();
  await expect(picker(page).getByRole("button", { name: "닫기" })).toBeInViewport({ ratio: 1 });
});

test("상대 바꾸기는 어느 상대든 고양이 귀와 8px 이상 떨어진다", async ({ page }) => {
  // 숨쉬기는 키를 줄이기만 하므로 멈춘 때가 가장 가깝다
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openHome(page);
  const art = (await page.getByTestId("stage-opponent-art").locator("img:visible").boundingBox())!;
  // 그림 160 가운데 귀 끝(선 포함)은 위에서 15.1이다
  const earTop = art.y + (15.1 / 160) * art.height;
  const button = (await change(page).boundingBox())!;
  expect(earTop - (button.y + button.height)).toBeGreaterThanOrEqual(8);
});

test("화면 폭이 달라도 이름표, 단추, 상대 고양이가 화면 안에 있다", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const width of [320, 375, 767, 768, 1023, 1024, 1280, 1920]) {
    await page.setViewportSize({ width, height: 800 });
    await openHome(page);
    for (const target of [tag(page), change(page), start(page)]) {
      const box = (await target.boundingBox())!;
      expect(box.x, `${width}`).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width, `${width}`).toBeLessThanOrEqual(width);
    }
    const art = (await page.getByTestId("stage-opponent-art").locator("img:visible").boundingBox())!;
    expect(art.width).toBe(width >= 1024 ? 250 : 140);
    // 뒤집은 그림에서 몸통 오른쪽 끝은 폭의 82%다
    expect(art.x + art.width * 0.82).toBeLessThanOrEqual(width);
  }
});

interface Box { x: number; y: number; width: number; height: number }

/** 공(원)과 이름표(양 끝이 둥근 알약) 사이의 실제 간격. 음수면 겹친다. */
function gapToBall(pill: Box, ball: Box) {
  const r = pill.height / 2;
  const cx = ball.x + ball.width / 2;
  const nearest = Math.min(Math.max(cx, pill.x + r), pill.x + pill.width - r);
  return Math.hypot(cx - nearest, ball.y + ball.height / 2 - (pill.y + r)) - r - ball.width / 2;
}

// 2자(가장 짧음)와 12자(가장 긺). 글자 폭이 가장 넓은 한글로 잰다
for (const nickname of ["냥냥", "가나다라마바사아자차카타"]) {
  test(`너비 320~375에서 이름표가 잘리거나 공과 겹치지 않는다(닉네임 ${nickname.length}자)`, async ({ page, context }) => {
    // 상대 4명 × 너비 56개를 재서 한 번에 8~18초 걸린다. 동시에 많이 돌리면 기본 제한(20초)을 넘으므로 이 검사만 3배로 늘린다.
    test.slow();
    await withNickname(context, nickname);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await openHome(page, "?as=member");
    const mine = page.locator("p", { hasText: `내 고양이 ${nickname}` });
    const problems: string[] = [];
    for (const name of ["아기 고양이", "훈련생 고양이", "베테랑 고양이", "챔피언 고양이"]) {
      await change(page).click();
      await card(page, name).click();
      await expect(tag(page)).toContainText(name);
      for (let width = 320; width <= 375; width += 1) {
        await page.setViewportSize({ width, height: 739 });
        const parts = { "내 이름표": mine, "상대 이름표": tag(page), "상대 바꾸기": change(page), 제목: page.locator("#game-title") };
        const boxes = await Promise.all(Object.entries(parts).map(async ([label, part]) => ({ label, ...(await part.boundingBox())! })));
        const ball = (await page.locator('img[src*="ball.svg"]').boundingBox())!;
        boxes.forEach((a, i) => {
          const gap = gapToBall(a, ball);
          if (gap < 1) problems.push(`${width} ${name}: ${a.label}·공 간격 ${gap.toFixed(1)}`);
          if (a.x < 0 || a.x + a.width > width) problems.push(`${width} ${name}: ${a.label} 화면 밖`);
          for (const b of boxes.slice(i + 1)) {
            const x = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x);
            const y = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y);
            if (x > 0 && y > 0) problems.push(`${width} ${name}: ${a.label}·${b.label} ${x.toFixed(1)}×${y.toFixed(1)} 겹침`);
          }
        });
      }
    }
    expect(problems).toEqual([]);
  });
}

test("팝업은 넓은 화면에서 2×2 상자, 좁은 화면에서 아래 시트다", async ({ page }, info) => {
  await openHome(page);
  await openPicker(page);
  const { width, height } = info.project.use.viewport!;
  const expected = width > 768 ? { width: 668, columns: 2 } : { width, columns: 1 };
  await expect.poll(async () => Math.round((await picker(page).boundingBox())!.width)).toBe(expected.width);
  const lefts = await picker(page).locator("[data-opponent-card]").evaluateAll((cards) => cards.map((c) => (c as HTMLElement).offsetLeft));
  expect(new Set(lefts).size).toBe(expected.columns);
  if (width <= 768) await expect.poll(async () => { const b = (await picker(page).boundingBox())!; return Math.round(b.y + b.height); }).toBe(height);
});

test("움직임 줄이기 설정이면 고양이와 팝업이 움직이지 않는다", async ({ page }) => {
  const animation = (selector: string) => page.locator(selector).first().evaluate((el) => getComputedStyle(el).animationName);
  await openHome(page);
  expect(await animation('[data-testid="stage-opponent-art"]')).toBe("breathe");
  await page.emulateMedia({ reducedMotion: "reduce" });
  expect(await animation('[data-testid="stage-opponent-art"]')).toBe("none");
  await openPicker(page);
  expect(await animation('[data-slot="dialog-content"]')).toBe("none");
  expect(await animation('[data-slot="dialog-overlay"]')).toBe("none");
});

test("불러오는 중에는 실루엣만 서고 시작할 수 없다", async ({ page }) => {
  await page.goto("/?state=loading");
  await expect(tag(page)).toContainText("상대 불러오는 중");
  await expect(start(page)).toHaveAttribute("aria-disabled", "true");
  await change(page).click();
  await expect(picker(page).getByRole("status")).toContainText("불러오는 중");
});

test("불러오지 못하면 팝업에서 다시 시도한다", async ({ page }) => {
  await page.goto("/?state=error");
  await expect(tag(page)).toContainText("불러오지 못했어요");
  await expect(start(page)).toHaveAttribute("aria-disabled", "true");
  await change(page).click();
  await expect(picker(page).getByRole("alert")).toContainText("불러오지 못했어요");
  await picker(page).getByRole("button", { name: "다시 시도" }).click();
  await expect(picker(page).getByRole("status")).toBeVisible();
  await expect(picker(page).getByRole("alert")).toBeVisible();
});

test("회원은 이름표와 점수판이 보이고 간판에서 로그아웃한다", async ({ page }) => {
  await openHome(page, "?as=member");
  const account = page.getByRole("button", { name: /^내 계정/ });
  await expect(account).not.toHaveText("내 계정 ");
  await expect(page.getByRole("region", { name: "내 기록" })).toContainText("내 Elo");
  await expect(page.getByRole("region", { name: "내 기록" })).not.toContainText("구글로 로그인");
  await account.click();
  await page.getByRole("menuitem", { name: "로그아웃" }).click();
  await expect(page.getByRole("button", { name: "로그인", exact: true })).toBeVisible();
});

test("간판은 모든 공통 화면에 있고 지금 화면을 표시한다", async ({ page }) => {
  for (const [path, label] of [["/", "홈"], ["/records", "전적"], ["/leaderboard", "리더보드"], ["/privacy", null]] as const) {
    await page.goto(path);
    const nav = page.getByRole("navigation", { name: "주 메뉴" });
    await expect(nav.getByRole("link")).toHaveCount(3);
    const current = nav.locator('[aria-current="page"]');
    if (label) await expect(current).toHaveText(label);
    else await expect(current).toHaveCount(0);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
});

test("결과 화면의 다른 상대는 홈의 상대 바꾸기로 이어진다", async ({ page }) => {
  await page.goto("/play?ended=1");
  await page.getByRole("button", { name: "다른 상대" }).click();
  await expect(change(page)).toBeFocused();
  await expect(picker(page)).toHaveCount(0);
});

test.describe("키보드가 없는 기기", () => {
  test.use({ hasTouch: true, isMobile: true });

  test("시작은 막고 안내를 보이며 상대 구경은 할 수 있다", async ({ page }) => {
    await openHome(page);
    await expect(page.getByRole("note")).toHaveText("게임은 키보드가 있는 컴퓨터에서 할 수 있어요");
    await expect(start(page)).toHaveAttribute("aria-disabled", "true");
    await start(page).click({ force: true });
    await expect(page).toHaveURL(/\/$/);
    await change(page).tap();
    await card(page, "챔피언 고양이").tap();
    await expect(tag(page)).toContainText("챔피언 고양이최강 AI");
  });
});
