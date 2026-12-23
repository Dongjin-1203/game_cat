"use client";

// 앱 공통 상태: 가데이터 시나리오, API 클라이언트, 로그인 상태, L-01·L-02 창, 키보드 판정.
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useMemo,
  useSyncExternalStore,
} from "react";

import { type ApiClient, createMockClient } from "@/lib/api/mock-client";
import { isApiError } from "@/lib/api/types";
import { parseScenario, persistentQuery, type Scenario, withQuery } from "@/lib/mock/scenario";

type QueryChanges = Record<string, string | null>;

interface AppContextValue {
  scenario: Scenario;
  client: ApiClient;
  isMember: boolean;
  /** 화면 이동 주소. 로그인 상태 같은 시나리오 값을 유지한다. */
  href: (path: string) => string;
  /** 지금 주소의 쿼리를 바꾼다(창 열기·닫기, 로그인 상태 바꾸기). */
  updateQuery: (changes: QueryChanges) => void;
  openLogin: (reason?: "expired") => void;
  /** 회원 API가 401이면 부른다. 로그인 만료 안내와 함께 L-01을 연다. */
  handleAuthError: (error: unknown) => boolean;
  hasKeyboard: boolean;
}

const AppContext = createContext<AppContextValue | null>(null);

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
  const router = useRouter();
  const pathname = usePathname();
  const scenario = useMemo(() => parseScenario(searchParams), [searchParams]);
  const client = useMemo(() => createMockClient(scenario), [scenario]);
  const detectedKeyboard = useSyncExternalStore(subscribePointer, hasKeyboardSnapshot, () => true);
  const hasKeyboard = scenario.device === "touch" ? false : detectedKeyboard;

  const updateQuery = useCallback(
    (changes: QueryChanges) => {
      const next = new URLSearchParams(searchParams.toString());
      for (const [key, value] of Object.entries(changes)) {
        if (value === null) next.delete(key);
        else next.set(key, value);
      }
      const query = next.toString();
      router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams],
  );

  const openLogin = useCallback(
    (reason?: "expired") => updateQuery({ dialog: "login", reason: reason ?? null }),
    [updateQuery],
  );

  const handleAuthError = useCallback(
    (error: unknown) => {
      if (scenario.auth !== "guest" && isApiError(error, "UNAUTHORIZED")) {
        if (scenario.dialog !== "login") openLogin("expired");
        return true;
      }
      return false;
    },
    [openLogin, scenario.auth, scenario.dialog],
  );

  const value = useMemo<AppContextValue>(
    () => ({
      scenario,
      client,
      isMember: scenario.auth !== "guest",
      href: (path) => withQuery(path, persistentQuery(scenario)),
      updateQuery,
      openLogin,
      handleAuthError,
      hasKeyboard,
    }),
    [client, handleAuthError, hasKeyboard, openLogin, scenario, updateQuery],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export function useApp(): AppContextValue {
  const value = useContext(AppContext);
  if (!value) throw new Error("useApp은 AppProvider 안에서만 쓴다");
  return value;
}
