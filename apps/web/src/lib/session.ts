// 로그인 상태와 그에 딸린 흐름(앱 열 때 확인, 로그인·기록 이전, 로그아웃, 결과 저장·재전송).
// 순서 규칙은 docs/api/front-requests.md 4절을 따른다. 화면(React)을 모르고, AppProvider가 구독한다.
import type { ApiClient } from "./api/client";
import {
  classifySaveFailure,
  DeletionUnconfirmedError,
  isFinalSaveFailure,
  isUnansweredFailure,
  OtherOwnerError,
  type SaveFailure,
} from "./api/failure";
import { ApiError, GAME_ID, isApiError, type MatchResult, NetworkError, type User } from "./api/types";
import type { KeyValueStore } from "./browser-store";
import { type MatchOwnerRef, type PendingResult, PendingResults } from "./pending-results";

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
/** `Retry-After`가 0이거나 아주 작아도 이만큼은 쉬고 다시 보낸다. */
const RETRY_AFTER_MIN_MS = 5_000;
/** setTimeout은 약 25일을 넘으면 바로 울린다. 그 전에 깨어나 남은 시간을 다시 잰다. */
const TIMER_MAX_MS = 24 * 60 * 60_000;

const sessionExpired = () => new ApiError(401, { code: "UNAUTHORIZED", message: "session expired" });

