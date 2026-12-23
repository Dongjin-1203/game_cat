// 게임 화면 자리 표시. 코트·네트·고양이·공은 게임 코어(#29)가 붙으면 Canvas로 그린다.
// 그때 그림은 코어 히트박스(몸통 원 하나)에 맞춘다. 지금은 자리 표시 도형만 둔다.
import { cn } from "@/lib/utils";

const catClass =
  "absolute bottom-[28%] grid h-26 w-21 place-items-center rounded-t-lg border-2 border-dashed bg-card text-caption-1";

export function CourtPlaceholder({ note }: { note: string }) {
  return (
    <div className="relative min-h-105 flex-1 overflow-hidden" role="img" aria-label="게임 코트 자리 표시">
      <span className="absolute top-3 left-6 text-caption-1 text-muted-foreground">{note}</span>
      <span className="absolute top-[22%] left-[44%] size-9 rounded-full border-2 bg-accent" />
      <span className="absolute bottom-[28%] left-1/2 h-[30%] w-2 -translate-x-1/2 rounded-xs bg-foreground" />
      <span className={cn(catClass, "left-[22%]")}>나 고양이</span>
      <span className={cn(catClass, "right-[22%]")}>AI 고양이</span>
      <span className="absolute inset-x-0 bottom-0 h-[28%] border-t-2 bg-court-floor" />
    </div>
  );
}

/** 게임·리플레이 화면 틀: 하늘색 전체 화면. */
export const screenClass = "flex min-h-screen flex-col bg-court-sky";

/** 점수판: 흰 카드 위 큰 점수. */
export const scoreboardClass =
  "flex items-baseline gap-3 rounded-lg border-2 bg-card px-5 py-2 text-caption-1 text-muted-foreground shadow-sm [&_strong]:font-display [&_strong]:text-title-2 [&_strong]:text-foreground";
