import { describe, expect, it } from "vitest";

import { apiBaseUrl } from "./api-base-url";

describe("apiBaseUrl", () => {
  it("값이 없으면 로컬 백엔드 주소를 쓴다", () => {
    expect(apiBaseUrl(undefined)).toBe("http://localhost:8000");
    expect(apiBaseUrl("  ")).toBe("http://localhost:8000");
  });

  it("끝의 슬래시를 뺀다", () => {
    expect(apiBaseUrl("https://api.example.test/")).toBe("https://api.example.test");
  });
});
