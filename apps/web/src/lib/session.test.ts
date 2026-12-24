import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ApiClient } from "./api/client";
import { example } from "./api/mock-client";
import { ApiError, type ApiErrorBody, NetworkError } from "./api/types";
import type { KeyValueStore } from "./browser-store";
import { PENDING_RESULTS_KEY, PendingResults } from "./pending-results";
import { LOGGED_OUT_KEY, Session } from "./session";

const fail = (status: number, code: ApiErrorBody["code"], retryAfterMs: number | null = null) =>
  new ApiError(status, { code, message: "synthetic" }, retryAfterMs);

const BODY = {
  end_reason: "completed",
  rules_version: 3,
  replay: { game_id: "volleyball", version: 2, rules_version: 3, seed: 1, inputs: "AA==" },
} as const;
const result = (match_id: string, owner: "member" | "guest") => ({ match_id, owner, body: BODY });

function memoryStore(): KeyValueStore {
  const map = new Map<string, string>();
  return { get: (k) => map.get(k) ?? null, set: (k, v) => void map.set(k, v), remove: (k) => void map.delete(k) };
}

/** 부른 순서를 남기는 가짜 API. 필요한 응답만 바꾼다. */
function setup(overrides: Partial<ApiClient> = {}) {
  const calls: string[] = [];
  const responses: Partial<ApiClient> = {
    getMe: async () => example("getMe", "200", "with_nickname"),
    loginWithGoogle: async () => example("loginWithGoogle", "200", "returning_user"),
    claimGuestMatches: async () => example("claimGuestMatches", "200", "migrated"),
    logout: async () => undefined,
    submitMatchResult: async () => example("submitMatchResult", "200", "member_win"),
    ...overrides,
  };
  const client = Object.fromEntries(
    Object.entries(responses).map(([name, respond]) => [
      name,
      (...args: unknown[]) => {
        calls.push(name === "submitMatchResult" ? `submit:${args[0]}` : name);
        return (respond as (...values: unknown[]) => unknown)(...args);
      },
    ]),
  ) as unknown as ApiClient;
  const session = new Session(client, store);
  return { session, calls };
}

let store: KeyValueStore;
const pending = () => new PendingResults(store).list().map((e) => e.match_id);
const keep = (id: string, owner: "member" | "guest", saved_at = new Date().toISOString()) =>
  new PendingResults(store).put({ ...result(id, owner), game_id: "volleyball", saved_at });

beforeEach(() => {
  store = memoryStore();
});

describe("앱을 열 때", () => {
  it("GET /me가 200이면 회원이고, 보관한 회원 결과를 다시 보낸다", async () => {
    keep("m1", "member");
    const { session, calls } = setup();
    await session.check();
    expect(session.getState()).toMatchObject({ status: "member", login: null });
    await vi.waitFor(() => expect(pending()).toEqual([]));
    expect(calls).toEqual(["getMe", "submit:m1"]);
  });

  it("401이면 만료 안내 없이 게스트이고, 회원 결과는 보내지 않고 둔다", async () => {
    keep("m1", "member");
    keep("g1", "guest");
    const { session, calls } = setup({ getMe: () => Promise.reject(fail(401, "UNAUTHORIZED")) });
    await session.check();
    expect(session.getState()).toMatchObject({ status: "guest", login: null });
    await vi.waitFor(() => expect(pending()).toEqual(["m1"]));
    expect(calls).not.toContain("submit:m1");
  });

  it("확인하지 못하면 unknown이고, 다시 확인하면 회원이 된다", async () => {
    const getMe = vi.fn<ApiClient["getMe"]>().mockRejectedValueOnce(new NetworkError()).mockResolvedValue(example("getMe", "200", "with_nickname"));
    const { session } = setup({ getMe });
    await session.check();
    expect(session.getState().status).toBe("unknown");
    await expect(session.ownerForNewMatch()).resolves.toBe("member");
  });
});

