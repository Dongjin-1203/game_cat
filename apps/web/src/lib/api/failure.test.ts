import { describe, expect, it } from "vitest";

import { classifySaveFailure, failureMessage, guestResultsLostMessage, isFinalSaveFailure, OtherOwnerError, RATE_LIMITED_MESSAGE } from "./failure";
import { ApiError, type ApiErrorBody, NetworkError } from "./types";

const fail = (code: ApiErrorBody["code"], fields?: ApiErrorBody["fields"]) => new ApiError(400, { code, message: "synthetic", fields });

describe("API 실패 분류", () => {
  it.each([
    [new NetworkError(), "retry"],
    [new OtherOwnerError(), "held"],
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

  it("본문이 명세와 다른 404면 보관한 결과를 지우고, 다시 시도 단추가 없는 rejected로 본다", () => {
    const error = new ApiError(404, { code: "INTERNAL_ERROR", message: "unexpected response" });
    expect(isFinalSaveFailure(error)).toBe(true);
    expect(classifySaveFailure(error)).toBe("rejected");
  });

  it("저장되지 않은 게스트 결과는 건수를 넣어 알린다", () => {
    expect(guestResultsLostMessage(1)).toBe("로그인 전 경기 결과 1건은 저장되지 않았어요");
    expect(guestResultsLostMessage(3)).toBe("로그인 전 경기 결과 3건은 저장되지 않았어요");
  });

  it("너무 잦은 요청만 따로 안내한다", () => {
    expect(failureMessage(fail("RATE_LIMITED"), "실패")).toBe(RATE_LIMITED_MESSAGE);
    expect(failureMessage(new NetworkError(), "실패")).toBe("실패");
  });
});
