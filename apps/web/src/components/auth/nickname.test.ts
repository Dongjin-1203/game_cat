import { describe, expect, it } from "vitest";

import { example } from "@/lib/api/mock-client";
import { ApiError } from "@/lib/api/types";

import {
  NICKNAME_FORMAT_MESSAGE,
  NICKNAME_RESERVED_MESSAGE,
  NICKNAME_TAKEN_MESSAGE,
  nicknameErrorMessage,
  validateNickname,
} from "./nickname";

describe("L-02 닉네임", () => {
  it("2~12자, 한글·영문·숫자만", () => {
    expect(validateNickname("테스트냥01")).toBeNull();
    expect(validateNickname("  ab  ")).toBeNull();
    expect(validateNickname("a")).toBe(NICKNAME_FORMAT_MESSAGE);
    expect(validateNickname("가".repeat(13))).toBe(NICKNAME_FORMAT_MESSAGE);
    expect(validateNickname("냥 펀치")).toBe(NICKNAME_FORMAT_MESSAGE);
    expect(validateNickname("cat!")).toBe(NICKNAME_FORMAT_MESSAGE);
  });

  it("서버 오류를 화면 문구로 바꾼다(openapi.yaml 예시)", () => {
    expect(nicknameErrorMessage(new ApiError(409, example("setNickname", "409", "nickname_taken")))).toBe(
      NICKNAME_TAKEN_MESSAGE,
    );
    expect(nicknameErrorMessage(new ApiError(422, example("setNickname", "422", "too_short")))).toBe(
      NICKNAME_FORMAT_MESSAGE,
    );
    expect(nicknameErrorMessage(new ApiError(422, example("setNickname", "422", "reserved")))).toBe(
      NICKNAME_RESERVED_MESSAGE,
    );
  });
});
