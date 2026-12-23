// L-02 닉네임 규칙(openapi.yaml setNickname): 앞뒤 공백을 지우고 NFC 정규화한 뒤 2~12자, 한글·영문·숫자만.
// 중복·예약어는 서버가 판정한다. 화면은 형식만 먼저 확인한다.
import { isApiError } from "@/lib/api/types";

export const NICKNAME_PATTERN = /^[가-힣A-Za-z0-9]{2,12}$/;
export const NICKNAME_FORMAT_MESSAGE = "2~12자, 한글·영문·숫자만 쓸 수 있어요";
export const NICKNAME_TAKEN_MESSAGE = "이미 쓰는 닉네임이에요";
export const NICKNAME_RESERVED_MESSAGE = "쓸 수 없는 닉네임이에요";

export function normalizeNickname(value: string): string {
  return value.trim().normalize("NFC");
}

/** 형식이 맞으면 null, 아니면 화면 문구. */
export function validateNickname(value: string): string | null {
  return NICKNAME_PATTERN.test(normalizeNickname(value)) ? null : NICKNAME_FORMAT_MESSAGE;
}

/** 서버 오류를 화면 문구로. 모르는 오류는 null(일반 실패 문구를 쓴다). */
export function nicknameErrorMessage(error: unknown): string | null {
  if (isApiError(error, "NICKNAME_TAKEN")) return NICKNAME_TAKEN_MESSAGE;
  if (isApiError(error, "VALIDATION_ERROR")) {
    return error.body.fields?.nickname === "RESERVED" ? NICKNAME_RESERVED_MESSAGE : NICKNAME_FORMAT_MESSAGE;
  }
  return null;
}
