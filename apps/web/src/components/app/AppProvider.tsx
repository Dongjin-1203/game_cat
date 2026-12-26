"use client";

// 앱 공통 상태: 로그인 상태, API 클라이언트, L-01·L-02 창, 키보드 판정.
import { useSearchParams } from "next/navigation";
import { createContext, type ReactNode, useContext, useEffect, useMemo, useState, useSyncExternalStore } from "react";

import { createHttpClient } from "@/lib/api/http-client";
import { MOCK_MODE } from "@/lib/api/mode";
import { createBrowserStore } from "@/lib/browser-store";
import { createMockApp, type MockApp } from "@/lib/mock";
import { Session, type SessionState } from "@/lib/session";

interface AppContextValue extends SessionState {
  session: Session;
  isMember: boolean;
  /** 화면 이동 주소. 가데이터 모드에서는 시나리오 쿼리를 유지한다. */
  href: (path: string) => string;
  hasKeyboard: boolean;
  /** 가데이터 모드의 주소 쿼리. 실제 API로 돌 때는 null이다. */
  mockQuery: URLSearchParams | null;
}

const AppContext = createContext<AppContextValue | null>(null);

/** 같은 브라우저의 창 사이에 계정이 바뀌었음을 알리는 통로 이름. */
const ACCOUNT_CHANNEL = "gc.account";

/** 키보드가 없는 기기: `(any-pointer: fine)`이 없고 `(pointer: coarse)`인 경우(화면 폭으로 판정하지 않는다). */
const FINE_ANY_QUERY = "(any-pointer: fine)";
const COARSE_QUERY = "(pointer: coarse)";

function subscribePointer(callback: () => void) {
  const lists = [window.matchMedia(FINE_ANY_QUERY), window.matchMedia(COARSE_QUERY)];
  for (const list of lists) list.addEventListener("change", callback);
  return () => {
    for (const list of lists) list.removeEventListener("change", callback);
  };
}

function hasKeyboardSnapshot(): boolean {
  const noFinePointer = !window.matchMedia(FINE_ANY_QUERY).matches;
  const coarse = window.matchMedia(COARSE_QUERY).matches;
  return !(noFinePointer && coarse);
}

export function AppProvider({ children }: { children: ReactNode }) {
  const searchParams = useSearchParams();
  const [{ session, mock }] = useState<{ session: Session; mock: MockApp | null }>(() => {
    if (MOCK_MODE) {
      const mock = createMockApp(searchParams);
      return { session: mock.session, mock };
    }
    return { session: new Session(createHttpClient(), createBrowserStore()), mock: null };
  });
  const state = useSyncExternalStore(session.subscribe, session.getState, () => session.initial);
  const detectedKeyboard = useSyncExternalStore(subscribePointer, hasKeyboardSnapshot, () => true);
  const hasKeyboard = mock?.scenario.device === "touch" ? false : detectedKeyboard;

  // 앱을 열 때 한 번 로그인 상태를 확인하고, 보관한 경기 결과를 다시 보낸다.
  useEffect(() => {
    if (!mock) void session.check();
  }, [mock, session]);

  // 다른 탭에서 로그인·로그아웃하거나 계정을 바꿨을 수 있어, 탭이 다시 보이면 계정을 확인한다.
  useEffect(() => {
    if (mock) return;
    const onVisibility = () => {
      if (document.visibilityState === "visible") session.refresh();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, [mock, session]);

  // 나란히 띄운 창은 계속 보이므로, 이 탭에서 로그인·로그아웃하면 다른 창에 알려 바로 계정을 맞추게 한다(#99).
  // 알림에는 "바뀌었다"만 담고 저장하지 않는다. 받은 창은 GET /me로 직접 확인한다.
  useEffect(() => {
    if (mock || typeof BroadcastChannel === "undefined") return;
    const channel = new BroadcastChannel(ACCOUNT_CHANNEL);
    channel.onmessage = () => session.accountChanged();
    const stop = session.onAccountChange(() => channel.postMessage("changed"));
    return () => {
      stop();
      channel.close();
    };
  }, [mock, session]);

  const value = useMemo<AppContextValue>(
    () => ({
      ...state,
      session,
      isMember: state.status === "member",
      href: (path) => (mock ? mock.href(path) : path),
      hasKeyboard,
      mockQuery: mock ? new URLSearchParams(searchParams.toString()) : null,
    }),
    [hasKeyboard, mock, searchParams, session, state],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppContextValue {
  const value = useContext(AppContext);
  if (!value) throw new Error("useApp은 AppProvider 안에서만 쓴다");
  return value;
}
