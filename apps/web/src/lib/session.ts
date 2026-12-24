// 로그인 상태와 그에 딸린 흐름(앱 열 때 확인, 로그인·기록 이전, 로그아웃, 결과 저장·재전송).
// 순서 규칙은 docs/api/front-requests.md 4절을 따른다. 화면(React)을 모르고, AppProvider가 구독한다.
import type { ApiClient } from "./api/client";
import { classifySaveFailure, isFinalSaveFailure, type SaveFailure } from "./api/failure";
import { ApiError, GAME_ID, isApiError, type MatchResult, type User } from "./api/types";
import type { KeyValueStore } from "./browser-store";
import { type MatchOwner, type PendingResult, PendingResults } from "./pending-results";

export const LOGGED_OUT_KEY = "gc.logged_out";

export interface SessionState {
  /** checking: 앱을 열고 확인하는 중. unknown: 확인하지 못했다(연결 끊김, 서버 오류). */
  status: "checking" | "guest" | "member" | "unknown";
  /** 회원일 때만 있다. 닉네임이 null이면 L-02를 연다. */
  user: User | null;
  /** L-01 창. expired면 만료 안내를 함께 보인다. */
  login: { expired: boolean } | null;
  /** 하는 일은 늘 같지만 로그인·로그아웃할 때마다 새 객체다. 이 값으로 부르는 화면은 계정이 바뀌면 다시 불러온다. */
  client: ApiClient;
}

/** 경기 하나의 저장 진행. R-01이 보여 준다. */
export type SaveState =
  | { status: "sending" }
  | { status: "saved"; result: MatchResult }
  | {
      status: "failed";
      failure: SaveFailure;
      error: unknown;
      /** 429면 이 시각(ms) 전에는 다시 보내지 않는다. */
      retryAt: number | null;
    };

/** `Retry-After`가 없는 실패(500, 연결 끊김) 뒤 저절로 다시 보내는 간격. 거듭 실패하면 두 배씩 늘린다. */
const RETRY_MIN_MS = 30_000;
const RETRY_MAX_MS = 5 * 60_000;

export interface LoginOutcome {
  /** 게스트 기록을 옮길 수 있는 시간이 지났다(GUEST_MIGRATION_EXPIRED). */
  migrationExpired: boolean;
}

export class Session {
  readonly initial: SessionState;
  private state: SessionState;
  private readonly listeners = new Set<() => void>();
  private readonly pending: PendingResults;
  private readonly saves = new Map<string, SaveState>();
  private readonly sending = new Map<string, Promise<SaveState>>();
  private failuresInRow = 0;
  private timer: { id: ReturnType<typeof setTimeout>; at: number } | null = null;
  private checking: Promise<void> | null = null;

  constructor(
    readonly client: ApiClient,
    private readonly store: KeyValueStore,
    initial: Partial<Omit<SessionState, "client">> = {},
  ) {
    this.initial = { status: "checking", user: null, login: null, client, ...initial };
    this.state = this.initial;
    this.pending = new PendingResults(store);
  }

  readonly getState = (): SessionState => this.state;

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  private update(changes: Partial<SessionState>): void {
    this.state = { ...this.state, ...changes };
    for (const listener of this.listeners) listener();
  }

  /** 앱을 열 때와 확인에 실패한 뒤 "다시 시도". 401은 만료 안내 없이 게스트로 본다. */
  readonly check = (): Promise<void> => {
    this.checking ??= this.runCheck().finally(() => {
      this.checking = null;
    });
    return this.checking;
  };

  private async runCheck(): Promise<void> {
    this.pending.prune();
    void this.resend("guest");
    if (this.isLoggedOut()) {
      this.update({ status: "guest", user: null });
      void this.sendLogout().catch(() => undefined);
      return;
    }
    if (this.state.status !== "checking") this.update({ status: "checking" });
    const { client } = this.state;
    try {
      const user = await client.getMe();
      if (client !== this.state.client) return;
      this.update({ status: "member", user });
      void this.resend("member");
    } catch (error) {
      if (client !== this.state.client) return;
      this.update({ status: isApiError(error, "UNAUTHORIZED") ? "guest" : "unknown", user: null });
    }
  }

  /** 경기 시작 전에 이 경기의 주인을 정한다. 정할 수 없으면 실패한다(회원 경기가 게스트 화면에서 열리지 않게). */
  async ownerForNewMatch(): Promise<MatchOwner> {
    if (this.isLoggedOut()) await this.sendLogout();
    if (this.checking) await this.checking;
    if (this.state.status === "unknown") await this.check();
    const { status } = this.state;
    if (status === "member" || status === "guest") return status;
    throw new Error("login state is unknown");
  }

  readonly openLogin = (): void => this.update({ login: { expired: false } });

  /** 회원 요청이 401이면 만료 안내와 함께 L-01을 연다. */
  readonly handleAuthError = (error: unknown): boolean => {
    if (!isApiError(error, "UNAUTHORIZED")) return false;
    if (!this.state.login) this.update({ login: { expired: true } });
    return true;
  };

  /** L-01을 닫는다. 만료로 연 창을 취소하면 게스트로 본다. 남은 만료 쿠키는 로그아웃으로 지워야 게스트 경기를 할 수 있다. */
  readonly closeLogin = (): void => {
    if (this.state.login?.expired) this.logout();
    else this.update({ login: null });
  };

  async login(idToken: string): Promise<LoginOutcome> {
    // 이전 뒤에는 게스트 쿠키가 없어지므로 보관한 게스트 결과를 먼저 올린다.
    await this.resend("guest");
    const { user } = await this.client.loginWithGoogle(idToken);
    this.store.remove(LOGGED_OUT_KEY);
    const migrationExpired = await this.claimGuestMatches();
    this.update({
      status: "member",
      user,
      client: { ...this.client },
      login: migrationExpired ? { expired: false } : null,
    });
    // 로그인이 만료돼 멈춘 결과도 다시 보낸다.
    void this.resend("member", { again: true });
    return { migrationExpired };
  }

