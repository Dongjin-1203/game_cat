// 가데이터 API 클라이언트. 응답은 모두 openapi.yaml 예시(examples.gen.ts)에서 꺼낸다. 값을 손으로 넣지 않는다.
// 시나리오(로그인 상태, 데이터 상태, 예시 이름)에 따라 어느 예시를 돌려줄지만 고른다.
import type { Scenario } from "../mock/scenario";
import { apiExamples } from "./examples.gen";
import {
  ApiError,
  type ApiErrorBody,
  type DeleteConfirmRequest,
  type GuestClaimResponse,
  type GuestSummary,
  type Leaderboard,
  type LeaderboardFilter,
  type LeaderboardMe,
  type LoginResponse,
  type MatchResult,
  type MatchResultFilter,
  type MatchStartResponse,
  type MyMatchList,
  type MyStats,
  type OpponentList,
  type ReplayView,
  type User,
} from "./types";

type Examples = typeof apiExamples;
type OperationId = keyof Examples;

/** openapi.yaml 예시 하나를 복사해 꺼낸다. 이름이 틀리면 타입 오류다. */
export function example<
  Op extends OperationId,
  St extends keyof Examples[Op],
  Name extends keyof Examples[Op][St],
>(operationId: Op, status: St, name: Name): Examples[Op][St][Name] {
  return structuredClone(apiExamples[operationId][status][name]);
}

/** 그 응답 상태의 예시 이름 목록(가데이터 시나리오 선택용). */
export function exampleNames<Op extends OperationId, St extends keyof Examples[Op]>(
  operationId: Op,
  status: St,
): string[] {
  return Object.keys(apiExamples[operationId][status] as object);
}

function pickExample<Op extends OperationId, St extends keyof Examples[Op]>(
  operationId: Op,
  status: St,
  name: string | null,
  fallback: keyof Examples[Op][St],
): Examples[Op][St][keyof Examples[Op][St]] {
  const bucket = apiExamples[operationId][status] as Record<string, unknown>;
  const key = name !== null && name in bucket ? name : (fallback as string);
  return structuredClone(bucket[key]) as Examples[Op][St][keyof Examples[Op][St]];
}

function apiError(status: number, body: ApiErrorBody): ApiError {
  return new ApiError(status, body);
}

const unauthorized = () => apiError(401, example("getMe", "401", "unauthorized"));
const internalError = () => apiError(500, example("getMe", "500", "internal_error"));
const notFound = () => apiError(404, example("getMyMatchReplay", "404", "not_found"));

/** `variant`가 그 요청의 오류 예시 이름(rate_limited 등)이면 그 오류를 낸다. */
function throwErrorExample(operationId: "deleteMyMatches" | "deleteMe", variant: string | null): void {
  for (const [status, bucket] of Object.entries(apiExamples[operationId])) {
    const body = (bucket as Record<string, ApiErrorBody>)[variant ?? ""];
    if (body) throw apiError(Number(status), structuredClone(body));
  }
}

export interface MockClientOptions {
  /** 응답 지연(ms). 로딩 상태가 잠깐 보이게 한다. 테스트는 0. */
  delayMs?: number;
}

export interface ApiClient {
  getMe(): Promise<User>;
  loginWithGoogle(): Promise<LoginResponse>;
  setNickname(nickname: string): Promise<User>;
  getGuestSummary(): Promise<GuestSummary>;
  claimGuestMatches(): Promise<GuestClaimResponse>;
  listOpponents(): Promise<OpponentList>;
  startMatch(opponentId: string): Promise<MatchStartResponse>;
  submitMatchResult(): Promise<MatchResult>;
  getMyStats(): Promise<MyStats>;
  listMyMatches(query: { result: MatchResultFilter; cursor?: string | null }): Promise<MyMatchList>;
  getMyMatchReplay(matchId: string): Promise<ReplayView>;
  getLeaderboard(query: { filter: LeaderboardFilter; cursor?: string | null }): Promise<Leaderboard>;
  getMyLeaderboardCard(): Promise<LeaderboardMe>;
  /** 이 게임의 내 기록을 지운다. 계정은 남는다. */
  deleteMyMatches(body: DeleteConfirmRequest): Promise<void>;
  /** 모든 게임의 기록과 회원 정보, 모든 세션을 지운다. */
  deleteMe(body: DeleteConfirmRequest): Promise<void>;
}

/**
 * 시나리오의 `state`는 화면의 주 데이터 요청에만 적용한다(`primary: true`).
 * loading은 끝나지 않는 요청, error는 500, expired는 회원 API의 401이다.
 */
