"use client";

// 화면 데이터 요청 상태(불러오는 중, 성공, 실패)와 "다시 시도".
import { useCallback, useEffect, useState } from "react";

export type QueryState<T> =
  | { status: "loading"; data: null; error: null }
  | { status: "success"; data: T; error: null }
  | { status: "error"; data: null; error: unknown };

export interface QueryResult<T> {
  state: QueryState<T>;
  retry: () => void;
}

/** `load`가 바뀌면(시나리오·필터 변경) 다시 부른다. `enabled`가 false면 부르지 않고 loading으로 둔다. */
export function useApiQuery<T>(load: () => Promise<T>, enabled = true): QueryResult<T> {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<QueryState<T>>({ status: "loading", data: null, error: null });
  const [lastKey, setLastKey] = useState<{ load: typeof load; attempt: number; enabled: boolean } | null>(null);

  // 요청 조건이 바뀌면 렌더 중에 loading으로 되돌린다(effect 안 setState를 피한다).
  if (!lastKey || lastKey.load !== load || lastKey.attempt !== attempt || lastKey.enabled !== enabled) {
    setLastKey({ load, attempt, enabled });
    setState({ status: "loading", data: null, error: null });
  }

  useEffect(() => {
    if (!enabled) return;
    let active = true;
    load().then(
      (data) => active && setState({ status: "success", data, error: null }),
      (error: unknown) => active && setState({ status: "error", data: null, error }),
    );
    return () => {
      active = false;
    };
  }, [load, attempt, enabled]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return { state, retry };
}
