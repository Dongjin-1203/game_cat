// 가데이터 모드의 앱 상태. 주소 쿼리의 시나리오(scenario.ts)로 로그인 상태와 창을 정한다.
import { createMockClient, example } from "../api/mock-client";
import { createBrowserStore } from "../browser-store";
import { Session, type SessionState } from "../session";
import { type AuthMode, parseScenario, persistentQuery, type Scenario, withQuery } from "./scenario";

export interface MockApp {
  scenario: Scenario;
  session: Session;
  /** 화면을 옮겨도 로그인 상태를 주소에 남긴다. 새로 고쳐도 같은 화면이 나온다. */
  href(path: string): string;
}

function initialState(scenario: Scenario, params: Pick<URLSearchParams, "get">): Partial<Omit<SessionState, "client">> {
  const login = scenario.dialog === "login" ? { expired: params.get("reason") === "expired" } : null;
  const auth: AuthMode = scenario.dialog === "nickname" ? "new_member" : scenario.auth;
  if (auth === "guest") return { status: "guest", login };
  const name = auth === "new_member" ? "without_nickname" : "with_nickname";
  return { status: "member", user: example("getMe", "200", name), login };
}

export function createMockApp(params: Pick<URLSearchParams, "get">): MockApp {
  const scenario = parseScenario(params);
  const session = new Session(createMockClient(scenario), createBrowserStore(), initialState(scenario, params));
  return {
    scenario,
    session,
    href(path) {
      const { status, user } = session.getState();
      const auth: AuthMode = status !== "member" ? "guest" : user?.nickname === null ? "new_member" : "member";
      return withQuery(path, persistentQuery({ ...scenario, auth }));
    },
  };
}
