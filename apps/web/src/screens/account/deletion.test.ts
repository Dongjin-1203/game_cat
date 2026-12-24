import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { OtherOwnerError } from "@/lib/api/failure";
import { example } from "@/lib/api/mock-client";
import { ApiError, NetworkError } from "@/lib/api/types";

import { type DeletionKind, deletionFailureMessage } from "./deletion";
import { DeletionDetails } from "./DeletionDialog";

vi.mock("next/navigation", () => ({}));

const KINDS: DeletionKind[] = ["records", "account"];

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

describe("실패 문구", () => {
  const RELOAD = "삭제하지 못했어요. 새로 고침한 뒤 다시 시도해 주세요";
  const RETRY = "삭제하지 못했어요. 다시 시도해 주세요";
  it.each([
    [404, example("deleteMyMatches", "404", "not_found"), RELOAD],
    [422, example("deleteMe", "422", "confirm_required"), RELOAD],
    [429, example("deleteMe", "429", "rate_limited"), "잠시 후 다시 시도해 주세요"],
    [500, example("deleteMe", "500", "internal_error"), RETRY],
  ])("%i", (status, body, message) => {
    expect(deletionFailureMessage(new ApiError(status, body))).toBe(message);
  });

  it("연결이 끊기거나 다른 계정으로 바뀌었을 때", () => {
    expect(deletionFailureMessage(new NetworkError())).toBe(RETRY);
    expect(deletionFailureMessage(new OtherOwnerError())).toContain("다른 계정으로 로그인되어 있어 삭제하지 않았어요");
  });
});
