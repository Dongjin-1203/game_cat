// 무대에 세울 상대와 팝업 카드의 화살표 이동 규칙.
import type { Opponent } from "@/lib/api/types";

/** 기억한 상대가 목록에 있으면 그 상대, 없으면 가장 쉬운 상대(목록은 난이도 순). */
export function stageOpponent(list: Opponent[], rememberedId: string | null): Opponent | null {
  return list.find((o) => o.opponent_id === rememberedId) ?? list[0] ?? null;
}

/** 화살표를 눌렀을 때 옮겨 갈 카드 번호. 화살표가 아니면 null, 끝이면 제자리다. */
export function nextCardIndex(key: string, index: number, count: number, columns: number): number | null {
  const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -columns, ArrowDown: columns }[key];
  if (step === undefined) return null;
  const next = index + step;
  return next >= 0 && next < count ? next : index;
}
