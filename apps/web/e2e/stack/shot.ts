import type { Page } from "@playwright/test";

/** `E2E_SHOTS` 폴더를 정했을 때만 캡처를 남긴다. 창이 다 나타난 모습으로 찍고 개발 서버 표시는 가린다. */
export async function shot(page: Page, name: string) {
  const dir = process.env.E2E_SHOTS;
  if (!dir) return;
  await page.screenshot({
    path: `${dir}/${name.startsWith("web-") ? name : `web-57-${name}`}.png`,
    animations: "disabled",
    style: "nextjs-portal { display: none }",
  });
}
