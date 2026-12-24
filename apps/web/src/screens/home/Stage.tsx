"use client";

// H-01 경기 무대: 코트 위에 내 고양이와 상대가 서고, 시작 단추는 화면에 이것 하나뿐이다.
// 그림 좌표는 가운데 선 기준이라 화면 폭이 달라도 코트 그림(public/art/court-*.svg)과 어긋나지 않는다.
import Image from "next/image";
import type { MouseEvent, ReactNode } from "react";

import { DifficultyBadge, NO_KEYBOARD_MESSAGE, Skeleton } from "@/components/common";
import { AiCatArt, PlayerCatArt } from "@/components/common/CatArt";
import { MatchRecordNotice } from "@/components/common/PrivacyNotice";
import { Button } from "@/components/ui/button";
import type { Opponent } from "@/lib/api/types";
import type { QueryState } from "@/lib/use-api-query";
import { cn } from "@/lib/utils";

export const START_BUTTON_ID = "start-match";
export const CHANGE_BUTTON_ID = "change-opponent";
const TAG_ID = "stage-opponent";
const NO_KEYBOARD_ID = "no-keyboard";

const focusRing = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";
const tagClass =
  "flex h-11 items-center gap-2 rounded-full border-2 bg-card px-4 text-[18px] leading-[26px] whitespace-nowrap max-lg:h-8.5 max-lg:gap-1.5 max-lg:px-2.5 max-lg:text-[14px] max-lg:leading-5";

/** 그림 두 크기(넓은 무대 1024 이상, 좁은 무대)를 화면 폭에 따라 하나만 보인다. */
function TwoSizes({ wide, narrow }: { wide: ReactNode; narrow: ReactNode }) {
  return (
    <>
      <span className="block max-lg:hidden">{wide}</span>
      <span className="hidden max-lg:block">{narrow}</span>
    </>
  );
}

export interface StageProps {
  opponents: QueryState<unknown>["status"];
  opponent: Opponent | null;
  /** 회원이면 내 고양이 이름표에 보인다. */
  nickname: string | null;
  hasKeyboard: boolean;
  privacyHref: string;
  pickerOpen: boolean;
  onOpenPicker: (opener: HTMLElement) => void;
  onStart: () => void;
}

