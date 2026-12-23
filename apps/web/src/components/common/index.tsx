"use client";

// 화면 공통 조각. README 공통 상태(불러오는 중, 불러오기 실패, 키보드가 없는 기기)와 배지.
import type { CSSProperties, ReactNode } from "react";

import { Button } from "@/components/ui/Button";
import type { Algorithm, Difficulty } from "@/lib/api/types";
import { DIFFICULTY_LABEL, type OutcomeBadge } from "@/lib/format";

import styles from "./common.module.css";

const OUTCOME_LABEL: Record<OutcomeBadge, string> = { win: "승", loss: "패", forfeit: "포기" };

export function DifficultyBadge({ difficulty }: { difficulty: Difficulty }) {
  return <span className={`${styles.badge} ${styles[difficulty]}`}>{DIFFICULTY_LABEL[difficulty]}</span>;
}

export function AlgorithmBadge({ algorithm }: { algorithm: Algorithm }) {
  return <span className={`${styles.badge} ${styles.algorithm}`}>{algorithm.toUpperCase()}</span>;
}

export function AiBadge() {
  return <span className={`${styles.badge} ${styles.ai}`}>AI</span>;
}

export function MeBadge() {
  return <span className={`${styles.badge} ${styles.me}`}>나</span>;
}

export function GuestBadge() {
  return <span className={`${styles.badge} ${styles.guest}`}>게스트</span>;
}

export function OutcomeBadgeView({ outcome }: { outcome: OutcomeBadge }) {
  return <span className={`${styles.badge} ${styles[outcome]}`}>{OUTCOME_LABEL[outcome]}</span>;
}

export function Skeleton({ width = "100%", height = 16, style }: { width?: number | string; height?: number | string; style?: CSSProperties }) {
  return <span className={styles.skeleton} style={{ width, height, ...style }} aria-hidden="true" />;
}

/** 불러오는 중: 스켈레톤 묶음. 화면 읽기 프로그램에는 "불러오는 중"을 알린다. */
export function LoadingBlock({ children }: { children: ReactNode }) {
  return (
    <div role="status" aria-busy="true">
      <span className={styles.srOnly}>불러오는 중</span>
      {children}
    </div>
  );
}

/** 불러오기 실패: "불러오지 못했어요" + "다시 시도". */
export function LoadError({ onRetry, message = "불러오지 못했어요" }: { onRetry: () => void; message?: string }) {
  return (
    <div className={styles.notice} role="alert">
      <p className={styles.noticeTitle}>{message}</p>
      <Button variant="outline" onClick={onRetry}>
        다시 시도
      </Button>
    </div>
  );
}

export function Notice({ title, children, action }: { title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className={styles.notice}>
      <p className={styles.noticeTitle}>{title}</p>
      {children}
      {action}
    </div>
  );
}

export function InlineNotice({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className={styles.inlineNotice}>
      <span>{children}</span>
      {action}
    </div>
  );
}

export const NO_KEYBOARD_MESSAGE = "게임은 키보드가 있는 컴퓨터에서 할 수 있어요";

/** 캐릭터·그림 자리 표시. 오리지널 에셋은 오너 승인 뒤 `characterKey`로 고른다. */
export function PlaceholderArt({
  label,
  characterKey,
  style,
}: {
  label: string;
  characterKey?: string;
  style?: CSSProperties;
}) {
  return (
    <div className={styles.placeholderArt} style={style} data-character={characterKey} role="img" aria-label={label}>
      {label}
    </div>
  );
}
