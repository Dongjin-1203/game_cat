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

interface Page<Item> {
  items: Item[];
  next_cursor: string | null;
}

export interface PagedResult<Item> extends QueryResult<Page<Item>> {
  /** 첫 쪽과 "더 보기"로 붙인 행 */
  items: Item[];
  /** 다음 쪽이 없으면 idle이고 hasMore가 false다. 실패해도 이미 받은 행은 그대로다. */
  more: { hasMore: boolean; status: "idle" | "loading" | "error"; error: unknown; load: () => void };
}

/** 커서 목록. `load`가 바뀌면(필터·계정 변경) 붙인 행을 버리고 처음부터 다시 부른다. */
export function usePagedQuery<Item>(load: (cursor: string | null) => Promise<Page<Item>>): PagedResult<Item> {
  const loadFirst = useCallback(() => load(null), [load]);
  const first = useApiQuery(loadFirst);
  const [extra, setExtra] = useState<{
    of: typeof load;
    items: Item[];
    cursor: string | null;
    status: "idle" | "loading" | "error";
    error: unknown;
  } | null>(null);

  const page = first.state.data;
  const current = extra?.of === load ? extra : null;
  const cursor = current ? current.cursor : (page?.next_cursor ?? null);
  const items = [...(page?.items ?? []), ...(current?.items ?? [])];

  const loadMore = async () => {
    if (!cursor || current?.status === "loading") return;
    const base = { of: load, items: current?.items ?? [], cursor, error: null };
    // 기다리는 사이 목록이 바뀌었으면 늦게 온 응답을 버린다.
    const settle = (next: typeof extra) => setExtra((now) => (now?.of === load ? next : now));
    setExtra({ ...base, status: "loading" });
    try {
      const next = await load(cursor);
      settle({ ...base, items: [...base.items, ...next.items], cursor: next.next_cursor, status: "idle" });
    } catch (error) {
      settle({ ...base, status: "error", error });
    }
  };

  return {
    ...first,
    items,
    more: { hasMore: cursor !== null, status: current?.status ?? "idle", error: current?.error ?? null, load: () => void loadMore() },
  };
}