export function Stage({ opponents, opponent, nickname, hasKeyboard, privacyHref, pickerOpen, onOpenPicker, onStart }: StageProps) {
  const openPicker = (event: MouseEvent<HTMLButtonElement>) => onOpenPicker(event.currentTarget);
  const popupProps = { "aria-haspopup": "dialog", "aria-expanded": pickerOpen, onClick: openPicker } as const;

  return (
    <section
      aria-labelledby="game-title"
      className="relative overflow-hidden border-b-3 bg-secondary bg-[url(/art/court-wide.svg)] bg-[position:center_top] bg-no-repeat pt-96 pb-[27px] max-lg:bg-[url(/art/court-narrow.svg)] max-lg:pt-[281px] max-lg:pb-[19px]"
    >
      {/* max-w-none: 화면이 좁아도 그림이 줄지 않아 코트의 그림자와 맞는다 */}
      <div className="absolute inset-x-0 top-0 mx-auto w-full max-w-content [&_img]:max-w-none" aria-hidden="true">
        <div className="absolute top-[115px] left-[calc(50%-460px)] max-lg:top-[123px] max-lg:left-[calc(50%-195.5px)]">
          <div className="origin-[50%_86%] motion-safe:animate-breathe">
            <TwoSizes wide={<PlayerCatArt size={300} alt="" />} narrow={<PlayerCatArt size={168} alt="" />} />
          </div>
        </div>
        <div className="absolute top-[139px] left-[calc(50%+185px)] max-lg:top-[136px] max-lg:left-[calc(50%+41.5px)]">
          {/* 상대는 나를 보게 좌우를 뒤집는다. 목록이 없으면 빈 실루엣만 세운다 */}
          <div
            data-testid="stage-opponent-art"
            data-opponent={opponent?.opponent_id}
            className={cn("origin-[50%_93%] -scale-x-100", opponent ? "motion-safe:animate-breathe" : "opacity-20 brightness-0")}
          >
            <TwoSizes
              wide={<AiCatArt difficulty={opponent?.difficulty ?? "easy"} name="" size={250} />}
              narrow={<AiCatArt difficulty={opponent?.difficulty ?? "easy"} name="" size={140} />}
            />
          </div>
        </div>
        <Image
          src="/art/ball.svg"
          alt=""
          width={80}
          height={80}
          // 375(23.4375rem) 미만에서는 상대 이름표가 공 아래까지 오므로 공을 이름표 위로 올린다. px로 쓰면 max-lg(rem)보다 앞에 놓여 듣지 않는다
          className="absolute top-6 left-[calc(50%-40px)] max-lg:top-5 max-lg:left-[calc(50%-23.5px)] max-lg:size-11.5 max-[23.4375rem]:top-1"
        />
      </div>

      <div className="absolute inset-x-0 top-0 mx-auto w-full max-w-content">
        <h1 id="game-title" className="absolute top-6 left-10 m-0 text-[28px] leading-[1.45] max-lg:top-3.5 max-lg:left-6 max-md:left-3 max-lg:text-[20px]">
          Volley Cat
        </h1>
        {nickname && (
          <p
            title={nickname}
            // 좁은 무대: 고양이 가운데에 두되 왼쪽 여백 12보다 밖으로 나가지 않는다
            className={cn(
              tagClass,
              "absolute top-[104px] left-[calc(50%-310px)] m-0 -translate-x-1/2",
              "max-lg:top-[108px] max-lg:left-[calc(50%-111.5px)] max-lg:max-w-32 max-lg:translate-x-[max(-50%,calc(123.5px-50vw))]",
            )}
          >
            <span className="sr-only">내 고양이 </span>
            <span className="truncate font-display">{nickname}</span>
          </p>
        )}
        {/* 이름표와 단추는 상대 고양이 귀와 8px 이상 띄운다. 좁은 무대는 오른쪽 여백 12에 맞춘다 */}
        <button
          type="button"
          id={TAG_ID}
          {...popupProps}
          className={cn(
            tagClass,
            focusRing,
            "absolute top-[54px] left-[calc(50%+310px)] -translate-x-1/2 cursor-pointer",
            "max-lg:right-[max(12px,calc(50%-175.5px))] max-lg:left-auto max-lg:translate-x-0",
            // 좁은 무대: 보이는 높이 34, 누르는 높이 44(위로 10)
            "max-lg:before:absolute max-lg:before:inset-x-0 max-lg:before:-top-3 max-lg:before:-bottom-0.5",
          )}
        >
          {opponent ? (
            <>
              <span className="sr-only">지금 상대 </span>
              <span className="font-display">{opponent.name}</span>
              <DifficultyBadge difficulty={opponent.difficulty} />
            </>
          ) : opponents === "loading" ? (
            <>
              <span className="sr-only">상대 불러오는 중</span>
              <Skeleton width={110} height={16} />
            </>
          ) : opponents === "error" ? (
            <span className="font-display">불러오지 못했어요</span>
          ) : (
            <span className="font-display">상대가 없어요</span>
          )}
        </button>
        <button
          type="button"
          id={CHANGE_BUTTON_ID}
          {...popupProps}
          className={cn(
            focusRing,
            "absolute top-[108px] left-[calc(50%+266px)] flex h-[43px] cursor-pointer items-center gap-1 rounded-full border-2 bg-card px-4 text-body-1 font-bold whitespace-nowrap",
            "max-lg:top-24 max-lg:right-[max(12px,calc(50%-175.5px))] max-lg:left-auto max-lg:h-11 max-lg:px-3.5 max-lg:text-[14px]",
          )}
        >
          상대 바꾸기
          <span aria-hidden="true" className="text-[0.7em]">
            ▾
          </span>
        </button>
      </div>

      <div className="relative flex flex-col items-center gap-3 px-5 text-center max-lg:gap-2.5">
        <p className="m-0 text-body-1 font-bold max-lg:text-[15px]">15점 먼저 내면 이겨요</p>
        {!hasKeyboard && (
          <p id={NO_KEYBOARD_ID} role="note" className="m-0 text-label-1 font-bold max-lg:my-2">
            {NO_KEYBOARD_MESSAGE}
          </p>
        )}
        <Button
          id={START_BUTTON_ID}
          onClick={onStart}
          aria-disabled={!hasKeyboard || !opponent || undefined}
          aria-describedby={hasKeyboard ? TAG_ID : NO_KEYBOARD_ID}
          className="h-18 w-[300px] font-display text-[30px] font-normal tracking-normal motion-safe:hover:not-aria-disabled:animate-hop max-lg:h-16 max-lg:w-full max-lg:max-w-[335px] max-lg:text-[26px]"
        >
          한 판 시작!
        </Button>
        <p className="m-0 text-[14px] leading-[22px] break-keep max-lg:max-w-[302px] max-lg:text-[13px] max-lg:leading-5">
          <MatchRecordNotice href={privacyHref} />
        </p>
      </div>
    </section>
  );
}
