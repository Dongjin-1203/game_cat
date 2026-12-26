import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ApiClient } from "./api/client";
import { example } from "./api/mock-client";
import { DeletionUnconfirmedError, OtherOwnerError } from "./api/failure";
import { ApiError, type ApiErrorBody, NetworkError, UNEXPECTED_RESPONSE, type User } from "./api/types";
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
const A: User = example("getMe", "200", "with_nickname");
const B: User = { user_id: "8f1c2a7e-0000-4000-8000-00000000000b", nickname: "테스트냥02" };
const result = (match_id: string, owner: "member" | "guest", user = A) => ({
  match_id,
  owner,
  user_id: owner === "member" ? user.user_id : null,
  body: BODY,
});

function memoryStore(): KeyValueStore {
  const map = new Map<string, string>();
  return { get: (k) => map.get(k) ?? null, set: (k, v) => void map.set(k, v), remove: (k) => void map.delete(k) };
}

/** 부른 순서를 남기는 가짜 API. 필요한 응답만 바꾼다. setup을 두 번 부르면 저장소와 쿠키를 함께 쓰는 탭 두 개다. */
function setup(overrides: Partial<ApiClient> = {}) {
  const calls: string[] = [];
  const responses: Partial<ApiClient> = {
    getMe: async () => {
      if (!cookie) throw fail(401, "UNAUTHORIZED");
      return cookie;
    },
    // 합성 ID 토큰 "B"만 다른 계정이다.
    loginWithGoogle: async (token) => {
      cookie = token === "B" ? B : A;
      return { user: cookie, is_new_user: false };
    },
    claimGuestMatches: async () => example("claimGuestMatches", "200", "migrated"),
    logout: async () => {
      cookie = null;
    },
    submitMatchResult: async () => example("submitMatchResult", "200", "member_win"),
    deleteMyMatches: async () => {},
    deleteMe: async () => {
      cookie = null;
    },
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
/** 브라우저의 세션 쿠키가 가리키는 회원. 게스트면 null. */
let cookie: User | null;
const pending = () => new PendingResults(store).list().map((e) => e.match_id);
const keep = (id: string, owner: "member" | "guest", saved_at = new Date().toISOString()) =>
  new PendingResults(store).put({ ...result(id, owner), game_id: "volleyball", saved_at });

beforeEach(() => {
  cookie = A;
  store = memoryStore();
});

describe("앱을 열 때", () => {
  it("GET /me가 200이면 회원이고, 보관한 회원 결과를 다시 보낸다", async () => {
    keep("m1", "member");
    const { session, calls } = setup();
    await session.check();
    expect(session.getState()).toMatchObject({ status: "member", login: null });
    await vi.waitFor(() => expect(pending()).toEqual([]));
    expect(calls).toEqual(["getMe", "getMe", "submit:m1"]);
  });

  it("401이면 만료 안내 없이 게스트이고, 회원 결과는 보내지 않고 둔다", async () => {
    keep("m1", "member");
    keep("g1", "guest");
    cookie = null;
    const { session, calls } = setup();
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
    await expect(session.ownerForNewMatch()).resolves.toEqual({ owner: "member", user_id: A.user_id });
  });
});

describe("로그인", () => {
  it("보관한 게스트 결과 → 로그인 → 기록 이전 → 회원 결과 순서로 보낸다", async () => {
    keep("m1", "member");
    keep("g1", "guest");
    cookie = null;
    const { session, calls } = setup();
    const before = session.getState().client;
    await expect(session.login("synthetic")).resolves.toEqual({ migrationExpired: false, lostGuestResults: 0 });
    await vi.waitFor(() => expect(pending()).toEqual([]));
    expect(calls.filter((c) => c !== "getMe")).toEqual(["submit:g1", "loginWithGoogle", "claimGuestMatches", "submit:m1"]);
    expect(session.getState()).toMatchObject({ status: "member", login: null });
    expect(session.getState().client).not.toBe(before);
  });

  it("다른 계정에 이미 옮긴 게스트면 이전이 끝난 것으로 보고 알리지 않는다", async () => {
    const { session } = setup({ claimGuestMatches: () => Promise.reject(fail(409, "GUEST_ALREADY_LINKED")) });
    await expect(session.login("synthetic")).resolves.toEqual({ migrationExpired: false, lostGuestResults: 0 });
    expect(session.getState()).toMatchObject({ status: "member", login: null });
  });

  it("이전 시간이 지났으면 로그인은 유지하고 알린다", async () => {
    const { session } = setup({ claimGuestMatches: () => Promise.reject(fail(409, "GUEST_MIGRATION_EXPIRED")) });
    await expect(session.login("synthetic")).resolves.toEqual({ migrationExpired: true, lostGuestResults: 0 });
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
    cookie = null;
    expect(session.handleAuthError(fail(401, "UNAUTHORIZED"))).toBe(true);
    expect(session.getState().login).toEqual({ expired: true });
    session.closeLogin();
    expect(session.getState()).toMatchObject({ status: "guest", login: null });
    await vi.waitFor(() => expect(calls).toContain("logout"));
    expect(session.getState()).toMatchObject({ status: "guest", user: null, login: null });
  });

  it("안내를 연 사이 다른 창에서 다시 로그인했으면, 닫아도 로그아웃하지 않고 그 회원으로 맞춘다(S115-01)", async () => {
    const tab1 = setup();
    const tab2 = setup();
    await tab1.session.check();
    cookie = null;
    expect(tab1.session.handleAuthError(fail(401, "UNAUTHORIZED"))).toBe(true);
    // 알림을 받지 못한 채(다른 브라우저 창 등) 다른 창이 B로 로그인했다.
    await tab2.session.login("B");
    tab1.session.closeLogin();
    // 닫는 즉시 이전 회원 화면은 지운다.
    expect(tab1.session.getState()).toMatchObject({ status: "guest", user: null, login: null });
    await vi.waitFor(() => expect(tab1.session.getState()).toMatchObject({ status: "member", user: B, login: null }));
    expect(tab1.calls).not.toContain("logout");
    expect(cookie).toEqual(B);
  });

  it("안내를 닫고 확인하는 동안 로그인해도, 그 뒤 나간 로그아웃의 늦은 응답이 새 쿠키를 지우지 않는다(S115-01, #129)", async () => {
    let expire: () => void = () => undefined;
    const getMe = vi
      .fn<ApiClient["getMe"]>()
      .mockResolvedValueOnce(A)
      .mockImplementationOnce(() => new Promise<User>((_, reject) => (expire = () => reject(fail(401, "UNAUTHORIZED")))))
      .mockImplementation(async () => {
        if (!cookie) throw fail(401, "UNAUTHORIZED");
        return cookie;
      });
    // 응답이 도착한 순간 브라우저가 쿠키를 바꾼다. 한 번만 답한다.
    let answerLogin: (() => void) | null = null;
    let answerLogout: (() => void) | null = null;
    const { session, calls } = setup({
      getMe,
      loginWithGoogle: () =>
        new Promise((resolve) => {
          answerLogin = () => {
            answerLogin = null;
            cookie = B;
            resolve({ user: B, is_new_user: false });
          };
        }),
      logout: () =>
        new Promise<void>((resolve) => {
          answerLogout = () => {
            answerLogout = null;
            cookie = null;
            resolve();
          };
        }),
    });
    const tick = () => new Promise((resolve) => setTimeout(resolve, 0));
    await session.check();
    cookie = null;
    session.handleAuthError(fail(401, "UNAUTHORIZED"));
    session.closeLogin();
    const loggingIn = session.login("B");
    await tick();
    // 확인 결과(401)로 만료 쿠키를 지우는 로그아웃이 나간다.
    expire();
    await tick();
    // 가장 나쁜 순서: 로그인 응답이 먼저, 로그아웃 응답이 나중에 온다.
    (answerLogin as (() => void) | null)?.();
    await tick();
    (answerLogout as (() => void) | null)?.();
    await vi.waitFor(() => expect(calls).toContain("loginWithGoogle"));
    (answerLogin as (() => void) | null)?.();
    await loggingIn;
    expect(cookie).toEqual(B);
    expect(calls.indexOf("logout")).toBeLessThan(calls.indexOf("loginWithGoogle"));
    expect(session.getState()).toMatchObject({ status: "member", user: B });
  });

  describe("안내를 닫고 확인하는 사이 이 탭의 계정이 바뀌면 늦게 온 확인 결과를 쓰지 않는다(S133-02)", () => {
    /** 안내를 닫을 때의 GET /me만 늦게 답한다. 그다음 확인은 다른 창이 로그인한 B를 돌려준다. */
    async function closeWhileOtherWindowLogsIn() {
      let late: { resolve: (user: User) => void; reject: (error: unknown) => void } = { resolve: () => {}, reject: () => {} };
      const getMe = vi
        .fn<ApiClient["getMe"]>()
        .mockResolvedValueOnce(A)
        .mockImplementationOnce(() => new Promise<User>((resolve, reject) => (late = { resolve, reject })))
        .mockResolvedValue(B);
      const tab = setup({ getMe });
      await tab.session.check();
      tab.session.handleAuthError(fail(401, "UNAUTHORIZED"));
      tab.session.closeLogin();
      // 확인이 끝나기 전에 탭이 다시 보여 B로 맞췄다.
      tab.session.refresh();
      await vi.waitFor(() => expect(tab.session.getState()).toMatchObject({ status: "member", user: B }));
      return { tab, late };
    }

    it("늦게 온 앞 계정 응답으로 되돌리지 않는다", async () => {
      const { tab, late } = await closeWhileOtherWindowLogsIn();
      const client = tab.session.getState().client;
      late.resolve(A);
      await new Promise((resolve) => setTimeout(resolve, 0));
      expect(tab.session.getState()).toMatchObject({ status: "member", user: B });
      expect(tab.session.getState().client).toBe(client);
    });

    it("늦게 온 401로 B의 새 세션을 로그아웃하지 않는다", async () => {
      const { tab, late } = await closeWhileOtherWindowLogsIn();
      late.reject(fail(401, "UNAUTHORIZED"));
      await new Promise((resolve) => setTimeout(resolve, 0));
      expect(tab.calls).not.toContain("logout");
      expect(tab.session.getState()).toMatchObject({ status: "member", user: B });
    });
  });

  it("만료 안내가 열린 창의 알림 확인 중 이 탭에서 계정이 바뀌면, 늦게 온 응답으로 안내를 닫지 않는다(S133-02)", async () => {
    let late: (user: User) => void = () => undefined;
    const getMe = vi
      .fn<ApiClient["getMe"]>()
      .mockResolvedValueOnce(A)
      .mockImplementationOnce(() => new Promise<User>((resolve) => (late = resolve)));
    const { session } = setup({ getMe });
    await session.check();
    session.handleAuthError(fail(401, "UNAUTHORIZED"));
    session.accountChanged();
    expect(getMe).toHaveBeenCalledTimes(2);
    // 확인하는 사이 이 탭에서 로그아웃했고, 그 뒤 요청이 다시 만료 안내를 열었다.
    session.logout();
    session.handleAuthError(fail(401, "UNAUTHORIZED"));
    late(B);
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(session.getState()).toMatchObject({ status: "guest", user: null, login: { expired: true } });
  });

  it("안내를 닫고 확인하는 동안 시작한 게스트 경기는 남은 만료 쿠키를 지운 뒤에 연다(S115-01)", async () => {
    let expire: () => void = () => undefined;
    const getMe = vi
      .fn<ApiClient["getMe"]>()
      .mockResolvedValueOnce(A)
      .mockImplementationOnce(() => new Promise<User>((_, reject) => (expire = () => reject(fail(401, "UNAUTHORIZED")))))
      .mockRejectedValue(fail(401, "UNAUTHORIZED"));
    const { session, calls } = setup({ getMe });
    await session.check();
    session.handleAuthError(fail(401, "UNAUTHORIZED"));
    session.closeLogin();
    let started = false;
    const owner = session.ownerForNewMatch().then((ref) => {
      started = true;
      return ref;
    });
    // 확인이 끝나기 전에는 경기를 열지 않는다.
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(started).toBe(false);
    expire();
    await expect(owner).resolves.toEqual({ owner: "guest", user_id: null });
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

  // #105: 로그아웃이 서버에 닿기 전에 다시 로그인하면, 회원 쿠키가 남은 채 멈춘 게스트 결과를 보낸다.
  // 서버는 게스트 경기의 주인을 게스트 쿠키로만 가린다(apps/api routers/matches.py `_owner_check`). 회원 쿠키가 남아 있어도 거절하지 않는다.
  it("로그아웃 요청이 끝나기 전에 다시 로그인해도 멈춘 게스트 결과를 잃지 않는다", async () => {
    const guestCookie = true;
    let release = () => {};
    const memberCookieAtSubmit: (User | null)[] = [];
    keep("g1", "guest");
    const { session, calls } = setup({
      logout: () =>
        new Promise<void>((resolve) => {
          release = () => {
            cookie = null;
            resolve();
          };
        }),
      submitMatchResult: async () => {
        memberCookieAtSubmit.push(cookie);
        if (!guestCookie) throw fail(409, "MATCH_OWNER_MISMATCH");
        return example("submitMatchResult", "200", "guest_completed");
      },
    });
    await session.check();
    await vi.waitFor(() => expect(session.saveState("g1")).toMatchObject({ status: "failed", failure: "held" }));

    session.logout();
    const loggingIn = session.login("synthetic");
    // 로그아웃이 아직 닿지 않아 회원 쿠키가 남은 채로 보냈다.
    await vi.waitFor(() => expect(session.saveState("g1")).toMatchObject({ status: "saved" }));
    expect(memberCookieAtSubmit).toEqual([A]);
    release();
    await expect(loggingIn).resolves.toEqual({ migrationExpired: false, lostGuestResults: 0 });
    expect(calls.indexOf("submit:g1")).toBeLessThan(calls.indexOf("loginWithGoogle"));
    expect(pending()).toEqual([]);
  });

  // #129: 로그아웃 204의 Set-Cookie는 값과 상관없이 세션 쿠키를 지운다. 새 로그인보다 늦게 오면 새 쿠키가 지워진다.
  it("로그아웃 응답이 오기 전에는 로그인 요청을 보내지 않아 새 세션 쿠키가 남는다", async () => {
    let release = () => {};
    const { session, calls } = setup({
      logout: () =>
        new Promise<void>((resolve) => {
          release = () => {
            cookie = null; // 응답이 도착한 순간 브라우저가 그때의 세션 쿠키를 지운다.
            resolve();
          };
        }),
    });
    await session.check();

    session.logout();
    const loggingIn = session.login("B");
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(calls).not.toContain("loginWithGoogle");

    release();
    await loggingIn;
    expect(calls.indexOf("logout")).toBeLessThan(calls.indexOf("loginWithGoogle"));
    expect(cookie).toEqual(B);
    expect(session.getState()).toMatchObject({ status: "member", user: B });
  });

  it("보낸 로그아웃이 실패해도 로그인은 이어 간다", async () => {
    let reject: (reason: unknown) => void = () => {};
    const { session } = setup({ logout: () => new Promise<void>((_, no) => (reject = no)) });
    await session.check();

    session.logout();
    const loggingIn = session.login("B");
    reject(new NetworkError());
    await expect(loggingIn).resolves.toEqual({ migrationExpired: false, lostGuestResults: 0 });
    expect(cookie).toEqual(B);
  });

  it("로그아웃을 끝내지 못했으면 경기를 시작하지 않는다", async () => {
    store.set(LOGGED_OUT_KEY, "1");
    const { session } = setup({ logout: () => Promise.reject(new NetworkError()) });
    await session.check();
    await expect(session.ownerForNewMatch()).rejects.toBeInstanceOf(NetworkError);
  });
});

describe("기록·계정 삭제", () => {
  /** 이 회원의 결과 둘(다른 게임 것 포함), 다른 회원과 게스트의 결과 하나씩. 429로 미뤄 두어 저절로 보내지 않는다. */
  function keepAll() {
    const saved_at = new Date().toISOString();
    const later = { saved_at, retry_at: new Date(Date.now() + 60_000).toISOString() };
    const results = new PendingResults(store);
    results.put({ ...result("mine", "member"), game_id: "volleyball", ...later });
    results.put({ ...result("mine-elsewhere", "member"), game_id: "other-game", ...later });
    results.put({ ...result("other", "member", B), game_id: "volleyball", ...later });
    results.put({ ...result("guest", "guest"), game_id: "volleyball", ...later });
  }
  const KINDS = ["deleteRecords", "deleteAccount"] as const;
  const request = { deleteRecords: "deleteMyMatches", deleteAccount: "deleteMe" } as const;

  it.each(KINDS)("%s: 확인 창에 보인 계정의 ID를 함께 보낸다", async (kind) => {
    const send = vi.fn(async () => {});
    const { session } = setup({ [request[kind]]: send });
    await session.check();
    await session[kind](A.user_id);
    expect(send).toHaveBeenCalledExactlyOnceWith({ confirm: true, user_id: A.user_id });
  });

  it("기록을 지우면 이 게임에서 그 회원이 보관한 결과만 지우고 로그인은 유지한다", async () => {
    const { session, calls } = setup();
    await session.check();
    keepAll();
    await session.deleteRecords(A.user_id);
    expect(calls).toEqual(["getMe", "getMe", "deleteMyMatches"]);
    expect(pending()).toEqual(["mine-elsewhere", "other", "guest"]);
    expect(session.getState()).toMatchObject({ status: "member", user: A, login: null });
  });

  it("계정을 지우면 그 회원이 보관한 결과를 모두 지우고 게스트가 된다", async () => {
    const { session, calls } = setup();
    await session.check();
    keepAll();
    await session.deleteAccount(A.user_id);
    expect(pending()).toEqual(["other", "guest"]);
    expect(session.getState()).toMatchObject({ status: "guest", user: null, login: null });
    expect(calls).toEqual(["getMe", "getMe", "deleteMe", "logout"]);
    await vi.waitFor(() => expect(store.get(LOGGED_OUT_KEY)).toBeNull());
  });

  it.each(KINDS)("%s: 실패하면 보관한 결과와 로그인 상태를 그대로 둔다", async (kind) => {
    const error = fail(500, "INTERNAL_ERROR");
    const { session } = setup({ [request[kind]]: () => Promise.reject(error) });
    await session.check();
    keepAll();
    await expect(session[kind](A.user_id)).rejects.toBe(error);
    expect(pending()).toHaveLength(4);
    expect(session.getState()).toMatchObject({ status: "member", user: A });
  });

  it.each(KINDS)("%s: 다른 탭에서 계정이 바뀌었으면 그 계정을 지우지 않는다", async (kind) => {
    const { session, calls } = setup();
    await session.check();
    cookie = B;
    await expect(session[kind](A.user_id)).rejects.toBeInstanceOf(OtherOwnerError);
    expect(session.getState().user).toEqual(B);
    cookie = null;
    await expect(session[kind](B.user_id)).rejects.toMatchObject({ status: 401 });
    expect(calls).not.toContain(request[kind]);
  });

  describe("확인한 뒤에 계정이 바뀌어 서버가 409 ACCOUNT_MISMATCH를 줄 때", () => {
    const switched = (kind: (typeof KINDS)[number], next: User | null, overrides: Partial<ApiClient> = {}) =>
      setup({
        [request[kind]]: async () => {
          cookie = next;
          throw new ApiError(409, example(request[kind], "409", "account_mismatch"));
        },
        ...overrides,
      });

    it.each(KINDS)("%s: 계정을 다시 확인하고 보관한 결과는 지우지 않는다", async (kind) => {
      const { session, calls } = switched(kind, B);
      await session.check();
      keepAll();
      await expect(session[kind](A.user_id)).rejects.toBeInstanceOf(OtherOwnerError);
      expect(calls).toEqual(["getMe", "getMe", request[kind], "getMe"]);
      expect(session.getState()).toMatchObject({ status: "member", user: B });
      expect(pending()).toHaveLength(4);
    });

    it.each(KINDS)("%s: 그 사이 로그아웃했으면 로그인 만료로 본다", async (kind) => {
      const { session } = switched(kind, null);
      await session.check();
      keepAll();
      await expect(session[kind](A.user_id)).rejects.toMatchObject({ status: 401 });
      expect(pending()).toHaveLength(4);
    });

    it.each(KINDS)("%s: 계정을 다시 확인하지 못해도 다른 계정이라고 알린다", async (kind) => {
      let checks = 0;
      const getMe = async () => {
        if (++checks > 2) throw new NetworkError();
        return A;
      };
      const { session } = switched(kind, B, { getMe });
      await session.check();
      keepAll();
      await expect(session[kind](A.user_id)).rejects.toBeInstanceOf(OtherOwnerError);
      expect(pending()).toHaveLength(4);
    });
  });

  it.each(KINDS)("%s: 422면 보관한 결과를 지우지 않고 계정도 다시 묻지 않는다", async (kind) => {
    const error = new ApiError(422, example(request[kind], "422", "user_id_required"));
    const { session, calls } = setup({ [request[kind]]: () => Promise.reject(error) });
    await session.check();
    keepAll();
    await expect(session[kind](A.user_id)).rejects.toBe(error);
    expect(calls).toEqual(["getMe", "getMe", request[kind]]);
    expect(pending()).toHaveLength(4);
  });

  describe("응답을 받지 못했을 때", () => {
    const lost: [string, Error][] = [
      ["연결 끊김·시간 초과", new NetworkError()],
      ["웹 서버가 준 500", new ApiError(500, { code: "INTERNAL_ERROR", message: UNEXPECTED_RESPONSE })],
    ];
    const matches = (name: "page" | "empty") => async () => example("listMyMatches", "200", name);

    it.each(lost)("%s: 계정이 지워졌으면 완료로 본다", async (_, error) => {
      const { session, calls } = setup({
        deleteMe: async () => {
          cookie = null;
          throw error;
        },
      });
      await session.check();
      keepAll();
      await session.deleteAccount(A.user_id);
      expect(calls.slice(0, 4)).toEqual(["getMe", "getMe", "deleteMe", "getMe"]);
      expect(pending()).toEqual(["other", "guest"]);
      expect(session.getState()).toMatchObject({ status: "guest", user: null });
    });

    it.each(lost)("%s: 기록이 비었으면 완료로 본다", async (_, error) => {
      const { session } = setup({ deleteMyMatches: () => Promise.reject(error), listMyMatches: matches("empty") });
      await session.check();
      keepAll();
      await session.deleteRecords(A.user_id);
      expect(pending()).toEqual(["mine-elsewhere", "other", "guest"]);
    });

    const reject = () => Promise.reject(new NetworkError());
    it.each<[string, (typeof KINDS)[number], () => void, Partial<ApiClient>]>([
      ["계정이 남아 있다", "deleteAccount", () => {}, {}],
      ["기록이 남아 있다", "deleteRecords", () => {}, { listMyMatches: matches("page") }],
      ["기록을 다시 볼 수 없다", "deleteRecords", () => {}, { listMyMatches: reject }],
      ["다른 탭에서 로그아웃하는 중이다", "deleteAccount", () => store.set(LOGGED_OUT_KEY, "1"), {}],
      ["다른 계정으로 바뀌었다", "deleteAccount", () => (cookie = B), {}],
      ["다른 계정의 빈 기록이다", "deleteRecords", () => (cookie = B), { listMyMatches: matches("empty") }],
    ])("%s: 지워졌다고도 못 지웠다고도 하지 않는다", async (_, kind, meanwhile, overrides) => {
      const { session, calls } = setup({
        [request[kind]]: () => {
          meanwhile();
          return reject();
        },
        ...overrides,
      });
      await session.check();
      keepAll();
      await expect(session[kind](A.user_id)).rejects.toBeInstanceOf(DeletionUnconfirmedError);
      expect(pending()).toHaveLength(4);
      expect(calls.filter((name) => name === request[kind])).toHaveLength(1);
    });

    it("보내기 전 확인에서 끊겼으면 보내지 않은 실패다", async () => {
      let offline = false;
      const { session, calls } = setup({ getMe: async () => (offline ? reject() : A) });
      await session.check();
      offline = true;
      await expect(session.deleteAccount(A.user_id)).rejects.toBeInstanceOf(NetworkError);
      expect(calls).not.toContain("deleteMe");
    });
  });

  it("보내던 결과가 삭제 뒤에 429를 받아도 다시 보관하지 않는다", async () => {
    let reject: (error: unknown) => void = () => {};
    const { session, calls } = setup({ submitMatchResult: () => new Promise((_, no) => (reject = no)) });
    await session.check();
    const saving = session.saveResult(result("m1", "member"));
    await vi.waitFor(() => expect(calls).toContain("submit:m1"));
    await session.deleteRecords(A.user_id);
    reject(fail(429, "RATE_LIMITED", 20_000));
    await saving;
    expect(pending()).toEqual([]);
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
    cookie = null;
    const { session, calls } = setup();
    await Promise.all([session.saveResult(result("m1", "guest")), session.saveResult(result("m1", "guest"))]);
    expect(calls).toEqual(["getMe", "submit:m1"]);
  });
});

describe("다시 보내기", () => {
  const SAVED = example("submitMatchResult", "200", "guest_completed");
  const submits = (calls: string[]) => calls.filter((c) => c.startsWith("submit:")).length;

  beforeEach(() => {
    cookie = null;
    vi.useFakeTimers({ now: new Date("2026-12-24T00:00:00Z") });
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("429면 Retry-After가 끝난 뒤에만 저절로 다시 보낸다", async () => {
    const submitMatchResult = vi.fn<ApiClient["submitMatchResult"]>().mockRejectedValueOnce(fail(429, "RATE_LIMITED", 20_000)).mockResolvedValue(SAVED);
    const { session, calls } = setup({ submitMatchResult });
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
    const before = setup({ submitMatchResult: () => Promise.reject(fail(429, "RATE_LIMITED", 600_000)) });
    await before.session.saveResult(result("g1", "guest"));
    vi.clearAllTimers();
    await vi.advanceTimersByTimeAsync(60_000);

    const after = setup();
    await after.session.check();
    expect(submits(after.calls)).toBe(0);
    await vi.advanceTimersByTimeAsync(540_000);
    expect(submits(after.calls)).toBe(1);
    expect(pending()).toEqual([]);
  });

  it("500이면 간격을 늘려 가며 다시 보내고, 새로 고치면 바로 보낸다", async () => {
    const before = setup({ submitMatchResult: () => Promise.reject(fail(500, "INTERNAL_ERROR")) });
    await before.session.saveResult(result("g1", "guest"));
    await vi.advanceTimersByTimeAsync(30_000);
    expect(submits(before.calls)).toBe(2);
    await vi.advanceTimersByTimeAsync(59_000);
    expect(submits(before.calls)).toBe(2);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(submits(before.calls)).toBe(3);
    expect(pending()).toEqual(["g1"]);

    vi.clearAllTimers();
    const after = setup();
    await after.session.check();
    await vi.advanceTimersByTimeAsync(0);
    expect(submits(after.calls)).toBe(1);
    expect(pending()).toEqual([]);
  });

  it("보관한 지 24시간이 지나면 보내지 않고 지운다", async () => {
    keep("old", "guest", "2026-12-23T00:00:00Z");
    keep("new", "guest", "2026-12-23T00:00:01Z");
    const { session, calls } = setup();
    await session.check();
    await vi.advanceTimersByTimeAsync(0);
    expect(calls.filter((c) => c.startsWith("submit:"))).toEqual(["submit:new"]);
    expect(store.get(PENDING_RESULTS_KEY)).toBeNull();
  });

  it("401이면 지우지 않고 기다렸다가, 다시 로그인하면 보낸다", async () => {
    cookie = A;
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
    const { session, calls } = setup({ submitMatchResult });
    await session.check();
    await vi.advanceTimersByTimeAsync(0);
    expect(submits(calls)).toBe(3);
    expect(pending()).toEqual([]);
  });

  it.each([0, 1_000])("Retry-After가 %ims여도 5초는 쉬고 다시 보낸다", async (retryAfterMs) => {
    const { session, calls } = setup({ submitMatchResult: () => Promise.reject(fail(429, "RATE_LIMITED", retryAfterMs)) });
    await session.saveResult(result("g1", "guest"));
    await vi.advanceTimersByTimeAsync(4_999);
    expect(submits(calls)).toBe(1);
    await vi.advanceTimersByTimeAsync(20_001);
    expect(submits(calls)).toBe(6);
  });

  it("보관한 retry_at이 아주 먼 미래여도 타이머가 쉬지 않고 돌지 않는다", async () => {
    new PendingResults(store).put({
      ...result("g1", "guest"),
      game_id: "volleyball",
      saved_at: new Date().toISOString(),
      retry_at: "2030-01-01T00:00:00Z",
    });
    const { session, calls } = setup();
    await session.check();
    const timers = vi.spyOn(globalThis, "setTimeout");
    await vi.advanceTimersByTimeAsync(60_000);
    expect(timers).not.toHaveBeenCalled();
    expect(submits(calls)).toBe(0);
  });

  it("앱을 열어 둔 채 24시간이 지나도 다음에 확인할 때 보내지 않고 지운다", async () => {
    const { session, calls } = setup({ submitMatchResult: () => Promise.reject(fail(500, "INTERNAL_ERROR")) });
    await session.saveResult(result("g1", "guest"));
    await vi.advanceTimersByTimeAsync(24 * 60 * 60_000 - 1);
    expect(store.get(PENDING_RESULTS_KEY)).not.toBeNull();
    // 다시 보내는 간격은 길어도 5분이다.
    await vi.advanceTimersByTimeAsync(5 * 60_000);
    expect(store.get(PENDING_RESULTS_KEY)).toBeNull();
    const sent = submits(calls);
    await vi.advanceTimersByTimeAsync(60 * 60_000);
    expect(submits(calls)).toBe(sent);
  });

  it("429로 기다리던 게스트 결과가 있는 채 로그인하면 지우고 건수를 한 번만 알린다", async () => {
    const { session, calls } = setup({ submitMatchResult: () => Promise.reject(fail(429, "RATE_LIMITED", 600_000)) });
    await session.saveResult(result("g1", "guest"));
    await session.saveResult(result("g2", "guest"));
    keep("b1", "member");
    session.openLogin();
    await expect(session.login("synthetic")).resolves.toEqual({ migrationExpired: false, lostGuestResults: 2 });
    // 알림을 보이려고 창을 열어 둔다. 결과 카드에는 다시 시도 단추가 없다.
    expect(session.getState()).toMatchObject({ status: "member", login: { expired: false } });
    expect(session.saveState("g1")).toMatchObject({ status: "failed", failure: "rejected" });
    expect(pending()).toEqual(["b1"]);
    expect(calls.filter((c) => c.startsWith("submit:g"))).toEqual(["submit:g1", "submit:g2"]);

    session.closeLogin();
    await expect(session.login("synthetic")).resolves.toEqual({ migrationExpired: false, lostGuestResults: 0 });
    expect(session.getState().login).toBeNull();
  });

  it.each([
    ["이전 시간이 지남", fail(409, "GUEST_MIGRATION_EXPIRED")],
    ["서버 오류", fail(500, "INTERNAL_ERROR")],
  ])("기록 이전이 끝나지 않았으면(%s) 기다리던 게스트 결과를 지우지 않는다", async (_, error) => {
    const { session } = setup({
      submitMatchResult: () => Promise.reject(fail(429, "RATE_LIMITED", 600_000)),
      claimGuestMatches: () => Promise.reject(error),
    });
    await session.saveResult(result("g1", "guest"));
    await expect(session.login("synthetic")).resolves.toMatchObject({ lostGuestResults: 0 });
    expect(pending()).toEqual(["g1"]);
  });

  it("다른 계정에 이미 옮긴 게스트(GUEST_ALREADY_LINKED)면 이전이 끝난 것으로 보고 기다리던 게스트 결과를 지운다", async () => {
    const { session } = setup({
      submitMatchResult: () => Promise.reject(fail(429, "RATE_LIMITED", 600_000)),
      claimGuestMatches: () => Promise.reject(fail(409, "GUEST_ALREADY_LINKED")),
    });
    await session.saveResult(result("g1", "guest"));
    keep("b1", "member");
    await expect(session.login("synthetic")).resolves.toEqual({ migrationExpired: false, lostGuestResults: 1 });
    expect(session.saveState("g1")).toMatchObject({ status: "failed", failure: "rejected" });
    expect(pending()).toEqual(["b1"]);
  });

  it("기록 이전이 실패해 남은 게스트 결과는, 같은 탭에서 로그아웃하고 다시 로그인하면 이전 전에 보낸다", async () => {
    const submitMatchResult = vi.fn<ApiClient["submitMatchResult"]>().mockRejectedValueOnce(fail(429, "RATE_LIMITED", 60_000)).mockResolvedValue(SAVED);
    const claimGuestMatches = vi
      .fn<ApiClient["claimGuestMatches"]>()
      .mockRejectedValueOnce(fail(500, "INTERNAL_ERROR"))
      .mockResolvedValue(example("claimGuestMatches", "200", "migrated"));
    cookie = null;
    const { session, calls } = setup({ submitMatchResult, claimGuestMatches });
    await session.check();
    await session.saveResult(result("g1", "guest"));
    await expect(session.login("synthetic")).resolves.toMatchObject({ lostGuestResults: 0 });
    // 기다린 뒤에는 회원 화면이라 게스트 결과를 보내지 않고 둔다.
    await vi.advanceTimersByTimeAsync(60_000);
    await vi.waitFor(() => expect(session.saveState("g1")).toMatchObject({ status: "failed", failure: "held" }));
    expect(pending()).toEqual(["g1"]);

    session.logout();
    await vi.advanceTimersByTimeAsync(0);
    await expect(session.login("synthetic")).resolves.toEqual({ migrationExpired: false, lostGuestResults: 0 });
    expect(session.saveState("g1")).toMatchObject({ status: "saved" });
    expect(pending()).toEqual([]);
    const second = calls.lastIndexOf("loginWithGoogle");
    expect(calls.lastIndexOf("submit:g1")).toBeLessThan(second);
  });

  it("계정 확인(GET /me)의 404로는 보관한 결과를 지우지 않는다", async () => {
    const { session, calls } = setup({ getMe: () => Promise.reject(fail(404, "INTERNAL_ERROR")) });
    await expect(session.saveResult(result("g1", "guest"))).resolves.toMatchObject({ failure: "retry" });
    expect(submits(calls)).toBe(0);
    expect(pending()).toEqual(["g1"]);
  });

  it("하나가 429면 나머지를 이어 보내지 않고 함께 기다린다", async () => {
    keep("g1", "guest");
    keep("g2", "guest");
    const submitMatchResult = vi.fn<ApiClient["submitMatchResult"]>().mockRejectedValueOnce(fail(429, "RATE_LIMITED", 20_000)).mockResolvedValue(SAVED);
    const { session, calls } = setup({ submitMatchResult });
    await session.check();
    await vi.advanceTimersByTimeAsync(0);
    expect(submits(calls)).toBe(1);
    await vi.advanceTimersByTimeAsync(20_000);
    expect(submits(calls)).toBe(3);
    expect(pending()).toEqual([]);
  });
});

describe("탭 두 개", () => {
  const submitted = (calls: string[]) => calls.filter((c) => c.startsWith("submit:"));

  it("다른 탭에서 계정을 바꾸면 앞 계정의 결과를 보내지 않고 두었다가, 그 계정으로 돌아오면 보낸다", async () => {
    const tab1 = setup();
    const tab2 = setup();
    await tab1.session.check();
    await tab2.session.check();
    const started = await tab2.session.ownerForNewMatch();
    expect(started).toEqual({ owner: "member", user_id: A.user_id });

    tab1.session.logout();
    await tab1.session.login("B");
    await expect(tab2.session.saveResult({ match_id: "a1", ...started, body: BODY })).resolves.toMatchObject({
      status: "failed",
      failure: "held",
    });
    expect(submitted([...tab1.calls, ...tab2.calls])).toEqual([]);
    expect(pending()).toEqual(["a1"]);
    // 결과를 보내려던 탭도 바뀐 계정을 알게 된다.
    expect(tab2.session.getState().user).toEqual(B);

    await tab1.session.login("A");
    await vi.waitFor(() => expect(pending()).toEqual([]));
    expect(submitted(tab1.calls)).toEqual(["submit:a1"]);
  });

  it("다른 탭에서 계정이 바뀐 뒤 시작한 경기는 바뀐 계정의 것으로 적는다", async () => {
    const tab1 = setup();
    const tab2 = setup();
    await tab2.session.check();
    await tab1.session.login("B");
    await expect(tab2.session.ownerForNewMatch()).resolves.toEqual({ owner: "member", user_id: B.user_id });
    expect(tab2.session.getState().user).toEqual(B);
  });

  it("게스트 화면인 탭도 다른 탭에서 로그인했으면 회원 경기로 시작한다", async () => {
    cookie = null;
    const tab1 = setup();
    const tab2 = setup();
    await tab2.session.check();
    await tab1.session.login("B");
    await expect(tab2.session.ownerForNewMatch()).resolves.toEqual({ owner: "member", user_id: B.user_id });
    expect(tab2.session.getState()).toMatchObject({ status: "member", user: B });
  });

  it("다른 탭에서 로그아웃했으면 회원 화면인 탭에서 게스트 경기를 시작하지 않고 로그인 만료로 알린다", async () => {
    const tab1 = setup();
    const tab2 = setup();
    await tab2.session.check();
    tab1.session.logout();
    const error: unknown = await tab2.session.ownerForNewMatch().catch((e: unknown) => e);
    expect(tab2.session.handleAuthError(error)).toBe(true);
    expect(tab2.session.getState().login).toEqual({ expired: true });
  });

  it("탭이 다시 보이면 다른 탭에서 바꾼 계정으로 닉네임과 화면을 맞춘다", async () => {
    const tab1 = setup();
    const tab2 = setup();
    await tab2.session.check();
    const before = tab2.session.getState().client;
    await tab1.session.login("B");
    tab2.session.refresh();
    await vi.waitFor(() => expect(tab2.session.getState()).toMatchObject({ status: "member", user: B }));
    expect(tab2.session.getState().client).not.toBe(before);
  });

  it("탭이 다시 보이면 다른 탭의 로그아웃을 만료 안내 없이 게스트로 맞춘다", async () => {
    const tab1 = setup();
    const tab2 = setup();
    await tab2.session.check();
    tab1.session.logout();
    // 로그아웃이 서버에 닿기 전(표시가 남은 동안)에도, 닿은 뒤에도 같다.
    tab2.session.refresh();
    await vi.waitFor(() => expect(tab2.session.getState()).toMatchObject({ status: "guest", user: null, login: null }));

    await vi.waitFor(() => expect(store.get(LOGGED_OUT_KEY)).toBeNull());
    cookie = A;
    const tab3 = setup();
    await tab3.session.check();
    expect(tab3.session.getState().status).toBe("member");
    cookie = null;
    tab3.session.refresh();
    await vi.waitFor(() => expect(tab3.session.getState()).toMatchObject({ status: "guest", user: null, login: null }));
  });

  it("숨긴 동안 만료됐고 이 회원의 결과가 보관돼 있으면, 다시 보일 때 만료 안내를 연다(#104)", async () => {
    const submitMatchResult = vi.fn<ApiClient["submitMatchResult"]>().mockRejectedValue(new NetworkError());
    const tab = setup({ submitMatchResult });
    await tab.session.check();
    await tab.session.saveResult(result("m1", "member"));
    expect(pending()).toEqual(["m1"]);

    cookie = null;
    tab.session.refresh();
    await vi.waitFor(() => expect(tab.session.getState().login).toEqual({ expired: true }));
    expect(tab.session.getState()).toMatchObject({ status: "member", user: A });
    expect(pending()).toEqual(["m1"]);

    // 안내를 닫으면 게스트가 되고, 결과는 다음 로그인 때까지 둔다.
    tab.session.closeLogin();
    expect(tab.session.getState()).toMatchObject({ status: "guest", user: null, login: null });
    expect(pending()).toEqual(["m1"]);
  });

  it("보관한 결과가 다른 회원 것이거나 다른 탭에서 로그아웃하는 중이면 만료 안내 없이 게스트로 맞춘다", async () => {
    new PendingResults(store).put({ ...result("b1", "member", B), game_id: "volleyball", saved_at: new Date().toISOString() });
    const tab = setup();
    await tab.session.check();
    cookie = null;
    tab.session.refresh();
    await vi.waitFor(() => expect(tab.session.getState()).toMatchObject({ status: "guest", login: null }));

    cookie = A;
    keep("m1", "member");
    const tab2 = setup({ submitMatchResult: () => Promise.reject(new NetworkError()) });
    await tab2.session.check();
    await vi.waitFor(() => expect(tab2.session.saveState("m1")).toMatchObject({ status: "failed", failure: "retry" }));
    setup({ logout: () => new Promise<void>(() => {}) }).session.logout();
    tab2.session.refresh();
    await vi.waitFor(() => expect(tab2.session.getState()).toMatchObject({ status: "guest", login: null }));
    expect(pending()).toEqual(["b1", "m1"]);
  });

  it("나란히 띄운 창: 한쪽에서 로그인·로그아웃하면 알림을 받은 다른 창이 바로 맞춘다(#99)", async () => {
    cookie = null;
    const tab1 = setup();
    const tab2 = setup();
    tab1.session.onAccountChange(tab2.session.accountChanged);
    await tab1.session.check();
    await tab2.session.check();
    expect(tab2.session.getState().status).toBe("guest");

    await tab1.session.login("B");
    await vi.waitFor(() => expect(tab2.session.getState()).toMatchObject({ status: "member", user: B }));

    tab1.session.logout();
    await vi.waitFor(() => expect(tab2.session.getState()).toMatchObject({ status: "guest", user: null, login: null }));
  });

  it("확인하는 사이에 알림이 오면 끝난 뒤 한 번 더 묻는다(#99)", async () => {
    let answer: (user: User) => void = () => undefined;
    const getMe = vi
      .fn<ApiClient["getMe"]>()
      .mockResolvedValueOnce(A)
      .mockImplementationOnce(() => new Promise<User>((resolve) => (answer = resolve)))
      .mockResolvedValue(B);
    const tab = setup({ getMe });
    await tab.session.check();
    tab.session.refresh();
    tab.session.accountChanged();
    expect(getMe).toHaveBeenCalledTimes(2);
    // 바뀌기 전 쿠키로 물은 답이 와도, 다시 물어 바뀐 계정으로 맞춘다.
    answer(A);
    await vi.waitFor(() => expect(tab.session.getState()).toMatchObject({ status: "member", user: B }));
    expect(getMe).toHaveBeenCalledTimes(3);
  });

  it("앱을 여는 확인 중에 알림이 오면 끝난 뒤 한 번 더 묻는다(S124-02)", async () => {
    let answer: (user: User) => void = () => undefined;
    const getMe = vi
      .fn<ApiClient["getMe"]>()
      .mockImplementationOnce(() => new Promise<User>((resolve) => (answer = resolve)))
      .mockResolvedValue(B);
    const tab = setup({ getMe });
    const opening = tab.session.check();
    tab.session.accountChanged();
    expect(getMe).toHaveBeenCalledTimes(1);
    answer(A);
    await opening;
    await vi.waitFor(() => expect(tab.session.getState()).toMatchObject({ status: "member", user: B }));
    expect(getMe).toHaveBeenCalledTimes(2);
  });

  it("만료 안내가 열린 창도 다른 창의 로그인 알림을 받으면 안내를 닫고 그 회원으로 맞춘다(S124-01)", async () => {
    const tab1 = setup();
    const tab2 = setup();
    tab2.session.onAccountChange(tab1.session.accountChanged);
    await tab1.session.check();
    cookie = null;
    tab1.session.handleAuthError(fail(401, "UNAUTHORIZED"));
    const before = tab1.session.getState().client;

    // 아직 아무도 로그인하지 않았으면 안내를 그대로 둔다.
    tab1.session.accountChanged();
    await vi.waitFor(() => expect(tab1.calls.filter((c) => c === "getMe")).toHaveLength(2));
    expect(tab1.session.getState()).toMatchObject({ status: "member", user: A, login: { expired: true } });

    await tab2.session.login("B");
    await vi.waitFor(() => expect(tab1.session.getState()).toMatchObject({ status: "member", user: B, login: null }));
    expect(tab1.session.getState().client).not.toBe(before);
    expect(tab1.calls).not.toContain("logout");
  });

  it("다른 창에서 닉네임을 정하면 알림을 받은 창도 닉네임을 맞춘다", async () => {
    const fresh: User = { ...A, nickname: null };
    cookie = fresh;
    const tab1 = setup({ setNickname: async () => (cookie = A) });
    const tab2 = setup();
    tab1.session.onAccountChange(tab2.session.accountChanged);
    await tab1.session.check();
    await tab2.session.check();
    expect(tab2.session.getState().user).toEqual(fresh);
    const before = tab2.session.getState().client;

    tab1.session.setUser(await tab1.session.client.setNickname(A.nickname ?? ""));
    await vi.waitFor(() => expect(tab2.session.getState().user).toEqual(A));
    // 계정은 같아 계정별 화면을 다시 불러오지 않는다.
    expect(tab2.session.getState().client).toBe(before);
  });

  describe("닉네임을 저장하는 사이 이 탭에서 계정이 바뀌면 늦게 온 앞 계정 응답으로 덮어쓰지 않는다(#144)", () => {
    /** A가 닉네임을 보내고 응답을 기다리는 동안 change를 한 뒤, 늦게 온 A 응답을 setUser에 넘긴다. */
    async function lateNickname(change: (session: Session) => Promise<void> | void) {
      cookie = { ...A, nickname: null };
      let answer: (user: User) => void = () => {};
      const tab1 = setup({ setNickname: () => new Promise<User>((resolve) => (answer = resolve)) });
      await tab1.session.check();
      const saving = tab1.session.client.setNickname(A.nickname ?? "");
      await change(tab1.session);
      const announced = vi.fn();
      tab1.session.onAccountChange(announced);
      const before = tab1.session.getState();
      answer(A);
      tab1.session.setUser(await saving);
      return { tab1, before, announced };
    }

    it("다른 계정으로 로그인했으면 그 계정을 그대로 둔다", async () => {
      const { tab1, before, announced } = await lateNickname(async (session) => {
        await session.login("B");
      });
      expect(tab1.session.getState()).toBe(before);
      expect(tab1.session.getState()).toMatchObject({ status: "member", user: B });
      // 바뀐 것이 없으므로 다른 창에 알리지 않는다.
      expect(announced).not.toHaveBeenCalled();
    });

    it("로그아웃했으면 게스트로 둔다", async () => {
      const { tab1, before, announced } = await lateNickname((session) => session.logout());
      expect(tab1.session.getState()).toBe(before);
      expect(tab1.session.getState()).toMatchObject({ status: "guest", user: null });
      expect(announced).not.toHaveBeenCalled();
    });
  });

  describe("확인하는 사이 이 탭에서 계정을 바꾸면 늦게 온 앞 계정 응답으로 되돌리지 않는다(S109-01)", () => {
    /** 탭이 다시 보일 때의 GET /me만 늦게 답한다. 나머지는 지금 쿠키로 답한다. */
    function lateRefresh() {
      let late: (user: User) => void = () => undefined;
      const getMe = vi
        .fn<ApiClient["getMe"]>()
        .mockResolvedValueOnce(A)
        .mockImplementationOnce(() => new Promise<User>((resolve) => (late = resolve)))
        .mockImplementation(async () => {
          if (!cookie) throw fail(401, "UNAUTHORIZED");
          return cookie;
        });
      const tab = setup({ getMe });
      return { tab, getMe, answer: (user: User) => late(user) };
    }

    it("로그아웃 뒤", async () => {
      const { tab, getMe, answer } = lateRefresh();
      await tab.session.check();
      tab.session.refresh();
      tab.session.logout();
      await vi.waitFor(() => expect(cookie).toBeNull());
      answer(A);
      await vi.waitFor(() => expect(getMe).toHaveBeenCalledTimes(3));
      await vi.waitFor(() => expect(store.get(LOGGED_OUT_KEY)).toBeNull());
      expect(tab.session.getState()).toMatchObject({ status: "guest", user: null });
    });

    it("다른 계정으로 로그인한 뒤", async () => {
      const { tab, getMe, answer } = lateRefresh();
      await tab.session.check();
      tab.session.refresh();
      await tab.session.login("B");
      answer(A);
      await vi.waitFor(() => expect(getMe).toHaveBeenCalledTimes(3));
      expect(tab.session.getState()).toMatchObject({ status: "member", user: B });
    });
  });

  it("탭을 빠르게 오가도 확인이 끝나기 전에는 GET /me를 한 번만 보낸다", async () => {
    let answer: (user: User) => void = () => undefined;
    const getMe = vi
      .fn<ApiClient["getMe"]>()
      .mockResolvedValueOnce(A)
      .mockImplementationOnce(() => new Promise<User>((resolve) => (answer = resolve)))
      .mockResolvedValue(B);
    const tab = setup({ getMe });
    await tab.session.check();
    for (let i = 0; i < 3; i += 1) tab.session.refresh();
    expect(getMe).toHaveBeenCalledTimes(2);

    // 앞선 확인이 끝나면 다음에 보일 때 다시 묻는다.
    answer(A);
    await vi.waitFor(() => expect(tab.session.getState()).toMatchObject({ status: "member", user: A }));
    await vi.waitFor(() => {
      tab.session.refresh();
      expect(getMe).toHaveBeenCalledTimes(3);
    });
    await vi.waitFor(() => expect(tab.session.getState()).toMatchObject({ status: "member", user: B }));
  });

  it("탭이 다시 보일 때 확인하지 못하거나 로그인 창이 열려 있으면 그대로 둔다", async () => {
    const getMe = vi.fn<ApiClient["getMe"]>().mockResolvedValueOnce(A).mockRejectedValue(new NetworkError());
    const tab = setup({ getMe });
    await tab.session.check();
    tab.session.refresh();
    await vi.waitFor(() => expect(getMe).toHaveBeenCalledTimes(2));
    expect(tab.session.getState()).toMatchObject({ status: "member", user: A });

    // 확인이 실패해도 진행 중 표시는 풀려, 다음에 보일 때 다시 묻는다(#106).
    await vi.waitFor(() => {
      tab.session.refresh();
      expect(getMe).toHaveBeenCalledTimes(3);
    });
    await vi.waitFor(() => {
      tab.session.refresh();
      expect(getMe).toHaveBeenCalledTimes(4);
    });
    expect(tab.session.getState()).toMatchObject({ status: "member", user: A });

    tab.session.openLogin();
    tab.session.refresh();
    expect(getMe).toHaveBeenCalledTimes(4);
  });

  it("게스트 결과는 다른 탭에서 로그인한 동안 보내지 않고, 로그아웃한 뒤 다시 열면 보낸다", async () => {
    const tab = setup();
    await tab.session.check();
    await expect(tab.session.saveResult(result("g1", "guest"))).resolves.toMatchObject({ status: "failed", failure: "held" });
    expect(submitted(tab.calls)).toEqual([]);
    expect(pending()).toEqual(["g1"]);

    cookie = null;
    const reopened = setup();
    await reopened.session.check();
    await vi.waitFor(() => expect(pending()).toEqual([]));
    expect(submitted(reopened.calls)).toEqual(["submit:g1"]);
  });
});

describe("보관 결과 저장소", () => {
  it("깨진 값은 없는 것으로 본다", () => {
    for (const broken of ["{", "null", '[1, {"match_id": 3}]']) {
      store.set(PENDING_RESULTS_KEY, broken);
      expect(pending()).toEqual([]);
      expect(store.get(PENDING_RESULTS_KEY)).toBeNull();
    }
  });

  it("확인할 때마다 24시간이 지난 결과를 저장소에서도 지운다", () => {
    const now = Date.now();
    keep("new", "guest", new Date(now - 23 * 60 * 60_000).toISOString());
    const [fresh] = JSON.parse(store.get(PENDING_RESULTS_KEY)!);
    const old = { ...fresh, match_id: "old", saved_at: new Date(now - 25 * 60 * 60_000).toISOString() };
    store.set(PENDING_RESULTS_KEY, JSON.stringify([old, fresh]));
    expect(new PendingResults(store).find("new")).not.toBeNull();
    expect(JSON.parse(store.get(PENDING_RESULTS_KEY)!)).toEqual([fresh]);
  });

  it("주인은 회원 ID로만 적고 닉네임과 토큰은 담지 않는다", () => {
    keep("m1", "member");
    expect(Object.keys(JSON.parse(store.get(PENDING_RESULTS_KEY)!)[0]).sort()).toEqual(["body", "game_id", "match_id", "owner", "saved_at", "user_id"]);
    expect(store.get(PENDING_RESULTS_KEY)).not.toContain(A.nickname);
  });
});
