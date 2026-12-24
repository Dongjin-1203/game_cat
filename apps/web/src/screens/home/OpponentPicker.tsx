"use client";

// H-01a 상대 고르기. 넓은 화면은 가운데 상자(2×2), 좁은 화면은 아래 시트(한 줄).
// 닫기(×, Esc, 바깥 누르기), Tab 가두기는 shadcn/ui Dialog(Radix)가 맡고, 여기서는 초점 규칙과 화살표 이동을 더한다.
import { XIcon } from "lucide-react";
import { type KeyboardEvent, useRef } from "react";

import { LoadError, LoadingBlock, Notice, Skeleton } from "@/components/common";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import type { Opponent, OpponentList } from "@/lib/api/types";
import type { QueryResult } from "@/lib/use-api-query";
import { cn } from "@/lib/utils";

import { nextCardIndex } from "./opponent-choice";
import { OpponentCard } from "./OpponentCard";

const CARD = "[data-opponent-card]";
const gridClass = "grid grid-cols-2 gap-4 max-md:grid-cols-1 max-md:gap-3";

function moveWithArrows(event: KeyboardEvent<HTMLDivElement>) {
  const cards = [...event.currentTarget.querySelectorAll<HTMLElement>(CARD)];
  const index = cards.indexOf(document.activeElement as HTMLElement);
  if (index < 0) return;
  const columns = cards.filter((card) => card.offsetTop === cards[0].offsetTop).length;
  const next = nextCardIndex(event.key, index, cards.length, columns);
  if (next === null) return;
  event.preventDefault();
  cards[next].focus();
}

interface OpponentPickerProps {
  open: boolean;
  onClose: () => void;
  opponents: QueryResult<OpponentList>;
  selectedId: string | null;
  onPick: (opponent: Opponent) => void;
  /** 고르고 닫혔을 때 초점을 받을 곳("한 판 시작!"). */
  focusAfterPick: () => void;
  /** 고르지 않고 닫혔을 때 초점을 받을 곳(연 단추). */
  focusAfterCancel: () => void;
}

export function OpponentPicker({ open, onClose, opponents, selectedId, onPick, focusAfterPick, focusAfterCancel }: OpponentPickerProps) {
  const contentRef = useRef<HTMLDivElement>(null);
  const picked = useRef(false);
  const { state, retry } = opponents;

  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent
        ref={contentRef}
        showCloseButton={false}
        overlayClassName="bg-foreground/60 motion-reduce:animate-none!"
        onOpenAutoFocus={(event) => {
          picked.current = false;
          const selected = contentRef.current?.querySelector<HTMLElement>(`${CARD}[aria-pressed="true"]`);
          if (!selected) return; // 목록이 없으면 첫 단추(닫기)
          event.preventDefault();
          selected.focus();
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          if (picked.current) focusAfterPick();
          else focusAfterCancel();
        }}
        className={cn(
          "flex max-h-[calc(100dvh-32px)] flex-col gap-5 rounded-2xl border-3 px-8 pt-6 pb-8 shadow-[0_6px_0_0_var(--foreground)] md:max-w-[min(668px,calc(100%-2rem))]",
          "max-md:inset-x-0 max-md:top-auto max-md:bottom-0 max-md:max-h-[85dvh] max-md:max-w-none! max-md:translate-x-0 max-md:translate-y-0 max-md:gap-3 max-md:rounded-b-none max-md:px-4 max-md:pt-2 max-md:pb-[max(16px,env(safe-area-inset-bottom))] max-md:shadow-none",
          "max-md:data-[state=closed]:slide-out-to-bottom max-md:data-[state=closed]:zoom-out-100 max-md:data-[state=open]:slide-in-from-bottom max-md:data-[state=open]:zoom-in-100",
          "motion-reduce:animate-none!",
        )}
      >
        <span className="hidden h-[5px] w-11 shrink-0 self-center rounded-full bg-foreground/35 max-md:block" aria-hidden="true" />
        <div className="flex shrink-0 items-center justify-between gap-4">
          <div className="flex flex-col gap-1 max-md:gap-0.5">
            <DialogTitle className="m-0 text-[32px] leading-[1.4] tracking-normal max-md:text-[24px]">상대 고르기</DialogTitle>
            <DialogDescription className="m-0 text-foreground max-md:text-[13px]">
              고르면 무대에 서요.<span className="max-md:hidden"> 시작은 &quot;한 판 시작!&quot;으로 해요.</span>
            </DialogDescription>
          </div>
          <DialogClose
            aria-label="닫기"
            className="grid size-11 shrink-0 cursor-pointer place-items-center rounded-full border-2 bg-card focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          >
            <XIcon className="size-6 max-md:size-5.5" strokeWidth={3} aria-hidden="true" />
          </DialogClose>
        </div>

        {/* 안쪽 여백 6px: 스크롤 틀이 포커스 링과 그림자를 자르지 않게 한다 */}
        <div className="min-h-0 overflow-y-auto overscroll-contain p-1.5">
          {state.status === "loading" && (
            <LoadingBlock>
              <div className={gridClass}>
                {[0, 1, 2, 3].map((i) => (
                  <Skeleton key={i} className="h-63 rounded-lg max-md:h-25" height={undefined} />
                ))}
              </div>
            </LoadingBlock>
          )}
          {state.status === "error" && <LoadError onRetry={retry} />}
          {state.status === "success" &&
            (state.data.items.length === 0 ? (
              <Notice title="지금 대전할 수 있는 상대가 없어요" />
            ) : (
              <div className={gridClass} role="group" aria-label="상대 목록" onKeyDown={moveWithArrows}>
                {state.data.items.map((opponent) => (
                  <OpponentCard
                    key={opponent.opponent_id}
                    opponent={opponent}
                    selected={opponent.opponent_id === selectedId}
                    onPick={() => {
                      picked.current = true;
                      onPick(opponent);
                    }}
                  />
                ))}
              </div>
            ))}
        </div>
      </DialogContent>
    </Dialog>
  );
}
