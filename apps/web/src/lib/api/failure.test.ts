import { describe, expect, it } from "vitest";

import { classifySaveFailure, failureMessage, RATE_LIMITED_MESSAGE } from "./failure";
import { ApiError, type ApiErrorBody, NetworkError } from "./types";

const fail = (code: ApiErrorBody["code"], fields?: ApiErrorBody["fields"]) => new ApiError(400, { code, message: "synthetic", fields });

describe("API 실패 분류", () => {
  it.each([
    [new NetworkError(), "retry"],
    [fail("INTERNAL_ERROR"), "retry"],
    [fail("RATE_LIMITED"), "retry"],
    [fail("UNAUTHORIZED"), "expired"],
    [fail("RULES_OUTDATED"), "outdated"],
    [fail("REPLAY_REJECTED", { replay: "UNSUPPORTED_VERSION" }), "outdated"],
    [fail("REPLAY_REJECTED", { replay: "MISMATCH" }), "rejected"],
    [fail("MATCH_ALREADY_RECORDED"), "rejected"],
  ])("%s → %s", (error, expected) => {
    expect(classifySaveFailure(error)).toBe(expected);
  });

  it("너무 잦은 요청만 따로 안내한다", () => {
    expect(failureMessage(fail("RATE_LIMITED"), "실패")).toBe(RATE_LIMITED_MESSAGE);
    expect(failureMessage(new NetworkError(), "실패")).toBe("실패");
  });
});
