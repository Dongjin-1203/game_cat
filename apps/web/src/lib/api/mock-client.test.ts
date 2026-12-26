import { describe, expect, it } from "vitest";

import { parseScenario } from "../mock/scenario";
import { createMockClient, example } from "./mock-client";
import { ApiError, isApiError } from "./types";

// 가데이터 클라이언트는 본문을 보지 않는다.
const BODY = {} as Parameters<ReturnType<typeof createMockClient>["submitMatchResult"]>[1];

const client = (query: string) => createMockClient(parseScenario(new URLSearchParams(query)), { delayMs: 0 });

describe("가데이터 클라이언트", () => {
  it("응답은 openapi.yaml 예시 그대로다", async () => {
    await expect(client("as=member").getMyStats()).resolves.toEqual(example("getMyStats", "200", "active"));
    await expect(client("").listOpponents()).resolves.toEqual(example("listOpponents", "200", "deployed"));
  });

  it("게스트는 회원 API에서 401을 받는다", async () => {
    const error = await client("").getMyStats().catch((e: unknown) => e);
    expect(isApiError(error, "UNAUTHORIZED")).toBe(true);
    expect((error as ApiError).status).toBe(401);
  });

  it("빈 상태·오류 상태를 고른다", async () => {
    await expect(client("as=member&state=empty").getMyStats()).resolves.toEqual(
      example("getMyStats", "200", "no_matches"),
    );
    const error = await client("state=error").listOpponents().catch((e: unknown) => e);
    expect(isApiError(error, "INTERNAL_ERROR")).toBe(true);
  });

  it("로그인 만료(expired)는 회원 API를 401로 만든다", async () => {
    const error = await client("as=member&state=expired").submitMatchResult("mock", BODY).catch((e: unknown) => e);
    expect(isApiError(error, "UNAUTHORIZED")).toBe(true);
    // 만료 안내를 닫을 때 다시 확인하는 GET /me도 실제 서버처럼 401이다(S115-01).
    const me = await client("as=member&state=expired").getMe().catch((e: unknown) => e);
    expect(isApiError(me, "UNAUTHORIZED")).toBe(true);
  });

  it("전적 필터: loss는 포기를 포함한다", async () => {
    const page = await client("as=member").listMyMatches({ result: "loss" });
    expect(page.items.length).toBeGreaterThan(0);
    expect(page.items.every((m) => m.result === "loss")).toBe(true);
    expect(page.items.some((m) => m.status === "forfeit")).toBe(true);
  });

  it("게스트가 보는 리더보드는 모든 행이 is_me: false다", async () => {
    const board = await client("").getLeaderboard({ filter: "user" });
    expect(board.items.every((row) => !row.is_me)).toBe(true);
  });

  it("결과 예시를 variant로 고른다(30분 상한)", async () => {
    await expect(client("as=member&variant=member_time_limit_forfeit").submitMatchResult("mock", BODY)).resolves.toEqual(
      example("submitMatchResult", "200", "member_time_limit_forfeit"),
    );
    await expect(client("").submitMatchResult("mock", BODY)).resolves.toEqual(
      example("submitMatchResult", "200", "guest_completed"),
    );
  });

  it("리플레이는 경기 ID로 예시를 찾고, 없으면 404다", async () => {
    const replay = await client("as=member").getMyMatchReplay("c7a4e210-0000-4000-8000-000000001003");
    expect(replay.frames).toBe(108000);
    const error = await client("as=member").getMyMatchReplay("c7a4e210-0000-4000-8000-00000000ffff").catch((e: unknown) => e);
    expect(isApiError(error, "NOT_FOUND")).toBe(true);
  });

  it("예시를 꺼낼 때마다 복사본을 준다", () => {
    const a = example("getMyStats", "200", "active");
    a.elo = 0;
    expect(example("getMyStats", "200", "active").elo).not.toBe(0);
  });
});
