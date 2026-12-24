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
  ) {
    super(`${status} ${body.code}`);
    this.name = "ApiError";
  }
}

export function isApiError(error: unknown, code?: ApiErrorBody["code"]): error is ApiError {
  return error instanceof ApiError && (code === undefined || error.body.code === code);
}
