// 화면 표시 형식. 시각은 UTC로 받고 한국 시간으로 보인다(openapi.yaml 공통 규칙).
import type { Difficulty } from "./api/types";

const TIME_ZONE = "Asia/Seoul";

/** "12월 23일 14:02" */
export function formatDateTime(iso: string): string {
  const parts = new Intl.DateTimeFormat("ko-KR", {
    timeZone: TIME_ZONE,
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso));
  const get = (type: Intl.DateTimeFormatPartTypes) => parts.find((p) => p.type === type)?.value ?? "";
  return `${get("month")}월 ${get("day")}일 ${get("hour")}:${get("minute")}`;
}

/** "12월 17일" */
export function formatDate(iso: string): string {
  const parts = new Intl.DateTimeFormat("ko-KR", {
    timeZone: TIME_ZONE,
    month: "numeric",
    day: "numeric",
  }).formatToParts(new Date(iso));
  const get = (type: Intl.DateTimeFormatPartTypes) => parts.find((p) => p.type === type)?.value ?? "";
  return `${get("month")}월 ${get("day")}일`;
}

/** 길이(ms)를 "3:00", "30:00", "1:02:03"으로. 값이 없으면 "—". */
export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  const total = Math.floor(ms / 1000);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const ss = String(s).padStart(2, "0");
  return h > 0 ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`;
}

/** 길이(ms)를 "3분 12초"로(Figma LB-01 내 순위 카드). 초는 두 자리, 1시간 이상이면 "1시간 02분 05초". 값이 없으면 "—". */
export function formatDurationKo(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  const total = Math.floor(ms / 1000);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const ss = String(total % 60).padStart(2, "0");
  return h > 0 ? `${h}시간 ${String(m).padStart(2, "0")}분 ${ss}초` : `${m}분 ${ss}초`;
}

/** 0~1 비율을 "58%"로. 값이 없으면 "—". */
export function formatRate(rate: number | null | undefined): string {
  if (rate === null || rate === undefined) return "—";
  return `${Math.round(rate * 100)}%`;
}

/** Elo 증감 "+16", "-25", "0". 값이 없으면 "—". */
export function formatDelta(delta: number | null | undefined): string {
  if (delta === null || delta === undefined) return "—";
  return delta > 0 ? `+${delta}` : String(delta);
}

export const DIFFICULTY_LABEL: Record<Difficulty, string> = {
  easy: "초급 AI",
  normal: "중급 AI",
  hard: "고급 AI",
  champion: "최강 AI",
};

/** 30분(108,000틱) 상한 경기: 플레이 시간 30분. */
export const TIME_LIMIT_MS = 30 * 60 * 1000;

/**
 * 30분 상한으로 서버가 forfeit으로 끝낸 경기인지(R-01 "30분이 지나 경기가 끝났어요").
 * 플레이 시간은 리플레이 프레임 기준이다(결과 응답은 duration_ms, 목록은 record.survived_ms).
 */
export function isTimeLimitForfeit(status: "completed" | "forfeit", playedMs: number | null): boolean {
  return status === "forfeit" && playedMs !== null && playedMs >= TIME_LIMIT_MS;
}

/** 결과 배지: win → 승, loss + completed → 패, loss + forfeit → 포기(front-requests status 정의). */
export type OutcomeBadge = "win" | "loss" | "forfeit";
/** 결과 문구. 전적(S-01)과 리플레이(V-01)가 같이 쓴다. */
export const OUTCOME_LABEL: Record<OutcomeBadge, string> = { win: "승", loss: "패", forfeit: "포기" };
/** 30분 상한으로 끝난 경기의 결과 옆에 붙는 말 */
export const TIME_LIMIT_NOTE = "30분 종료";
export function outcomeBadge(result: "win" | "loss", status: "completed" | "forfeit"): OutcomeBadge {
  if (result === "win") return "win";
  return status === "forfeit" ? "forfeit" : "loss";
}
