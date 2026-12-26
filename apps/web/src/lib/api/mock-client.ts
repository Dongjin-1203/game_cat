// 가데이터 API 클라이언트. 응답은 모두 openapi.yaml 예시(examples.gen.ts)에서 꺼낸다. 값을 손으로 넣지 않는다.
// 시나리오(로그인 상태, 데이터 상태, 예시 이름)에 따라 어느 예시를 돌려줄지만 고른다.
import type { Scenario } from "../mock/scenario";
import type { ApiClient } from "./client";
import { apiExamples } from "./examples.gen";
import { ApiError, type ApiErrorBody } from "./types";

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

/**
 * 시나리오의 `state`는 화면의 주 데이터 요청에만 적용한다(`primary: true`).
 * loading은 끝나지 않는 요청, error는 500, expired는 회원 API의 401이다.
 */
export function createMockClient(scenario: Scenario, options: MockClientOptions = {}): ApiClient {
  const delayMs = options.delayMs ?? 400;
  // 이 탭에서 로그인·로그아웃하면 바뀐다.
  let auth = scenario.auth;
  let expired = scenario.state === "expired";
  const isMember = () => auth !== "guest";

  function respond<T>(
    produce: () => T,
    { primary = false, member = false }: { primary?: boolean; member?: boolean } = {},
  ): Promise<T> {
    if (primary && scenario.state === "loading") return new Promise<T>(() => {});
    return new Promise<T>((resolve, reject) => {
      setTimeout(() => {
        try {
          if (member && !isMember()) throw unauthorized();
          if (member && expired) throw unauthorized();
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
          // 만료된 쿠키는 /me도 401이다. 만료 안내를 닫을 때 다시 확인하므로 실제 서버와 맞춘다(S115-01).
          if (!isMember() || expired) throw unauthorized();
          return auth === "new_member"
            ? example("getMe", "200", "without_nickname")
            : example("getMe", "200", "with_nickname");
        },
      ),

    loginWithGoogle: () =>
      respond(() => {
        if (scenario.variant === "login_failed") {
          throw apiError(401, example("loginWithGoogle", "401", "invalid_credentials"));
        }
        const login =
          scenario.variant === "returning_user"
            ? example("loginWithGoogle", "200", "returning_user")
            : example("loginWithGoogle", "200", "first_login");
        auth = login.user.nickname === null ? "new_member" : "member";
        expired = false;
        return login;
      }),

    logout: () =>
      respond(() => {
        auth = "guest";
      }),

    setNickname: () =>
      respond(
        () => {
          if (scenario.variant === "nickname_taken") {
            throw apiError(409, example("setNickname", "409", "nickname_taken"));
          }
          auth = "member";
          return example("setNickname", "200", "saved");
        },
        { member: true },
      ),

    getGuestSummary: () =>
      respond(() =>
        isMember() || empty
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
          const fallback = isMember() ? "member_win" : "guest_completed";
          return pickExample("submitMatchResult", "200", scenario.variant, fallback);
        },
        { primary: true, member: isMember() },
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
                : isMember()
                  ? example("getLeaderboard", "200", "all")
                  : example("getLeaderboard", "200", "guest_view");
          // 서버는 세션이 없으면 모든 행을 is_me: false로 준다(openapi.yaml getLeaderboard).
          if (!isMember()) for (const row of board.items) row.is_me = false;
          return board;
        },
        { primary: true },
      ),

    getMyLeaderboardCard: () =>
      respond(
        () => {
          if (auth === "new_member") return example("getMyLeaderboardCard", "200", "unranked");
          return pickExample("getMyLeaderboardCard", "200", scenario.variant, "ranked_below_ai");
        },
        { member: true },
      ),

    deleteMyMatches: () => respond(() => throwErrorExample("deleteMyMatches", scenario.variant), { member: true }),

    deleteMe: () =>
      respond(
        () => {
          throwErrorExample("deleteMe", scenario.variant);
          auth = "guest";
        },
        { member: true },
      ),
  };
}
