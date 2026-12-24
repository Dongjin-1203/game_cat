import { defineConfig } from "@playwright/test";

// 실제 API·DB로 화면 흐름을 검사한다. 먼저 compose.e2e.yaml로 스택을 띄운다(README "테스트와 검사").
// 쿠키와 Origin 확인 때문에 127.0.0.1이 아니라 localhost로 연다.
const PORT = Number(process.env.WEB_PORT ?? 3000);

export default defineConfig({
  testDir: "e2e/stack",
  outputDir: "test-results/stack",
  fullyParallel: true,
  // 한 스택의 DB와 요청 횟수 제한을 같이 쓴다.
  workers: 2,
  // 개발 서버가 처음 여는 화면을 그때 빌드하므로 넉넉히 기다린다.
  timeout: 120_000,
  expect: { timeout: 20_000 },
  forbidOnly: Boolean(process.env.CI),
  reporter: "list",
  use: {
    baseURL: `http://localhost:${PORT}`,
    browserName: "chromium",
    viewport: { width: 1280, height: 822 },
    trace: "retain-on-failure",
  },
});
