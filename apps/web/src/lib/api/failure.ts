// API 실패를 화면 처리로 나눈다(front-requests 1절 "오류 응답", Q11 문구).
import { isApiError } from "./types";

export const RATE_LIMITED_MESSAGE = "잠시 후 다시 시도해 주세요";
export const OUTDATED_MESSAGE = "새 버전이 나왔어요. 새로 고침해 주세요";

/** 너무 잦은 요청이면 그 안내, 아니면 그 화면의 실패 문구. */
export function failureMessage(error: unknown, fallback: string): string {
  return isApiError(error, "RATE_LIMITED") ? RATE_LIMITED_MESSAGE : fallback;
}

/**
 * 결과 저장 실패의 종류.
 *   expired   로그인이 만료됐다. L-01을 열고, 다시 로그인하면 보낸다
 *   retry     다시 보내면 될 수 있다(연결 끊김, 서버 오류, 너무 잦음). 잠시 뒤 저절로 다시 보낸다
 *   outdated  열어 둔 화면이 옛 버전이다. 새로 고침을 안내한다
 *   rejected  지금 다시 보내도 같은 결과다. 저절로 다시 보내지 않는다
 */
export type SaveFailure = "expired" | "retry" | "outdated" | "rejected";

export function classifySaveFailure(error: unknown): SaveFailure {
  if (!isApiError(error)) return "retry";
  const { code, fields } = error.body;
  switch (code) {
    case "UNAUTHORIZED":
      return "expired";
    case "RATE_LIMITED":
    case "INTERNAL_ERROR":
      return "retry";
    case "RULES_OUTDATED":
      return "outdated";
    case "REPLAY_REJECTED":
      return fields?.replay === "UNSUPPORTED_VERSION" ? "outdated" : "rejected";
    default:
      return "rejected";
  }
}

/** 다시 보내도 저장되지 않는다: 경기 없음(404), 이미 기록됨·주인 다름·규칙 버전 지남(409), 내용 거부(422). 보관한 결과를 지운다. */
export const isFinalSaveFailure = (error: unknown) => isApiError(error) && [404, 409, 422].includes(error.status);
