import { describe, expect, it } from "vitest";

import { cn } from "./utils";

describe("cn", () => {
  it("글자 스타일과 글자색을 함께 남긴다", () => {
    expect(cn("text-title-2", "text-muted-foreground")).toBe("text-title-2 text-muted-foreground");
  });

  it("뒤의 글자 스타일이 앞을 덮는다", () => {
    expect(cn("text-label-1", "text-caption-1")).toBe("text-caption-1");
  });
});
