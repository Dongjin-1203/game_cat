import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Tailwind CSS v4: Next 16 기본 번들러(Turbopack) 로더로 CSS를 처리한다.
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
      },
    },
  },
};

export default nextConfig;