  /** 로그인 직후에만 부른다. 실패해도 로그인은 유지하고 다음 로그인 때 다시 한다. */
  private async claimGuestMatches(): Promise<boolean> {
    try {
      await this.client.claimGuestMatches();
    } catch (error) {
      // GUEST_ALREADY_LINKED를 비롯한 나머지는 알리지 않는다.
      return isApiError(error, "GUEST_MIGRATION_EXPIRED");
    }
    return false;
  }

  readonly setUser = (user: User): void => this.update({ user });

  /** 응답을 기다리지 않고 바로 게스트 화면으로 바꾼다. 표시는 서버가 204를 줄 때까지 남는다. */
  readonly logout = (): void => {
    this.store.set(LOGGED_OUT_KEY, "1");
    this.update({ status: "guest", user: null, login: null, client: { ...this.client } });
    void this.sendLogout().catch(() => undefined);
  };

  private isLoggedOut(): boolean {
    return this.store.get(LOGGED_OUT_KEY) !== null;
  }

  private async sendLogout(): Promise<void> {
    const { client } = this.state;
    await client.logout();
    // 그 사이 새로 로그인·로그아웃했으면 그쪽이 표시를 관리한다.
    if (client === this.state.client) this.store.remove(LOGGED_OUT_KEY);
  }

  readonly saveState = (matchId: string): SaveState | undefined => this.saves.get(matchId);

  /** 결과를 보관하고 보낸다. 같은 경기를 다시 부르면 처음 것을 이어 간다. */
  saveResult({ match_id, owner, body }: Pick<PendingResult, "match_id" | "owner" | "body">): Promise<SaveState> {
    const done = this.saves.get(match_id);
    if (done) return this.sending.get(match_id) ?? Promise.resolve(done);
    const entry: PendingResult = { game_id: GAME_ID, match_id, owner, body, saved_at: new Date().toISOString() };
    this.pending.put(entry);
    return this.send(entry);
  }

  /** R-01 "다시 시도". `Retry-After`가 끝나기 전이면 보내지 않는다. */
  retrySave(matchId: string): void {
    const state = this.saves.get(matchId);
    if (state?.status !== "failed" || (state.retryAt !== null && state.retryAt > Date.now())) return;
    const entry = this.pending.find(matchId);
    if (entry) void this.send(entry);
    else this.setSave(matchId, { ...state, failure: "rejected" });
  }

  private setSave(matchId: string, state: SaveState): SaveState {
    this.saves.set(matchId, state);
    this.update({});
    return state;
  }

  private send(entry: PendingResult): Promise<SaveState> {
    const { match_id, body } = entry;
    const current = this.sending.get(match_id);
    if (current) return current;
    this.setSave(match_id, { status: "sending" });
    const request = this.client
      .submitMatchResult(match_id, body)
      .then(
        (result): SaveState => {
          this.failuresInRow = 0;
          this.pending.remove(match_id);
          return { status: "saved", result };
        },
        (error: unknown) => this.saveFailed(entry, error),
      )
      .then((state) => {
        this.sending.delete(match_id);
        return this.setSave(match_id, state);
      });
    this.sending.set(match_id, request);
    return request;
  }

  private saveFailed(entry: PendingResult, error: unknown): SaveState {
    const failure = classifySaveFailure(error);
    if (isFinalSaveFailure(error)) this.pending.remove(entry.match_id);
    if (failure !== "retry") return { status: "failed", failure, error, retryAt: null };

    const waitMs = error instanceof ApiError ? error.retryAfterMs : null;
    if (waitMs === null) {
      this.scheduleResend(Date.now() + Math.min(RETRY_MIN_MS * 2 ** this.failuresInRow, RETRY_MAX_MS));
      this.failuresInRow += 1;
      return { status: "failed", failure, error, retryAt: null };
    }
    const retryAt = Date.now() + waitMs;
    this.pending.put({ ...entry, retry_at: new Date(retryAt).toISOString() });
    this.scheduleResend(retryAt);
    return { status: "failed", failure, error, retryAt };
  }

  /** 가장 이른 때 하나만 잡는다. 그때 보낼 수 없는 결과는 resend가 다음 때를 다시 잡는다. */
  private scheduleResend(at: number): void {
    if (this.timer && this.timer.at <= at) return;
    if (this.timer) clearTimeout(this.timer.id);
    const run = () => {
      this.timer = null;
      void this.resend("guest");
      if (this.state.status === "member") void this.resend("member");
    };
    this.timer = { at, id: setTimeout(run, Math.max(0, at - Date.now())) };
  }

  /** 보관한 결과를 차례로 다시 보낸다. 서버가 받지 못하는 상태면 멈추고 나머지는 다음 때로 미룬다. */
  private async resend(owner: MatchOwner, { again = false } = {}): Promise<void> {
    for (const entry of this.pending.list(owner)) {
      const known = this.saves.get(entry.match_id);
      // 로그인이 만료돼 멈춘 결과는 다시 로그인할 때까지 보내지 않는다.
      if (!again && known?.status === "failed" && known.failure !== "retry") continue;
      const retryAt = entry.retry_at === undefined ? 0 : Date.parse(entry.retry_at);
      if (retryAt > Date.now()) {
        this.scheduleResend(retryAt);
        continue;
      }
      const state = await this.send(entry);
      if (state.status === "failed" && (state.failure === "retry" || state.failure === "expired")) return;
    }
  }
}