describe("로그인", () => {
  it("보관한 게스트 결과 → 로그인 → 기록 이전 → 회원 결과 순서로 보낸다", async () => {
    keep("m1", "member");
    keep("g1", "guest");
    const { session, calls } = setup();
    const before = session.getState().client;
    await expect(session.login("synthetic")).resolves.toEqual({ migrationExpired: false });
    await vi.waitFor(() => expect(pending()).toEqual([]));
    expect(calls).toEqual(["submit:g1", "loginWithGoogle", "claimGuestMatches", "submit:m1"]);
    expect(session.getState()).toMatchObject({ status: "member", login: null });
    expect(session.getState().client).not.toBe(before);
  });

  it("다른 계정에 이미 옮긴 게스트면 이전이 끝난 것으로 보고 알리지 않는다", async () => {
    const { session } = setup({ claimGuestMatches: () => Promise.reject(fail(409, "GUEST_ALREADY_LINKED")) });
    await expect(session.login("synthetic")).resolves.toEqual({ migrationExpired: false });
    expect(session.getState()).toMatchObject({ status: "member", login: null });
  });

  it("이전 시간이 지났으면 로그인은 유지하고 알린다", async () => {
    const { session } = setup({ claimGuestMatches: () => Promise.reject(fail(409, "GUEST_MIGRATION_EXPIRED")) });
    await expect(session.login("synthetic")).resolves.toEqual({ migrationExpired: true });
    expect(session.getState()).toMatchObject({ status: "member", login: { expired: false } });
  });

  it("로그인에 실패하면 상태를 바꾸지 않고 기록을 옮기지 않는다", async () => {
    const { session, calls } = setup({ loginWithGoogle: () => Promise.reject(fail(401, "INVALID_CREDENTIALS")) });
    session.openLogin();
    await expect(session.login("synthetic")).rejects.toBeInstanceOf(ApiError);
    expect(session.getState().login).toEqual({ expired: false });
    expect(calls).not.toContain("claimGuestMatches");
  });
});

describe("로그인 만료", () => {
  it("401이면 만료 안내로 L-01을 열고, 취소하면 게스트가 되고 남은 쿠키를 지운다", async () => {
    const { session, calls } = setup();
    await session.check();
    expect(session.handleAuthError(fail(401, "UNAUTHORIZED"))).toBe(true);
    expect(session.getState().login).toEqual({ expired: true });
    session.closeLogin();
    expect(session.getState()).toMatchObject({ status: "guest", login: null });
    expect(calls).toContain("logout");
  });

  it("다른 오류에는 L-01을 열지 않는다", () => {
    const { session } = setup();
    for (const error of [fail(500, "INTERNAL_ERROR"), fail(401, "INVALID_CREDENTIALS"), new NetworkError()]) {
      expect(session.handleAuthError(error)).toBe(false);
    }
    expect(session.getState().login).toBeNull();
  });
});

describe("로그아웃", () => {
  it("응답을 기다리지 않고 게스트가 되고, 204를 받으면 표시를 지운다", async () => {
    keep("m1", "member");
    const { session } = setup();
    session.logout();
    expect(session.getState()).toMatchObject({ status: "guest", user: null });
    expect(store.get(LOGGED_OUT_KEY)).not.toBeNull();
    await vi.waitFor(() => expect(store.get(LOGGED_OUT_KEY)).toBeNull());
    expect(pending()).toEqual(["m1"]);
  });

  it("실패하면 표시를 남기고, 다음에 열 때 회원으로 보지 않고 로그아웃을 다시 보낸다", async () => {
    const first = setup({ logout: () => Promise.reject(new NetworkError()) });
    first.session.logout();
    await vi.waitFor(() => expect(first.calls).toEqual(["logout"]));
    const second = setup();
    await second.session.check();
    expect(second.session.getState().status).toBe("guest");
    expect(second.calls).toEqual(["logout"]);
    await vi.waitFor(() => expect(store.get(LOGGED_OUT_KEY)).toBeNull());
  });

  it("로그아웃을 끝내지 못했으면 경기를 시작하지 않는다", async () => {
    store.set(LOGGED_OUT_KEY, "1");
    const { session } = setup({ logout: () => Promise.reject(new NetworkError()) });
    await session.check();
    await expect(session.ownerForNewMatch()).rejects.toBeInstanceOf(NetworkError);
  });
});

