// 화면이 쓰는 API 타입. 모두 openapi.yaml에서 생성한 schema.d.ts(npm run api:types)의 별칭이다.
import type { components } from "./schema";

type S = components["schemas"];

export type ApiErrorBody = S["Error"];
export type User = S["User"];
export type DeleteConfirmRequest = S["DeleteConfirmRequest"];
export type LoginResponse = S["LoginResponse"];
export type GuestSummary = S["GuestSummary"];
export type GuestClaimResponse = S["GuestClaimResponse"];
export type Opponent = S["Opponent"];
export type OpponentList = S["OpponentList"];
export type OpponentRef = S["OpponentRef"];
export type Difficulty = S["Difficulty"];
export type MatchStartResponse = S["MatchStartResponse"];
export type MatchResultRequest = S["MatchResultRequest"];
export type MatchResult = S["MatchResult"];
export type MatchRecord = S["MatchRecord"];
export type MyStats = S["MyStats"];
export type MyMatchItem = S["MyMatchItem"];
export type MyMatchList = S["MyMatchList"];
export type MatchResultFilter = S["MatchResultFilter"];
export type ReplayView = S["ReplayView"];
export type Leaderboard = S["Leaderboard"];
export type LeaderboardRow = S["LeaderboardRow"];
export type LeaderboardFilter = S["LeaderboardFilter"];
export type LeaderboardMe = S["LeaderboardMe"];

/** 웹이 고정으로 쓰는 게임 ID(openapi.yaml: 등록 게임은 volleyball 하나). */
export const GAME_ID = "volleyball";

/** API 오류. 화면은 `body.code`로 분기하고 `message`를 그대로 보이지 않는다. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly body: ApiErrorBody,
    /** `Retry-After`(ms). 헤더가 없으면 null. */
    readonly retryAfterMs: number | null = null,
  ) {
    super(`${status} ${body.code}`);
    this.name = "ApiError";
  }
}

/** 본문이 명세와 다른 오류 응답(프록시 오류 등)에 넣는 문구. 서버가 준 오류가 아니다. */
export const UNEXPECTED_RESPONSE = "unexpected response";

/** 응답을 받지 못했다(연결 끊김, 시간 초과). */
export class NetworkError extends Error {
  constructor(cause?: unknown) {
    super("network error", { cause });
    this.name = "NetworkError";
  }
}

export function isApiError(error: unknown, code?: ApiErrorBody["code"]): error is ApiError {
  return error instanceof ApiError && (code === undefined || error.body.code === code);
}
