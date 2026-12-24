// API 실패를 화면 처리로 나눈다(front-requests 1절 "오류 응답", Q11 문구).
import { isApiError, NetworkError, UNEXPECTED_RESPONSE } from "./types";

export const RATE_LIMITED_MESSAGE = "잠시 후 다시 시도해 주세요";
export const OUTDATED_MESSAGE = "새 버전이 나왔어요. 새로 고침해 주세요";

/** 너무 잦은 요청이면 그 안내, 아니면 그 화면의 실패 문구. */
export function failureMessage(error: unknown, fallback: string): string {
  return isApiError(error, "RATE_LIMITED") ? RATE_LIMITED_MESSAGE : fallback;
}

/** 게스트로 한 경기의 결과를 보내지 못한 채 기록 이전이 끝났다. 게스트 쿠키가 없어져 더 보낼 수 없다. */
export const guestResultsLostMessage = (count: number) => `로그인 전 경기 결과 ${count}건은 저장되지 않았어요`;

/** 보관한 결과의 주인이나 삭제하려던 계정이 지금 로그인한 계정과 다르다. 저장하거나 지운 것이 없다. */
export class OtherOwnerError extends Error {}

/** 서버가 요청을 처리했는지 알 수 없는 실패: 연결 끊김, 시간 초과, 웹 서버가 API의 응답을 받지 못함(명세와 다른 5xx). */
export const isUnansweredFailure = (error: unknown) =>
  error instanceof NetworkError || (isApiError(error) && error.status >= 500 && error.body.message === UNEXPECTED_RESPONSE);

/** 삭제 요청의 응답을 받지 못했고, 다시 확인해도 지워졌는지 알 수 없다. */
export class DeletionUnconfirmedError extends Error {}

/**
 * 결과 저장 실패의 종류.
 *   expired   로그인이 만료됐다. L-01을 열고, 다시 로그인하면 보낸다
 *   held      지금 로그인한 계정의 경기가 아니다. 그 계정(게스트 경기면 게스트)으로 돌아오면 보낸다
 *   retry     다시 보내면 될 수 있다(연결 끊김, 서버 오류, 너무 잦음). 잠시 뒤 저절로 다시 보낸다
 *   outdated  열어 둔 화면이 옛 버전이다. 새로 고침을 안내한다
 *   rejected  지금 다시 보내도 같은 결과다. 저절로 다시 보내지 않는다
 */
export type SaveFailure = "expired" | "held" | "retry" | "outdated" | "rejected";

export function classifySaveFailure(error: unknown): SaveFailure {
  if (error instanceof OtherOwnerError) return "held";
  if (!isApiError(error)) return "retry";
  const { code, fields } = error.body;
  // 본문이 명세와 다른 404(앞단 오류 화면 등)도 보관한 결과를 지우므로 다시 시도할 수 없다.
  if (isFinalSaveFailure(error) && code === "INTERNAL_ERROR") return "rejected";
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
