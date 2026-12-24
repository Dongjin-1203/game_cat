import path from "node:path";

import type { NextConfig } from "next";

/** API 서버 주소. 서버에서만 쓰고 브라우저로 내보내지 않는다(NEXT_PUBLIC_ 아님). */
const apiOrigin = (process.env.API_ORIGIN?.trim() || "http://127.0.0.1:8000").replace(/\/+$/, "");

const nextConfig: NextConfig = {
  // 게임 코어(packages/game-core-ts)가 apps/web 밖에 있어서 번들러의 기준 폴더를 저장소 루트로 둔다.
  turbopack: {
    root: path.join(import.meta.dirname, "../.."),
    // Tailwind CSS v4: Next 16 기본 번들러(Turbopack) 로더로 CSS를 처리한다.
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
      },
    },
    // 가데이터 모드가 아니면 가데이터 모듈을 빈 모듈로 바꿔 배포 파일에 실리지 않게 한다.
    resolveAlias: process.env.NEXT_PUBLIC_API_MODE === "mock" ? {} : { "@/lib/mock": "./src/lib/mock/disabled.ts" },
  },
  // 브라우저는 같은 주소의 /api/v1만 부르고, 웹 서버가 API로 넘긴다(쿠키가 같은 사이트에 머문다).
  // 결과 저장은 서버가 AI 입력까지 대조해 오래 걸릴 수 있다. 기본 30초면 저장 중에 끊긴다.
  experimental: { proxyTimeout: 120_000 },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${apiOrigin}/api/v1/:path*` }];
  },
};

export default nextConfig;