export interface LoginOutcome {
  /** 게스트 기록을 옮길 수 있는 시간이 지났다(GUEST_MIGRATION_EXPIRED). */
  migrationExpired: boolean;
  /** 기록 이전 전에 올리지 못해 저장할 수 없게 된 게스트 결과 수. 로그인 창이 한 번 알린다. */
  lostGuestResults: number;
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
  /** 탭이 다시 보일 때의 확인. 끝나기 전에 또 보이면 새로 묻지 않는다(#106). */
  private refreshing: Promise<void> | null = null;
  /** 확인하는 사이 다른 창에서 계정을 바꿨다. 그 확인은 바뀌기 전 쿠키로 물었을 수 있어 끝나면 한 번 더 묻는다(#99). */
  private refreshAgain = false;
  /** 응답을 기다리는 로그아웃 요청. 그 응답은 세션 쿠키를 이름으로 지우므로 새 로그인보다 늦게 오면 새 쿠키를 지운다(#129). */
  private readonly loggingOut = new Set<Promise<unknown>>();
  /** 만료 안내를 닫은 뒤 로그아웃할지 확인하는 중. 끝나기 전에는 새 경기를 시작하지 않는다(S115-01). */
  private closing: Promise<void> | null = null;
  private readonly accountListeners = new Set<() => void>();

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
      this.refreshIfChanged();
    });
    return this.checking;
  };

  private async runCheck(): Promise<void> {
    if (this.isLoggedOut()) {
      this.update({ status: "guest", user: null });
      void this.sendLogout().catch(() => undefined);
      void this.resend();
      return;
    }
    if (this.state.status !== "checking") this.update({ status: "checking" });
    try {
      await this.identify();
    } catch {
      this.update({ status: "unknown", user: null });
      void this.resend();
    }
  }

  /**
   * 지금 쿠키가 누구 것인지 서버에 묻는다. 회원이면 `user_id`, 게스트면 null.
   * 다른 탭에서 로그인·로그아웃하면 이 탭이 기억하는 계정과 다를 수 있어, 경기를 시작하고 결과를 보낼 때마다 확인한다.
   */
  private async identify(options: { signedOut?: boolean } = {}): Promise<string | null> {
    if (this.isLoggedOut()) {
      // 다른 탭에서 로그아웃하는 중이다.
      if (options.signedOut) this.adopt(null, options);
      return null;
    }
    const { client } = this.state;
    let user: User | null = null;
    try {
      user = await client.getMe();
    } catch (error) {
      if (!isApiError(error, "UNAUTHORIZED")) throw error;
    }
    // 기다리는 사이 이 탭에서 계정이 바뀌었으면 다시 묻는다.
    if (client !== this.state.client) return this.identify(options);
    this.adopt(user, options);
    return user?.user_id ?? null;
  }

  /**
   * 탭이 다시 보일 때 부른다. 그사이 다른 탭에서 로그인·로그아웃하거나 계정을 바꿨으면 이 탭의 닉네임과 화면을 맞춘다.
   * 앱을 열 때처럼 401은 만료 안내 없이 게스트로 본다. 다만 이 회원의 결과가 보관돼 있으면 만료 안내를 연다(#104). 확인하지 못하면(연결 끊김) 그대로 둔다.
   */
  readonly refresh = (): void => {
    const { status, login } = this.state;
    // 로그인 창이 열려 있으면(로그인 중, 만료 안내) 그 흐름이 계정을 정한다.
    if (this.checking || this.refreshing || login || (status !== "guest" && status !== "member")) return;
    this.refreshing = this.identify({ signedOut: true })
      .then(
        () => undefined,
        () => undefined,
      )
      .finally(() => {
        this.refreshing = null;
        this.refreshIfChanged();
      });
  };

  /** 다른 창이 이 브라우저의 계정을 바꿨다고 알렸다(#99). 탭이 다시 보일 때와 같이 계정을 맞춘다. */
  readonly accountChanged = (): void => {
    if (this.checking || this.refreshing) this.refreshAgain = true;
    else if (this.state.login?.expired) this.followOtherWindow();
    else this.refresh();
  };

  /**
   * 만료 안내가 열린 채 다른 창에서 로그인했다는 알림을 받았다. 다시 로그인됐으면 안내를 닫고 그 회원으로 맞춘다(S124-01).
   * 안내를 연 채 두면, 닫을 때 로그아웃이 같은 쿠키를 쓰는 다른 창의 새 로그인까지 끝낸다.
   */
  private followOtherWindow(): void {
    const { client } = this.state;
    this.refreshing = client
      .getMe()
      .then(
        (user) => {
          if (client !== this.state.client || !this.state.login?.expired) return;
          this.update({ status: "member", user, login: null, client: { ...client } });
          void this.resend({ again: true });
        },
        // 아직 로그인되지 않았거나(401) 확인하지 못하면 안내를 그대로 둔다.
        () => undefined,
      )
      .finally(() => {
        this.refreshing = null;
        this.refreshIfChanged();
      });
  }

  private refreshIfChanged(): void {
    if (!this.refreshAgain) return;
    this.refreshAgain = false;
    this.accountChanged();
  }

  /** 이 탭에서 로그인·로그아웃하면 부른다. AppProvider가 다른 창에 알린다(#99). */
  readonly onAccountChange = (listener: () => void): (() => void) => {
    this.accountListeners.add(listener);
    return () => this.accountListeners.delete(listener);
  };

  private announce(): void {
    for (const listener of this.accountListeners) listener();
  }

  /** 확인한 계정이 이 탭이 기억하는 것과 다르면 맞춘다. 회원 화면의 401은 만료 안내가 맡으므로 바꾸지 않는다(signedOut이면 게스트로 바꾼다). */
  private adopt(user: User | null, { signedOut = false } = {}): void {
    const { status, user: known, client } = this.state;
    if (user && status === "member" && known?.user_id === user.user_id) {
      // 같은 회원이 다른 창에서 닉네임을 정했으면 이 창의 닉네임도 맞춘다.
      if (known.nickname !== user.nickname) this.update({ user });
      return;
    }
    if (!user && (status === "guest" || (status === "member" && !signedOut))) return;
    // 숨긴 동안 만료됐는데 이 회원의 결과가 보관돼 있으면, 다시 로그인해야 저장된다는 것을 만료 안내로 알린다(#104).
    // 다른 탭에서 로그아웃하는 중(표시가 남음)이면 안내하지 않는다. 안내를 닫으면 로그아웃과 같은 길로 게스트가 된다.
    if (!user && status === "member" && known && !this.isLoggedOut() && this.hasPendingFor(known.user_id)) {
      if (!this.state.login) this.update({ login: { expired: true } });
      return;
    }
    const switched = status === "guest" || status === "member";
    this.update({ status: user ? "member" : "guest", user, client: switched ? { ...client } : client });
    void this.resend({ again: true });
  }

  /** 경기 시작 전에 이 경기의 주인을 정한다. 정할 수 없으면 실패한다(회원 경기가 게스트 화면에서 열리지 않게). */
  async ownerForNewMatch(): Promise<MatchOwnerRef> {
    if (this.closing) await this.closing;
    if (this.isLoggedOut()) await this.sendLogout();
    if (this.checking) await this.checking;
    const user_id = await this.identify();
    if (user_id !== null) return { owner: "member", user_id };
    if (this.state.status === "member") throw sessionExpired();
    return { owner: "guest", user_id };
  }

  readonly openLogin = (): void => this.update({ login: { expired: false } });

  /** 회원 요청이 401이면 만료 안내와 함께 L-01을 연다. */
  readonly handleAuthError = (error: unknown): boolean => {
    if (!isApiError(error, "UNAUTHORIZED")) return false;
    if (!this.state.login) this.update({ login: { expired: true } });
    return true;
  };

  /**
   * L-01을 닫는다. 만료로 연 창을 취소하면 바로 게스트 화면으로 바꾸고, 남은 만료 쿠키는 로그아웃으로 지운다(그래야 게스트 경기를 할 수 있다).
   * 다만 안내를 연 사이 다른 창에서 다시 로그인했으면 쿠키는 그 회원 것이다. 로그아웃하면 그 세션까지 끝나므로 먼저 확인해 그 회원으로 맞춘다(S115-01).
   */
  readonly closeLogin = (): void => {
    if (!this.state.login?.expired) {
      this.update({ login: null });
      return;
    }
    this.update({ status: "guest", user: null, login: null, client: { ...this.client } });
    const { client } = this.state;
    this.closing = client
      .getMe()
      .then(
        (user) => {
          if (client === this.state.client) this.adopt(user);
        },
        () => {
          if (client === this.state.client) this.logout();
        },
      )
      .finally(() => {
        this.closing = null;
      });
  };

  async login(idToken: string): Promise<LoginOutcome> {
    // 만료 안내를 닫고 확인하는 중이면 먼저 끝까지 기다린다(S133-01). 확인이 401이면 그때 로그아웃을 보내고(loggingOut에 바로 들어간다),
    // 아래 #134의 기다림이 그 로그아웃도 기다리므로 늦은 응답이 새 세션 쿠키를 지우지 않는다(#129).
    if (this.closing) await this.closing;
    // 이전 뒤에는 게스트 쿠키가 없어지므로 보관한 게스트 결과를 먼저 올린다.
    // 앞선 이전이 실패한 뒤 회원 화면이라 멈춘 게스트 결과도 여기서 보내야 지워지지 않는다.
    await this.resend({ again: true });
    // 늦게 온 로그아웃 응답이 새 세션 쿠키를 지우지 않게, 보낸 로그아웃이 끝난 뒤에 로그인한다(실패해도 기다리기만 한다).
    await Promise.allSettled([...this.loggingOut]);
    const { user } = await this.client.loginWithGoogle(idToken);
    this.store.remove(LOGGED_OUT_KEY);
    const outcome = await this.claimGuestMatches();
    this.update({
      status: "member",
      user,
      client: { ...this.client },
      login: outcome.migrationExpired || outcome.lostGuestResults > 0 ? { expired: false } : null,
    });
    this.announce();
    // 로그인이 만료됐거나 다른 계정이라 멈춘 결과도 다시 본다.
    void this.resend({ again: true });
    return outcome;
  }

  /** 로그인 직후에만 부른다. 실패해도 로그인은 유지하고 다음 로그인 때 다시 한다. */
  private async claimGuestMatches(): Promise<LoginOutcome> {
    try {
      await this.client.claimGuestMatches();
    } catch (error) {
      // GUEST_ALREADY_LINKED는 이전이 끝난 것으로 본다. 나머지는 게스트 쿠키가 남아 있어 보관한 결과도 그대로 둔다.
      if (!isApiError(error, "GUEST_ALREADY_LINKED")) {
        return { migrationExpired: isApiError(error, "GUEST_MIGRATION_EXPIRED"), lostGuestResults: 0 };
      }
    }
    return { migrationExpired: false, lostGuestResults: this.dropGuestResults() };
  }

  /** 이전이 끝나면 게스트 쿠키를 쓸 수 없어, 그때까지 올리지 못한 게스트 결과는 저장할 길이 없다. 지우고 그 수를 돌려준다. */
  private dropGuestResults(): number {
    return this.dropResults((entry) => entry.owner === "guest");
  }

  private dropResults(shouldDrop: (entry: PendingResult) => boolean): number {
    const lost = this.pending.list().filter(shouldDrop);
    for (const { match_id } of lost) {
      this.pending.remove(match_id);
      this.setSave(match_id, { status: "failed", failure: "rejected", error: null, retryAt: null });
    }
    return lost.length;
  }

  /** L-02에서 닉네임을 정했다. 나란히 띄운 다른 창도 닉네임을 맞추게 알린다. */
  readonly setUser = (user: User): void => {
    // 닉네임을 저장하는 사이 이 탭에서 로그아웃하거나 다른 계정으로 바꿨으면, 늦게 온 앞 계정 응답으로 지금 사용자를 덮어쓰지 않는다(#144).
    const { status, user: known } = this.state;
    if (status !== "member" || known?.user_id !== user.user_id) return;
    this.update({ user });
    this.announce();
  };

  /** 응답을 기다리지 않고 바로 게스트 화면으로 바꾼다. 표시는 서버가 204를 줄 때까지 남는다. */
  readonly logout = (): void => {
    this.store.set(LOGGED_OUT_KEY, "1");
    this.update({ status: "guest", user: null, login: null, client: { ...this.client } });
    this.announce();
    void this.sendLogout().catch(() => undefined);
  };

  /** A-01 기록 삭제. 이 게임에서 그 회원이 보관한 결과도 지운다(지운 경기라 다시 보내도 404다). 실패하면 그대로 둔다. */
  async deleteRecords(userId: string): Promise<void> {
    await this.confirmAccount(userId);
    await this.confirmDeletion(this.client.deleteMyMatches({ confirm: true, user_id: userId }), async () => {
      if ((await this.identify()) !== userId) return false;
      return (await this.client.listMyMatches({ result: "all" })).items.length === 0;
    });
    this.dropResults((entry) => entry.user_id === userId && entry.game_id === GAME_ID);
  }

  /** A-01 계정 삭제. 서버가 모든 세션을 지우므로 이 탭도 로그아웃과 같은 길로 게스트가 된다. */
  async deleteAccount(userId: string): Promise<void> {
    await this.confirmAccount(userId);
    // 보내기 직전에 로그인을 확인했으므로, 이 탭에서 로그아웃하지 않았는데 401이면 계정이 지워진 것으로 본다.
    await this.confirmDeletion(
      this.client.deleteMe({ confirm: true, user_id: userId }),
      async () => !this.isLoggedOut() && (await this.identify()) === null && !this.isLoggedOut(),
    );
    this.dropResults((entry) => entry.user_id === userId);
    this.logout();
  }

  /** 응답을 받지 못하면 서버가 지웠는지 모른다. 다시 확인해 지워졌으면 성공으로, 아니면 "모른다"로 끝낸다(늦게 지워질 수도 있다). */
  private async confirmDeletion(request: Promise<void>, isDeleted: () => Promise<boolean>): Promise<void> {
    try {
      await request;
    } catch (error) {
      // 확인과 삭제 사이에 다른 탭에서 계정이 바뀌어 서버가 아무것도 지우지 않았다. 이 탭의 계정을 다시 맞춘다.
      if (isApiError(error, "ACCOUNT_MISMATCH")) {
        const current = await this.identify().catch(() => undefined);
        throw current === null ? sessionExpired() : new OtherOwnerError();
      }
      if (!isUnansweredFailure(error)) throw error;
      if (!(await isDeleted().catch(() => false))) throw new DeletionUnconfirmedError();
    }
  }

  /** 다른 탭에서 계정을 바꿨으면 확인 창에 보인 회원이 아닌 회원을 지우게 된다. 되돌릴 수 없으므로 보내기 직전에 확인한다. 그 뒤에 바뀌는 것은 서버가 `user_id`로 막는다. */
  private async confirmAccount(userId: string): Promise<void> {
    const current = await this.identify();
    if (current === userId) return;
    throw current === null ? sessionExpired() : new OtherOwnerError();
  }

  private hasPendingFor(userId: string): boolean {
    return this.pending.list().some((entry) => entry.owner === "member" && entry.user_id === userId);
  }

  private isLoggedOut(): boolean {
    return this.store.get(LOGGED_OUT_KEY) !== null;
  }

  private async sendLogout(): Promise<void> {
    const { client } = this.state;
    const sent = client.logout();
    this.loggingOut.add(sent);
    try {
      await sent;
    } finally {
      this.loggingOut.delete(sent);
    }
    // 그 사이 새로 로그인·로그아웃했으면 그쪽이 표시를 관리한다.
    if (client === this.state.client) this.store.remove(LOGGED_OUT_KEY);
  }

  readonly saveState = (matchId: string): SaveState | undefined => this.saves.get(matchId);

  /** 결과를 보관하고 보낸다. 같은 경기를 다시 부르면 처음 것을 이어 간다. */
  saveResult({ match_id, owner, user_id, body }: Pick<PendingResult, "match_id" | "owner" | "user_id" | "body">): Promise<SaveState> {
    const done = this.saves.get(match_id);
    if (done) return this.sending.get(match_id) ?? Promise.resolve(done);
    const entry: PendingResult = { game_id: GAME_ID, match_id, owner, user_id, body, saved_at: new Date().toISOString() };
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
    const request = this.confirmOwner(entry)
      .then(() => this.client.submitMatchResult(match_id, body))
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

  /** 보관한 결과의 주인이 지금 로그인한 계정이 아니면 보내지 않고, 지우지도 않는다. */
  private async confirmOwner({ user_id }: PendingResult): Promise<void> {
    const current = await this.identify().catch((error: unknown) => {
      // 결과를 보내기 전의 실패다. 상태 코드가 무엇이든 보관한 결과를 지울 이유가 되지 않는다.
      throw isFinalSaveFailure(error) ? new NetworkError(error) : error;
    });
    if (current === user_id) return;
    throw current === null ? sessionExpired() : new OtherOwnerError();
  }

  private saveFailed(entry: PendingResult, error: unknown): SaveState {
    const failure = classifySaveFailure(error);
    if (isFinalSaveFailure(error)) this.pending.remove(entry.match_id);
    if (failure !== "retry") return { status: "failed", failure, error, retryAt: null };

    const retryAfterMs = error instanceof ApiError ? error.retryAfterMs : null;
    if (retryAfterMs === null) {
      this.scheduleResend(Date.now() + Math.min(RETRY_MIN_MS * 2 ** this.failuresInRow, RETRY_MAX_MS));
      this.failuresInRow += 1;
      return { status: "failed", failure, error, retryAt: null };
    }
    const retryAt = Date.now() + Math.max(retryAfterMs, RETRY_AFTER_MIN_MS);
    // 보내는 사이 기록·계정을 삭제했으면 지운 결과를 되살리지 않는다.
    if (this.pending.find(entry.match_id)) this.pending.put({ ...entry, retry_at: new Date(retryAt).toISOString() });
    this.scheduleResend(retryAt);
    return { status: "failed", failure, error, retryAt };
  }

  /** 가장 이른 때 하나만 잡는다. 그때 보낼 수 없는 결과는 resend가 다음 때를 다시 잡는다. */
  private scheduleResend(at: number): void {
    if (this.timer && this.timer.at <= at) return;
    if (this.timer) clearTimeout(this.timer.id);
    const run = () => {
      this.timer = null;
      void this.resend();
    };
    this.timer = { at, id: setTimeout(run, Math.min(Math.max(0, at - Date.now()), TIMER_MAX_MS)) };
  }

  /** 보관한 결과를 차례로 다시 보낸다. 서버가 받지 못하는 상태면 멈추고 나머지는 다음 때로 미룬다. */
  private async resend({ again = false } = {}): Promise<void> {
    for (const entry of this.pending.list()) {
      const known = this.saves.get(entry.match_id);
      // 로그인이 만료됐거나 다른 계정이라 멈춘 결과는 계정이 바뀔 때까지 보내지 않는다.
      if (!again && known?.status === "failed" && known.failure !== "retry") continue;
      const retryAt = entry.retry_at === undefined ? 0 : Date.parse(entry.retry_at);
      if (retryAt > Date.now()) {
        this.scheduleResend(retryAt);
        continue;
      }
      const state = await this.send(entry);
      if (state.status === "failed" && state.failure === "retry") return;
    }
  }
}
