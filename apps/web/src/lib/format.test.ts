import { describe, expect, it } from "vitest";

import { formatDateTime, formatDelta, formatDuration, formatDurationKo, formatRate, isTimeLimitForfeit, outcomeBadge } from "./format";

describe("표시 형식", () => {
  it("UTC 시각을 한국 시간으로 보인다", () => {
    expect(formatDateTime("2026-12-23T05:02:00Z")).toBe("12월 23일 14:02");
  });

  it("길이·비율·증감", () => {
    expect(formatDuration(180200)).toBe("3:00");
    expect(formatDuration(1800000)).toBe("30:00");
    expect(formatDuration(null)).toBe("—");
  });

  it("내 순위 카드의 버틴 시간은 \"3분 12초\" 형식", () => {
    expect(formatDurationKo(192000)).toBe("3분 12초");
    expect(formatDurationKo(241800)).toBe("4분 01초");
    expect(formatDurationKo(0)).toBe("0분 00초");
    expect(formatDurationKo(999)).toBe("0분 00초");
    expect(formatDurationKo(3599999)).toBe("59분 59초");
    expect(formatDurationKo(3600000)).toBe("1시간 00분 00초");
    expect(formatDurationKo(null)).toBe("—");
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
