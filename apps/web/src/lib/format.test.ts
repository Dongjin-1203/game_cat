import { describe, expect, it } from "vitest";

import { formatDateTime, formatDelta, formatDuration, formatRate, isTimeLimitForfeit, outcomeBadge } from "./format";

describe("표시 형식", () => {
  it("UTC 시각을 한국 시간으로 보인다", () => {
    expect(formatDateTime("2026-12-23T05:02:00Z")).toBe("12월 23일 14:02");
  });

  it("길이·비율·증감", () => {
    expect(formatDuration(180200)).toBe("3:00");
    expect(formatDuration(1800000)).toBe("30:00");
    expect(formatDuration(null)).toBe("—");
    expect(formatRate(0.583)).toBe("58%");
    expect(formatRate(null)).toBe("—");
    expect(formatDelta(16)).toBe("+16");
    expect(formatDelta(-25)).toBe("-25");
    expect(formatDelta(null)).toBe("—");
  });

  it("30분 상한 forfeit만 시간 종료로 본다", () => {
    expect(isTimeLimitForfeit("forfeit", 1800000)).toBe(true);
    expect(isTimeLimitForfeit("forfeit", 95000)).toBe(false);
    expect(isTimeLimitForfeit("completed", 1800000)).toBe(false);
    expect(isTimeLimitForfeit("forfeit", null)).toBe(false);
  });

  it("결과 배지: 승 / 패 / 포기", () => {
    expect(outcomeBadge("win", "completed")).toBe("win");
    expect(outcomeBadge("loss", "completed")).toBe("loss");
    expect(outcomeBadge("loss", "forfeit")).toBe("forfeit");
  });
});
