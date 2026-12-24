import { fileURLToPath } from "node:url";

import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: {
      "@game-cat/volley-core": fileURLToPath(new URL("../../packages/game-core-ts/src/index.ts", import.meta.url)),
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  test: {
    include: ["src/**/*.test.ts"],
    // 화면 렌더 테스트는 가데이터 모드로 돈다(src/lib/api/mode.ts).
    env: { NEXT_PUBLIC_API_MODE: "mock" },
  },
});