describe("결과 저장", () => {
  it("보내기 전에 보관하고, 저장되면 지운다", async () => {
    let saved: string[] = [];
    const { session } = setup({
      submitMatchResult: async () => {
        saved = pending();
        return example("submitMatchResult", "200", "member_win");
      },
    });
    await session.saveResult(result("m1", "member"));
    expect(saved).toEqual(["m1"]);
    expect(pending()).toEqual([]);
  });

  it.each([
    ["연결 끊김", new NetworkError(), true],
    ["500", fail(500, "INTERNAL_ERROR"), true],
    ["429", fail(429, "RATE_LIMITED", 20_000), true],
    ["401", fail(401, "UNAUTHORIZED"), true],
    ["404 경기 없음", fail(404, "NOT_FOUND"), false],
    ["409 이미 기록됨", fail(409, "MATCH_ALREADY_RECORDED"), false],
    ["409 주인 다름", fail(409, "MATCH_OWNER_MISMATCH"), false],
    ["409 규칙 버전 지남", fail(409, "RULES_OUTDATED"), false],
    ["422 리플레이 거부", fail(422, "REPLAY_REJECTED"), false],
    ["422 입력 오류", fail(422, "VALIDATION_ERROR"), false],
  ])("%s 실패 뒤: 404·409·422면 보관한 결과를 바로 지운다", async (_, error, kept) => {
    const { session } = setup({ submitMatchResult: () => Promise.reject(error) });
    await expect(session.saveResult(result("m1", "member"))).resolves.toMatchObject({ status: "failed", error });
    expect(pending()).toEqual(kept ? ["m1"] : []);
  });

  it("같은 경기를 동시에 두 번 보내지 않는다", async () => {
    const { session, calls } = setup();
    await Promise.all([session.saveResult(result("m1", "guest")), session.saveResult(result("m1", "guest"))]);
    expect(calls).toEqual(["submit:m1"]);
  });
});

