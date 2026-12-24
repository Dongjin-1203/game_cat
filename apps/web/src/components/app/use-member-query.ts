"use client";

// 회원 API 조회. 게스트면 부르지 않고, 401이면 만료 안내와 함께 L-01을 연다.
import { useEffect } from "react";

import { type QueryResult, useApiQuery } from "@/lib/use-api-query";

import { useApp } from "./AppProvider";

/** 401이면 L-01을 연다. 같은 오류로는 한 번만 연다. */
export function useExpiredLogin(error: unknown): void {
  const { session } = useApp();
  useEffect(() => {
    if (error) session.handleAuthError(error);
  }, [error, session]);
}

export function useMemberQuery<T>(load: () => Promise<T>): QueryResult<T> {
  const { isMember } = useApp();
  const query = useApiQuery(load, isMember);
  useExpiredLogin(query.state.error);
  return query;
}
