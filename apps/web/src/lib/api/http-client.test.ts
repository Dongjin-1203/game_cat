import { describe, expect, it, vi } from "vitest";

import { createHttpClient } from "./http-client";
import { example } from "./mock-client";
import { ApiError, isApiError, NetworkError } from "./types";

const DELETE_BODY = { confirm: true, user_id: "8f1c2a7e-0000-4000-8000-000000000001" } as const;
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });

function setup(respond: () => Response | Promise<Response>) {
  const fetchMock = vi.fn<typeof fetch>(async () => respond());
  const call = () => {
    const [url, init] = fetchMock.mock.calls[0];
    return { url, method: init?.method, body: init?.body === undefined ? undefined : JSON.parse(String(init.body)) };
  };
  return { client: createHttpClient(fetchMock), call };
}

describe("실제 API 클라이언트", () => {
  it("같은 주소의 /api/v1로 보내고 응답 본문을 돌려준다", async () => {
    const stats = example("getMyStats", "200", "active");
    const { client, call } = setup(() => json(200, stats));
    await expect(client.getMyStats()).resolves.toEqual(stats);
    expect(call()).toEqual({ url: "/api/v1/games/volleyball/me/stats", method: "GET", body: undefined });
  });

  it("목록은 20개씩 부르고 커서는 있을 때만 붙인다", async () => {
    const page = example("listMyMatches", "200", "empty");
    const first = setup(() => json(200, page));
    await first.client.listMyMatches({ result: "loss", cursor: null });
    expect(first.call().url).toBe("/api/v1/games/volleyball/me/matches?result=loss&limit=20");
    const next = setup(() => json(200, page));
    await next.client.getLeaderboard({ filter: "ai", cursor: "a+b=" });
    expect(next.call().url).toBe("/api/v1/games/volleyball/leaderboard?filter=ai&cursor=a%2Bb%3D&limit=20");
  });

  it.each([
    ["로그인", "loginWithGoogle", ["synthetic"], "POST", "/auth/google", { id_token: "synthetic" }],
    ["닉네임", "setNickname", ["냥냥"], "PUT", "/me/nickname", { nickname: "냥냥" }],
    ["경기 시작", "startMatch", ["volley-easy"], "POST", "/games/volleyball/matches", { opponent_id: "volley-easy" }],
    ["기록 이전", "claimGuestMatches", [], "POST", "/me/guest-claims", undefined],
    ["기록 삭제", "deleteMyMatches", [DELETE_BODY], "DELETE", "/games/volleyball/me/matches", DELETE_BODY],
    ["계정 삭제", "deleteMe", [DELETE_BODY], "DELETE", "/me", DELETE_BODY],
  ] as const)("%s 요청의 주소와 본문", async (_, name, args, method, path, body) => {
    const { client, call } = setup(() => json(200, {}));
    await (client[name] as (...values: readonly unknown[]) => Promise<unknown>)(...args);
    expect(call()).toEqual({ url: `/api/v1${path}`, method, body });
  });

  it("경기 ID를 경로에 넣어 결과를 보낸다", async () => {
    const { client, call } = setup(() => json(200, {}));
    const replay = { game_id: "volleyball", version: 2, rules_version: 3, seed: 1, inputs: "AA==" };
    await client.submitMatchResult("m/1", { end_reason: "completed", rules_version: 3, replay });
    expect(call().url).toBe("/api/v1/games/volleyball/matches/m%2F1/result");
    expect(call().body.replay).toEqual(replay);
  });

  it("204는 본문 없이 끝난다", async () => {
    const { client } = setup(() => new Response(null, { status: 204 }));
    await expect(client.logout()).resolves.toBeUndefined();
  });

  it("명세의 오류 본문을 ApiError로 던진다", async () => {
    const { client } = setup(() => json(401, { code: "UNAUTHORIZED", message: "x" }));
    const error = await client.getMe().catch((e: unknown) => e);
    expect(isApiError(error, "UNAUTHORIZED")).toBe(true);
    expect((error as ApiError).status).toBe(401);
  });

  it("오류 본문이 명세와 다르면(프록시 오류 등) 서버 오류로 본다", async () => {
    const { client } = setup(() => new Response("Internal Server Error", { status: 500 }));
    expect(isApiError(await client.getMe().catch((e: unknown) => e), "INTERNAL_ERROR")).toBe(true);
  });

  it.each([
    ["20", 20_000],
    ["99999999", 86_400_000],
    [null, null],
    ["soon", null],
  ])("Retry-After %s를 읽는다", async (header, expected) => {
    const headers = header === null ? undefined : { "Retry-After": header };
    const { client } = setup(() => new Response('{"code":"RATE_LIMITED","message":"x"}', { status: 429, headers }));
    expect(((await client.getMe().catch((e: unknown) => e)) as ApiError).retryAfterMs).toBe(expected);
  });

  it("응답을 받지 못하면 NetworkError를 던진다", async () => {
    const { client } = setup(() => Promise.reject(new TypeError("Failed to fetch")));
    await expect(client.getMe()).rejects.toBeInstanceOf(NetworkError);
  });
});
