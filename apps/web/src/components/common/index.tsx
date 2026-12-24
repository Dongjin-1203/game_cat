"use client";

// 화면 공통 조각. README 공통 상태(불러오는 중, 불러오기 실패, 키보드가 없는 기기)와 배지. shadcn/ui 컴포넌트 위에 만든다.
import type { CSSProperties, ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton as UiSkeleton } from "@/components/ui/skeleton";
import type { Difficulty } from "@/lib/api/types";
import { DIFFICULTY_LABEL, type OutcomeBadge } from "@/lib/format";
import { cn } from "@/lib/utils";

const OUTCOME_LABEL: Record<OutcomeBadge, string> = { win: "승", loss: "패", forfeit: "포기" };

export function DifficultyBadge({ difficulty }: { difficulty: Difficulty }) {
  return <Badge variant={difficulty}>{DIFFICULTY_LABEL[difficulty]}</Badge>;
}

export function MeBadge() {
  return <Badge variant="me">나</Badge>;
}

export function GuestBadge() {
  return <Badge variant="muted">게스트</Badge>;
}

export function OutcomeBadgeView({ outcome }: { outcome: OutcomeBadge }) {
  return <Badge variant={outcome}>{OUTCOME_LABEL[outcome]}</Badge>;
}

/** 스켈레톤. 크기는 width·height로 준다(숫자는 px). */
export function Skeleton({ width = "100%", height = 16, className, style }: { width?: number | string; height?: number | string; className?: string; style?: CSSProperties }) {
  return <UiSkeleton className={className} style={{ width, height, ...style }} aria-hidden="true" />;
}

/** 불러오는 중: 스켈레톤 묶음. 화면 읽기 프로그램에는 "불러오는 중"을 알린다. */
export function LoadingBlock({ children }: { children: ReactNode }) {
  return (
    <div role="status" aria-busy="true">
      <span className="sr-only">불러오는 중</span>
      {children}
    </div>
  );
}

const noticeClass = "flex flex-col items-center gap-3 px-6 py-10 text-center text-body-2 text-muted-foreground";
const noticeTitleClass = "m-0 text-headline-1 text-foreground";

/** 불러오기 실패: "불러오지 못했어요" + "다시 시도". */
export function LoadError({ onRetry, message = "불러오지 못했어요" }: { onRetry: () => void; message?: string }) {
  return (
    <div className={noticeClass} role="alert">
      <p className={noticeTitleClass}>{message}</p>
      <Button variant="outline" onClick={onRetry}>
        다시 시도
      </Button>
    </div>
  );
}

/** 목록 아래 "더 보기". 실패하면 받은 목록은 두고 이 자리에서 다시 시도한다. */
export function MoreButton({ more }: { more: { hasMore: boolean; status: "idle" | "loading" | "error"; load: () => void } }) {
  if (!more.hasMore) return null;
  const failed = more.status === "error";
  return (
    <span className="flex items-center gap-2 text-label-1">
      {failed && <span role="alert">불러오지 못했어요</span>}
      <Button variant="outline" size="sm" onClick={more.load} loading={more.status === "loading"}>
        {failed ? "다시 시도" : "더 보기"}
      </Button>
    </span>
  );
}

export function Notice({ title, children, action }: { title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className={noticeClass}>
      <p className={noticeTitleClass}>{title}</p>
      {children}
      {action}
    </div>
  );
}

export function InlineNotice({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3 rounded-lg bg-muted px-4 py-3 text-label-1">
      <span>{children}</span>
      {action}
    </div>
  );
}

/** 전체·승·패 같은 필터 칩 묶음. 누른 칩은 진한 바탕이다. */
export function FilterChips<Value extends string>({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: { value: Value; label: string }[];
  value: Value;
  onChange: (value: Value) => void;
}) {
  return (
    <div className="inline-flex gap-1.5" role="group" aria-label={label}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          aria-pressed={value === option.value}
          onClick={() => onChange(option.value)}
          className={cn(
            "cursor-pointer rounded-full border-2 bg-card px-3 py-1 text-label-2 text-foreground",
            "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
            "aria-pressed:bg-foreground aria-pressed:text-card",
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export const NO_KEYBOARD_MESSAGE = "게임은 키보드가 있는 컴퓨터에서 할 수 있어요";
