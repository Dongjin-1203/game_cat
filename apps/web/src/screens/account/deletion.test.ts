import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { createMockClient } from "@/lib/api/mock-client";
import { ApiError } from "@/lib/api/types";
import { removeMemberResults } from "@/lib/member-results";
import { parseScenario } from "@/lib/mock/scenario";

import { type DeletionKind, deletionFailureMessage, runDeletion } from "./deletion";
import { DeletionDetails } from "./DeletionDialog";

vi.mock("@/lib/member-results", () => ({ removeMemberResults: vi.fn() }));
vi.mock("next/navigation", () => ({}));

const USER = "00000000-0000-4000-8000-000000000001";
const client = (query: string) => createMockClient(parseScenario(new URLSearchParams(query)), { delayMs: 0 });
const KINDS: DeletionKind[] = ["records", "account"];

beforeEach(() => vi.mocked(removeMemberResults).mockClear());

describe("확인 창 내용", () => {
  const text = (kind: DeletionKind, error: string | null = null) =>
    renderToStaticMarkup(createElement(DeletionDetails, { kind, error }));
  const [removedOf, keptOf] = [0, 1].map((i) => (kind: DeletionKind) => text(kind).split("남는 것")[i]);

  it.each(KINDS)("%s: 지워지는 기록과 남는 것을 모두 알린다", (kind) => {
    for (const item of ["원본 리플레이", "경기 기록", "옮긴 게스트 기록", "전적", "리더보드 항목"]) {
      expect(removedOf(kind)).toContain(item);
    }
    expect(keptOf(kind)).toContain("AI 학습용 사본");
    expect(keptOf(kind)).toContain("AI 상대의 Elo");
  });

  it("회원 정보와 로그인 상태는 계정 삭제 때만 지워진다", () => {
    expect(removedOf("account")).toMatch(/회원 정보.*모든 기기의 로그인 상태/);
    expect(removedOf("records")).not.toMatch(/회원 정보|로그인 상태/);
    expect(keptOf("records")).toContain("계정과 닉네임");
    expect(keptOf("account")).not.toContain("계정과 닉네임");
  });

  it("오류는 창 안에 알림으로 보인다", () => {
    expect(text("records")).not.toContain('role="alert"');
    expect(text("records", "실패 문구")).toMatch(/role="alert"[^>]*>실패 문구/);
  });
});

describe("삭제 실행", () => {
  it("확인 본문을 보내고, 성공하면 보관 결과를 정리한다", async () => {
    const api = client("as=member");
    const deleteMyMatches = vi.spyOn(api, "deleteMyMatches");
    const deleteMe = vi.spyOn(api, "deleteMe");

    await runDeletion("records", api, USER);
    expect(deleteMyMatches).toHaveBeenCalledExactlyOnceWith({ confirm: true });
    expect(deleteMe).not.toHaveBeenCalled();
    expect(removeMemberResults).toHaveBeenLastCalledWith(USER, "volleyball");

    await runDeletion("account", api, USER);
    expect(deleteMe).toHaveBeenCalledExactlyOnceWith({ confirm: true });
    expect(removeMemberResults).toHaveBeenLastCalledWith(USER);
  });

  const failures: [DeletionKind, string, number, string | null][] = KINDS.flatMap((kind) => [
    [kind, "unauthorized", 401, null],
    ...(kind === "records" ? [[kind, "not_found", 404, "새로 고침한 뒤"] as [DeletionKind, string, number, string]] : []),
    [kind, "confirm_required", 422, "새로 고침한 뒤"],
    [kind, "rate_limited", 429, "잠시 후 다시 시도해 주세요"],
    [kind, "internal_error", 500, "삭제하지 못했어요. 다시 시도해 주세요"],
  ]);

  it.each(failures)("%s %s(%i): 보관 결과를 남기고 알맞은 문구를 보인다", async (kind, variant, status, message) => {
    const error = await runDeletion(kind, client(`as=member&variant=${variant}`), USER).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(status);
    expect(removeMemberResults).not.toHaveBeenCalled();
    // 401은 로그인 만료 안내(handleAuthError)가 맡는다.
    if (message) expect(deletionFailureMessage(error)).toContain(message);
  });

  it("연결이 끊겨도 다시 시도하라고 알린다", () => {
    expect(deletionFailureMessage(new TypeError("Failed to fetch"))).toBe("삭제하지 못했어요. 다시 시도해 주세요");
  });
});