describe("다시 보내기", () => {
  const SAVED = example("submitMatchResult", "200", "guest_completed");
  const guest = { getMe: () => Promise.reject(fail(401, "UNAUTHORIZED")) };
  const submits = (calls: string[]) => calls.filter((c) => c.startsWith("submit:")).length;

  beforeEach(() => {
    vi.useFakeTimers({ now: new Date("2026-12-24T00:00:00Z") });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("429면 Retry-After가 끝난 뒤에만 저절로 다시 보낸다", async () => {
    const submitMatchResult = vi.fn<ApiClient["submitMatchResult"]>().mockRejectedValueOnce(fail(429, "RATE_LIMITED", 20_000)).mockResolvedValue(SAVED);
    const { session, calls } = setup({ ...guest, submitMatchResult });
    await session.saveResult(result("g1", "guest"));
    session.retrySave("g1");
    await vi.advanceTimersByTimeAsync(19_000);
    expect(submits(calls)).toBe(1);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(submits(calls)).toBe(2);
    expect(session.saveState("g1")).toMatchObject({ status: "saved" });
    expect(pending()).toEqual([]);
  });

  it("새로 고친 뒤에도 Retry-After를 지키고, 끝나면 다시 보낸다", async () => {
    const before = setup({ ...guest, submitMatchResult: () => Promise.reject(fail(429, "RATE_LIMITED", 600_000)) });
    await before.session.saveResult(result("g1", "guest"));
    vi.clearAllTimers();
    await vi.advanceTimersByTimeAsync(60_000);

    const after = setup(guest);
    await after.session.check();
    expect(submits(after.calls)).toBe(0);
    await vi.advanceTimersByTimeAsync(540_000);
    expect(submits(after.calls)).toBe(1);
    expect(pending()).toEqual([]);
  });

  it("500이면 간격을 늘려 가며 다시 보내고, 새로 고치면 바로 보낸다", async () => {
    const before = setup({ ...guest, submitMatchResult: () => Promise.reject(fail(500, "INTERNAL_ERROR")) });
    await before.session.saveResult(result("g1", "guest"));
    await vi.advanceTimersByTimeAsync(30_000);
    expect(submits(before.calls)).toBe(2);
    await vi.advanceTimersByTimeAsync(59_000);
    expect(submits(before.calls)).toBe(2);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(submits(before.calls)).toBe(3);
    expect(pending()).toEqual(["g1"]);

    vi.clearAllTimers();
    const after = setup(guest);
    await after.session.check();
    await vi.advanceTimersByTimeAsync(0);
    expect(submits(after.calls)).toBe(1);
    expect(pending()).toEqual([]);
  });

  it("보관한 지 24시간이 지나면 보내지 않고 지운다", async () => {
    keep("old", "guest", "2026-12-23T00:00:00Z");
    keep("new", "guest", "2026-12-23T00:00:01Z");
    const { session, calls } = setup(guest);
    await session.check();
    await vi.advanceTimersByTimeAsync(0);
    expect(calls.filter((c) => c.startsWith("submit:"))).toEqual(["submit:new"]);
    expect(store.get(PENDING_RESULTS_KEY)).toBeNull();
  });

  it("401이면 지우지 않고 기다렸다가, 다시 로그인하면 보낸다", async () => {
    const submitMatchResult = vi.fn<ApiClient["submitMatchResult"]>().mockRejectedValueOnce(fail(401, "UNAUTHORIZED")).mockResolvedValue(SAVED);
    const { session, calls } = setup({ submitMatchResult });
    await session.saveResult(result("m1", "member"));
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    expect(submits(calls)).toBe(1);
    expect(pending()).toEqual(["m1"]);
    await session.login("synthetic");
    await vi.advanceTimersByTimeAsync(0);
    expect(submits(calls)).toBe(2);
    expect(pending()).toEqual([]);
  });

  it("다시 보낸 결과가 404·409면 지우고 다음 결과를 이어 보낸다", async () => {
    for (const id of ["g1", "g2", "g3"]) keep(id, "guest");
    const submitMatchResult = vi.fn<ApiClient["submitMatchResult"]>()
      .mockRejectedValueOnce(fail(404, "NOT_FOUND"))
      .mockRejectedValueOnce(fail(409, "MATCH_ALREADY_RECORDED"))
      .mockResolvedValue(SAVED);
    const { session, calls } = setup({ ...guest, submitMatchResult });
    await session.check();
    await vi.advanceTimersByTimeAsync(0);
    expect(submits(calls)).toBe(3);
    expect(pending()).toEqual([]);
  });

  it("하나가 429면 나머지를 이어 보내지 않고 함께 기다린다", async () => {
    keep("g1", "guest");
    keep("g2", "guest");
    const submitMatchResult = vi.fn<ApiClient["submitMatchResult"]>().mockRejectedValueOnce(fail(429, "RATE_LIMITED", 20_000)).mockResolvedValue(SAVED);
    const { session, calls } = setup({ ...guest, submitMatchResult });
    await session.check();
    await vi.advanceTimersByTimeAsync(0);
    expect(submits(calls)).toBe(1);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(submits(calls)).toBe(3);
    expect(pending()).toEqual([]);
  });
});

describe("보관 결과 저장소", () => {
  it("깨진 값은 없는 것으로 본다", () => {
    for (const broken of ["{", "null", '[1, {"match_id": 3}]']) {
      store.set(PENDING_RESULTS_KEY, broken);
      expect(pending()).toEqual([]);
    }
  });

  it("계정 정보와 토큰 없이 경기 ID와 주인 종류만 담는다", () => {
    keep("m1", "member");
    expect(Object.keys(JSON.parse(store.get(PENDING_RESULTS_KEY)!)[0]).sort()).toEqual(["body", "game_id", "match_id", "owner", "saved_at"]);
  });
});
