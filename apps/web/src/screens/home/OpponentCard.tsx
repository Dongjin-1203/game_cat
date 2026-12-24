// H-01a 상대 카드. 넓은 화면은 세로형, 좁은 화면(시트)은 가로형이다. 누르면 고른다(대전 시작 아님).
import { AiCatArt } from "@/components/common/CatArt";
import { DifficultyBadge } from "@/components/common";
import type { Opponent } from "@/lib/api/types";
import { cn } from "@/lib/utils";

export function OpponentCard({ opponent, selected, onPick }: { opponent: Opponent; selected: boolean; onPick: () => void }) {
  return (
    <button
      type="button"
      data-opponent-card
      aria-pressed={selected}
      onClick={onPick}
      className={cn(
        "group relative flex cursor-pointer flex-col rounded-lg border-2 bg-card text-left text-card-foreground",
        "max-md:flex-row max-md:items-center max-md:gap-2.5 max-md:py-2 max-md:pr-2 max-md:pl-1.5",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        selected ? "border-primary" : "shadow-sm max-md:shadow-[0_3px_0_0_var(--foreground)]",
      )}
    >
      <span
        className={cn(
          "grid h-35 w-full shrink-0 place-items-center overflow-hidden rounded-t-[10px] max-md:size-20 max-md:rounded-lg",
          selected ? "bg-secondary" : "bg-muted",
        )}
      >
        <span className="contents max-md:hidden">
          <AiCatArt difficulty={opponent.difficulty} name="" size={132} />
        </span>
        <span className="hidden max-md:contents">
          <AiCatArt difficulty={opponent.difficulty} name="" size={78} />
        </span>
      </span>
      <span className="flex min-w-0 flex-col gap-1.5 px-4 py-3.5 max-md:flex-1 max-md:gap-1 max-md:p-0">
        <span className="flex flex-wrap items-center gap-2">
          <span className="font-display text-[18px] leading-[26px]">{opponent.name}</span>
          <DifficultyBadge difficulty={opponent.difficulty} />
        </span>
        <span className="text-[13px] leading-5 break-keep text-muted-foreground">{opponent.tagline}</span>
        <span className="text-body-2 font-bold">{opponent.elo === null ? "Elo 배포 때 측정" : `Elo ${opponent.elo}`}</span>
      </span>
      {selected && (
        <>
          {/* 넓은 화면은 그림 왼쪽 위, 좁은 화면은 고양이를 가리지 않게 카드 오른쪽 아래에 둔다 */}
          <span className="absolute top-0 left-0 rounded-tl-lg rounded-br-lg bg-primary pt-2 pr-3 pb-1.5 pl-4 text-label-2 font-bold text-primary-foreground max-md:top-auto max-md:right-0 max-md:bottom-0 max-md:left-auto max-md:rounded-none max-md:rounded-tl-lg max-md:rounded-br-lg max-md:pt-1 max-md:pr-3 max-md:pb-2 max-md:pl-2.5 max-md:text-caption-1">
            선택됨
          </span>
          {/* 선택 선 5px. 자리를 차지하지 않아 어떤 상대를 골라도 카드 높이와 위치가 같다 */}
          <span className="pointer-events-none absolute -inset-0.5 rounded-lg border-5 border-primary" aria-hidden="true" />
        </>
      )}
    </button>
  );
}
