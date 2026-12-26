import { expect, type Page, test } from "@playwright/test";

import { apiExamples } from "../../src/lib/api/examples.gen";
import { error, fakeApi, ok } from "./fake-api";
import { shot } from "./shot";
import { useSyntheticGoogle } from "./synthetic-google";

const accountButton = (page: Page) => page.getByRole("button", { name: /^내 계정/ });
const loginButton = (page: Page) => page.getByRole("button", { name: "로그인", exact: true });

// #99: 나란히 띄운 두 창은 둘 다 보이는 채라 탭 전환(visibilitychange)이 없다. 한쪽의 로그인·로그아웃이 다른 창에 바로 반영돼야 한다.
test("나란히 띄운 두 창: 한쪽에서 로그인·로그아웃하면 다른 창의 계정 표시가 바로 바뀐다", async ({ context }) => {
  await useSyntheticGoogle(context, "e2e");
  // 두 창이 같이 쓰는 합성 서버의 로그인 상태(같은 브라우저라 쿠키를 함께 쓴다).
  let signedIn = false;
  const member = apiExamples.loginWithGoogle["200"].returning_user;
  const shared = {
    "GET /me": () => (signedIn ? ok(member.user) : error(401, "UNAUTHORIZED")),
    "POST /auth/google": () => {
      signedIn = true;
      return ok(member);
    },
    "POST /auth/logout": () => {
      signedIn = false;
      return { status: 204 };
    },
  };
  const left = await context.newPage();
  const right = await context.newPage();
  for (const page of [left, right]) {
    await fakeApi(page, "member", shared);
    await page.goto("/");
    await expect(loginButton(page)).toBeVisible();
  }

  await loginButton(left).click();
  await left.getByRole("dialog", { name: "로그인" }).getByRole("button", { name: "구글로 계속하기" }).click();
  await expect(accountButton(left)).toContainText(member.user.nickname ?? "");
  await expect(accountButton(right)).toContainText(member.user.nickname ?? "");
  await shot(right, "web-99-right-window-member");

  await accountButton(left).click();
  await left.getByRole("menuitem", { name: "로그아웃" }).click();
  await expect(loginButton(left)).toBeVisible();
  await expect(loginButton(right)).toBeVisible();
  await expect(right.getByRole("dialog")).toHaveCount(0);
});
