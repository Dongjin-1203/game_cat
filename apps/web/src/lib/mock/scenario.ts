// 가데이터 시나리오. 명시적 가데이터 모드(NEXT_PUBLIC_API_MODE=mock)에서만 openapi.yaml 예시로 화면을 그린다.
// 시나리오는 주소의 쿼리로 고른다. 화면 검수와 캡처를 같은 주소로 재현하려는 것이다.
//
//   as=guest|member|new_member   로그인 상태(기본 guest). new_member는 닉네임 전 회원(L-02)
//   state=ok|loading|empty|error|expired
//                                화면 주 데이터의 상태. expired는 회원 API가 401(로그인 만료)
//   variant=<예시 이름>           화면별 예시 선택(예: R-01 result의 member_time_limit_forfeit,
//                                LB-01 내 순위 카드의 unranked, L-01의 login_failed)
//   dialog=login|nickname        L-01·L-02 창을 연 상태로 시작
//   device=touch                 키보드가 없는 기기로 보이게 한다
export type AuthMode = "guest" | "member" | "new_member";
export type DataState = "ok" | "loading" | "empty" | "error" | "expired";
export type DialogMode = "login" | "nickname" | null;
export type DeviceMode = "auto" | "touch";

export interface Scenario {
  auth: AuthMode;
  state: DataState;
  variant: string | null;
  dialog: DialogMode;
  device: DeviceMode;
}

type Params = Pick<URLSearchParams, "get">;

function pick<T extends string>(value: string | null, allowed: readonly T[], fallback: T): T {
  return value !== null && (allowed as readonly string[]).includes(value) ? (value as T) : fallback;
}

export function parseScenario(params: Params): Scenario {
  return {
    auth: pick(params.get("as"), ["guest", "member", "new_member"] as const, "guest"),
    state: pick(params.get("state"), ["ok", "loading", "empty", "error", "expired"] as const, "ok"),
    variant: params.get("variant") || null,
    dialog: pick(params.get("dialog"), ["login", "nickname", "none"] as const, "none") === "none"
      ? null
      : (params.get("dialog") as DialogMode),
    device: pick(params.get("device"), ["auto", "touch"] as const, "auto"),
  };
}

/** 화면 이동 때 유지하는 값(로그인 상태, 기기). 나머지는 그 화면에서만 쓴다. */
export function persistentQuery(scenario: Scenario): string {
  const params = new URLSearchParams();
  if (scenario.auth !== "guest") params.set("as", scenario.auth);
  if (scenario.device !== "auto") params.set("device", scenario.device);
  return params.toString();
}

export function withQuery(href: string, query: string): string {
  if (!query) return href;
  return href.includes("?") ? `${href}&${query}` : `${href}?${query}`;
}
