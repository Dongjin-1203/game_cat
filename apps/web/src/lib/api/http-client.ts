// 실제 API 클라이언트. 브라우저는 같은 주소의 /api/v1을 부르고 웹 서버가 API로 넘긴다(next.config.ts rewrites).
// 경로·요청·응답 타입은 모두 openapi.yaml에서 만든 schema.d.ts에서 온다.
import type { ApiClient } from "./client";
import type { operations, paths } from "./schema";
import { ApiError, type ApiErrorBody, GAME_ID, NetworkError, UNEXPECTED_RESPONSE } from "./types";

const BASE_PATH = "/api/v1";
/** 목록 한 쪽의 행 수(front-requests "페이지네이션"). */
const PAGE_SIZE = 20;
const TIMEOUT_MS = 15_000;
/** 결과 저장은 서버가 리플레이를 다시 돌리고 AI 입력까지 대조하므로 더 기다린다(next.config.ts proxyTimeout과 맞춘다). */
const RESULT_TIMEOUT_MS = 120_000;

type Method = "get" | "post" | "put" | "delete";
type Json<R> = R extends { content: { "application/json": infer Body } } ? Body : void;
type Responses<Op extends keyof operations> = operations[Op]["responses"];
/** 그 요청의 성공(2xx) 응답 본문. */
type Success<Op extends keyof operations> = {
  [Status in keyof Responses<Op>]: Status extends 200 | 201 | 204 ? Json<Responses<Op>[Status]> : never;
}[keyof Responses<Op>];
type Body<Op extends keyof operations> = operations[Op] extends { requestBody: { content: { "application/json": infer B } } }
  ? B
  : never;

interface RequestOptions<Op extends keyof operations> {
  params?: Record<string, string>;
  query?: Record<string, string | number | null | undefined>;
  body?: Body<Op>;
  timeoutMs?: number;
}

function buildUrl(path: string, params: Record<string, string>, query: RequestOptions<never>["query"] = {}): string {
  const filled = path.replace(/\{(\w+)\}/g, (_, name: string) => encodeURIComponent(params[name]));
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== null && value !== undefined) search.set(key, String(value));
  }
  return `${BASE_PATH}${filled}${search.size > 0 ? `?${search}` : ""}`;
}

function isErrorBody(value: unknown): value is ApiErrorBody {
  return typeof value === "object" && value !== null && typeof (value as { code?: unknown }).code === "string";
}

/** openapi.yaml `RetryAfter`: 초 단위 정수. 결과 보관 기한(24시간)보다 길게는 기다리지 않는다(setTimeout 한도도 넘지 않는다). */
const MAX_RETRY_AFTER_S = 24 * 60 * 60;
function parseRetryAfter(value: string | null): number | null {
  const seconds = value === null || value.trim() === "" ? NaN : Number(value);
  return Number.isFinite(seconds) && seconds >= 0 ? Math.min(seconds, MAX_RETRY_AFTER_S) * 1000 : null;
}

/** 프록시 오류처럼 명세의 오류 본문이 아니면 서버 오류로 본다. */
async function toApiError(response: Response): Promise<ApiError> {
  const body: unknown = await response.json().catch(() => null);
  return new ApiError(
    response.status,
    isErrorBody(body) ? body : { code: "INTERNAL_ERROR", message: UNEXPECTED_RESPONSE },
    parseRetryAfter(response.headers.get("Retry-After")),
  );
}

export function createHttpClient(fetchImpl: typeof fetch = (...args) => fetch(...args)): ApiClient {
  async function request<Op extends keyof operations>(
    method: Method,
    path: keyof paths,
    { params = {}, query, body, timeoutMs = TIMEOUT_MS }: RequestOptions<Op> = {},
  ): Promise<Success<Op>> {
    const url = buildUrl(path, { game_id: GAME_ID, ...params }, query);
    let response: Response;
    try {
      response = await fetchImpl(url, {
        method: method.toUpperCase(),
        credentials: "same-origin",
        cache: "no-store",
        signal: AbortSignal.timeout(timeoutMs),
        ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
      });
      if (response.ok) return (response.status === 204 ? undefined : await response.json()) as Success<Op>;
    } catch (cause) {
      throw new NetworkError(cause);
    }
    throw await toApiError(response);
  }

  return {
    getMe: () => request<"getMe">("get", "/me"),
    loginWithGoogle: (idToken) => request<"loginWithGoogle">("post", "/auth/google", { body: { id_token: idToken } }),
    logout: () => request<"logout">("post", "/auth/logout"),
    setNickname: (nickname) => request<"setNickname">("put", "/me/nickname", { body: { nickname } }),
    getGuestSummary: () => request<"getGuestSummary">("get", "/guests/me"),
    claimGuestMatches: () => request<"claimGuestMatches">("post", "/me/guest-claims"),
    listOpponents: () => request<"listOpponents">("get", "/games/{game_id}/opponents"),
    startMatch: (opponentId) =>
      request<"startMatch">("post", "/games/{game_id}/matches", { body: { opponent_id: opponentId } }),
    submitMatchResult: (matchId, body) =>
      request<"submitMatchResult">("post", "/games/{game_id}/matches/{match_id}/result", {
        params: { match_id: matchId },
        body,
        timeoutMs: RESULT_TIMEOUT_MS,
      }),
    getMyStats: () => request<"getMyStats">("get", "/games/{game_id}/me/stats"),
    listMyMatches: ({ result, cursor }) =>
      request<"listMyMatches">("get", "/games/{game_id}/me/matches", { query: { result, cursor, limit: PAGE_SIZE } }),
    getMyMatchReplay: (matchId) =>
      request<"getMyMatchReplay">("get", "/games/{game_id}/me/matches/{match_id}/replay", { params: { match_id: matchId } }),
    getLeaderboard: ({ filter, cursor }) =>
      request<"getLeaderboard">("get", "/games/{game_id}/leaderboard", { query: { filter, cursor, limit: PAGE_SIZE } }),
    getMyLeaderboardCard: () => request<"getMyLeaderboardCard">("get", "/games/{game_id}/leaderboard/me"),
    deleteMyMatches: (body) => request<"deleteMyMatches">("delete", "/games/{game_id}/me/matches", { body }),
    deleteMe: (body) => request<"deleteMe">("delete", "/me", { body }),
  };
}