export function createMockClient(scenario: Scenario, options: MockClientOptions = {}): ApiClient {
  const delayMs = options.delayMs ?? 400;
  const isMember = scenario.auth !== "guest";

  function respond<T>(
    produce: () => T,
    { primary = false, member = false }: { primary?: boolean; member?: boolean } = {},
  ): Promise<T> {
    if (primary && scenario.state === "loading") return new Promise<T>(() => {});
    return new Promise<T>((resolve, reject) => {
      setTimeout(() => {
        try {
          if (member && !isMember) throw unauthorized();
          if (member && scenario.state === "expired") throw unauthorized();
          if (primary && scenario.state === "error") throw internalError();
          resolve(produce());
        } catch (error) {
          reject(error);
        }
      }, delayMs);
    });
  }

  const empty = scenario.state === "empty";

  return {
    getMe: () =>
      respond(
        () => {
          if (!isMember) throw unauthorized();
          return scenario.auth === "new_member"
            ? example("getMe", "200", "without_nickname")
            : example("getMe", "200", "with_nickname");
        },
      ),

    loginWithGoogle: () =>
      respond(() => {
        if (scenario.variant === "login_failed") {
          throw apiError(401, example("loginWithGoogle", "401", "invalid_credentials"));
        }
        return scenario.variant === "returning_user"
          ? example("loginWithGoogle", "200", "returning_user")
          : example("loginWithGoogle", "200", "first_login");
      }),

    setNickname: () =>
      respond(
        () => {
          if (scenario.variant === "nickname_taken") {
            throw apiError(409, example("setNickname", "409", "nickname_taken"));
          }
          return example("setNickname", "200", "saved");
        },
        { member: true },
      ),

    getGuestSummary: () =>
      respond(() =>
        isMember || empty
          ? example("getGuestSummary", "200", "no_cookie")
          : example("getGuestSummary", "200", "has_matches"),
      ),

    claimGuestMatches: () =>
      respond(() =>
        empty
          ? example("claimGuestMatches", "200", "nothing_to_migrate")
          : example("claimGuestMatches", "200", "migrated"),
      ),

    listOpponents: () =>
      respond(
        () => (empty ? example("listOpponents", "200", "empty") : example("listOpponents", "200", "deployed")),
        { primary: true },
      ),

    startMatch: () => respond(() => example("startMatch", "201", "started")),

    submitMatchResult: () =>
      respond(
        () => {
          const fallback = isMember ? "member_win" : "guest_completed";
          return pickExample("submitMatchResult", "200", scenario.variant, fallback);
        },
        { primary: true, member: isMember },
      ),

    getMyStats: () =>
      respond(
        () => (empty ? example("getMyStats", "200", "no_matches") : example("getMyStats", "200", "active")),
        { primary: true, member: true },
      ),

    listMyMatches: ({ result, cursor }) =>
      respond(
        () => {
          // 커서 다음 페이지 예시는 없어서 마지막 페이지(빈 목록)로 본다.
          if (empty || cursor) return example("listMyMatches", "200", "empty");
          const page = example("listMyMatches", "200", "page");
          // 결과 필터는 서버가 한다. 가데이터는 같은 규칙(loss는 포기 포함)으로 예시를 거른다.
          if (result !== "all") page.items = page.items.filter((item) => item.result === result);
          return page;
        },
        { primary: true, member: true },
      ),

    getMyMatchReplay: (matchId) =>
      respond(
        () => {
          const names = exampleNames("getMyMatchReplay", "200");
          const name = names.find(
            (n) => pickExample("getMyMatchReplay", "200", n, "replay").match_id === matchId,
          );
          if (!name) throw notFound();
          return pickExample("getMyMatchReplay", "200", name, "replay");
        },
        { primary: true, member: true },
      ),

    getLeaderboard: ({ filter, cursor }) =>
      respond(
        () => {
          if (empty || cursor) return example("getLeaderboard", "200", "empty");
          const board =
            filter === "user"
              ? example("getLeaderboard", "200", "filter_user")
              : filter === "ai"
                ? example("getLeaderboard", "200", "filter_ai")
                : isMember
                  ? example("getLeaderboard", "200", "all")
                  : example("getLeaderboard", "200", "guest_view");
          // 서버는 세션이 없으면 모든 행을 is_me: false로 준다(openapi.yaml getLeaderboard).
          if (!isMember) for (const row of board.items) row.is_me = false;
          return board;
        },
        { primary: true },
      ),

    getMyLeaderboardCard: () =>
      respond(
        () => {
          if (scenario.auth === "new_member") return example("getMyLeaderboardCard", "200", "unranked");
          return pickExample("getMyLeaderboardCard", "200", scenario.variant, "ranked_below_ai");
        },
        { member: true },
      ),

    deleteMyMatches: () => respond(() => throwErrorExample("deleteMyMatches", scenario.variant), { member: true }),

    deleteMe: () => respond(() => throwErrorExample("deleteMe", scenario.variant), { member: true }),
  };
}
