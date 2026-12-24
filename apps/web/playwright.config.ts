import { defineConfig } from "@playwright/test";

// 빌드한 웹을 띄워 가데이터로 검사한다(API 서버는 필요 없다). 실행: npm run test:e2e
const PORT = Number(process.env.E2E_PORT ?? 3152);

export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  timeout: 20_000,
  forbidOnly: Boolean(process.env.CI),
  reporter: "list",
  use: { baseURL: `http://127.0.0.1:${PORT}`, browserName: "chromium", trace: "retain-on-failure" },
  projects: [
    { name: "wide", use: { viewport: { width: 1280, height: 822 } } },
    { name: "narrow", use: { viewport: { width: 375, height: 739 } } },
  ],
  webServer: {
    command: `npm run build && npm run start -- --hostname 127.0.0.1 --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}`,
    timeout: 180_000,
    reuseExistingServer: !process.env.CI,
  },
});
