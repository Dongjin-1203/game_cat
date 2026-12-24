import { readFileSync } from "node:fs";
import path from "node:path";

import type { Page, Route } from "@playwright/test";

import { apiExamples } from "../../src/lib/api/examples.gen";

interface Reply {
  status: number;
  body?: unknown;
  headers?: Record<string, string>;
}
type Handler = Reply | "offline" | "hang" | ((request: { body: unknown; count: number; query: URLSearchParams }) => Reply | "offline");

export const error = (status: number, code: string, fields?: Record<string, string>): Reply => ({
  status,
  body: { code, message: "synthetic", ...(fields ? { fields } : {}) },
});
export const ok = (body: unknown, status = 200): Reply => ({ status, body });

/** 배포 manifest의 상대 목록. character_key가 없으면 서버처럼 id를 넣는다. openapi.yaml 예시의 모델 값은 지금 코어와 규칙 버전이 달라 경기를 열 수 없다. */
function opponents() {
  const file = path.join(import.meta.dirname, "../../public/models/manifest.json");
  const { models } = JSON.parse(readFileSync(file, "utf-8")) as { models: Record<string, unknown>[] };
  return models.map(({ id, name, tagline, difficulty, algo, elo, file: url, character_key: key, ...model }) => ({
    opponent_id: id, name, tagline, difficulty, algorithm: algo, elo, character_key: key ?? id, deployed_at: "2026-12-24T00:00:00Z", model: { ...model, url },
  }));
}

const MATCH = {
  game_id: "volleyball", match_id: "c7a4e210-0000-4000-8000-00000000e2e0", seed: 7, user_side: "left", started_at: "2026-12-24T00:00:00Z",
  opponent: { opponent_id: "volley-easy", name: "아기 고양이", difficulty: "easy", algorithm: "dqn" },
};

const GUEST: Record<string, Handler> = {
  "GET /me": error(401, "UNAUTHORIZED"),
  "GET /guests/me": ok({ match_count: 0 }),
  "GET /opponents": ok({ items: opponents() }),
  "POST /matches": ok(MATCH, 201),
  "POST /result": ok(apiExamples.submitMatchResult["200"].guest_completed),
  "POST /auth/logout": { status: 204 },
  "POST /auth/google": ok(apiExamples.loginWithGoogle["200"].returning_user),
  "POST /me/guest-claims": ok(apiExamples.claimGuestMatches["200"].nothing_to_migrate),
  "GET /leaderboard": ok(apiExamples.getLeaderboard["200"].guest_view),
};
const MEMBER: Record<string, Handler> = {
  ...GUEST,
  "GET /me": ok(apiExamples.getMe["200"].with_nickname),
  "POST /result": ok(apiExamples.submitMatchResult["200"].member_win),
  "GET /me/stats": ok(apiExamples.getMyStats["200"].active),
  "GET /me/matches": ok(apiExamples.listMyMatches["200"].page),
  "GET /leaderboard": ok(apiExamples.getLeaderboard["200"].all),
  "GET /leaderboard/me": ok(apiExamples.getMyLeaderboardCard["200"].ranked_below_ai),
};

/**
 * 브라우저의 /api/v1 요청에 정해 둔 응답을 준다(서버까지 가지 않는다). 실제 클라이언트의 오류 처리를 검사한다.
 * 요청 이름은 "메서드 경로"이고 `/games/volleyball`과 경기 ID는 뺀다. 돌려주는 배열에 부른 순서가 쌓인다.
 */
export async function fakeApi(page: Page, as: "guest" | "member", overrides: Record<string, Handler> = {}) {
  const handlers = { ...(as === "member" ? MEMBER : GUEST), ...overrides };
  const calls: string[] = [];
  await page.route("**/api/v1/**", async (route: Route) => {
    const request = route.request();
    const { pathname, searchParams } = new URL(request.url());
    const name = `${request.method()} ${pathname.replace("/api/v1", "").replace("/games/volleyball", "").replace(/\/matches\/[^/]+\/result/, "/result").replace(/\/me\/matches\/[^/]+\/replay/, "/replay")}`;
    calls.push(name);
    let reply = handlers[name];
    if (typeof reply === "function") reply = reply({ body: request.postDataJSON(), count: calls.filter((c) => c === name).length, query: searchParams });
    if (reply === "hang") return;
    if (reply === "offline") return route.abort("internetdisconnected");
    if (!reply) throw new Error(`정해 두지 않은 요청: ${name}`);
    await route.fulfill({ status: reply.status, headers: reply.headers, ...(reply.body === undefined ? {} : { json: reply.body }) });
  });
  return calls;
}
