"use client";

// G-01 게임 / G-02 일시정지 / R-01 경기 결과. 경기 진행은 use-match.ts가 맡는다.
// 가데이터 모드에서는 주소에 ended=1(R-01, 예시 선택은 variant=member_time_limit_forfeit 등)이나 paused=1(G-02)을 붙인다.
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import { DifficultyBadge, MeBadge, NO_KEYBOARD_MESSAGE } from "@/components/common";
import { Modal } from "@/components/common/Modal";
import { PrivacyLink } from "@/components/common/PrivacyLink";
import { Button } from "@/components/ui/button";
import { getLastOpponent, setLastOpponent } from "@/lib/last-opponent";

import { Court, type CourtHandle, scoreboardClass, screenClass } from "./Court";
import { ResultCard } from "./ResultCard";
import { useMatch } from "./use-match";

const KEY_GUIDE = ["← → 이동", "↑ 점프", "Space 스파이크(공중)·다이브(땅)", "방향키+Space 스파이크 각도", "Esc 일시정지"];

const noticeClass =
  "absolute top-1/3 left-1/2 m-0 flex -translate-x-1/2 -translate-y-1/2 flex-col items-center gap-3 rounded-lg border-2 bg-card px-6 py-4 text-headline-1 shadow-sm";

export function PlayScreen() {
  const { hasKeyboard, href } = useApp();
  const router = useRouter();
  const opponentParam = useSearchParams().get("opponent");
  // 경기 중에 바뀌지 않게 처음 값으로 고정한다.
  const [remembered] = useState(() => (typeof window === "undefined" ? null : getLastOpponent()));
  const court = useRef<CourtHandle>(null);
  const { phase, failure, opponent, score, owner, finished, pause, resume, restart, forfeit } = useMatch(
    opponentParam ?? remembered,
    court,
    hasKeyboard,
  );
  const [confirmRestart, setConfirmRestart] = useState(false);

  useEffect(() => {
    if (opponent) setLastOpponent(opponent.opponent_id);
  }, [opponent]);

  const startOver = () => {
    setConfirmRestart(false);
    forfeit();
    restart();
  };

  if (!hasKeyboard) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-4 p-6 text-center text-heading-2">
        <p>{NO_KEYBOARD_MESSAGE}</p>
        <Button onClick={() => router.push(href("/"))}>홈으로</Button>
      </div>
    );
  }

  return (
    <div className={screenClass}>
      {/* 좁은 창(640 미만)에서는 점수판을 둘째 줄 가운데로 내리고, 오른쪽 묶음은 줄을 넘겨 쌓는다(#116). 글자는 꺾지 않는다. */}
      <header className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-2 px-4 py-3 whitespace-nowrap sm:grid-cols-[1fr_auto_1fr] sm:px-6">
        <div className="flex items-center gap-2 text-label-1">
          <MeBadge />
          <span>왼쪽 진영</span>
        </div>
        <div
          className={`${scoreboardClass} order-last col-span-2 justify-self-center sm:order-none sm:col-span-1`}
          aria-label={`점수 ${score.user} 대 ${score.ai}`}
        >
          <strong>
            {score.user} : {score.ai}
          </strong>
          <span>15점 선승</span>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-x-2 gap-y-1 text-label-1">
          {opponent && (
            <>
              <span>{opponent.name}</span>
              <DifficultyBadge difficulty={opponent.difficulty} />
            </>
          )}
          <Button size="sm" variant="outline" onClick={pause}>
            일시정지 (Esc)
          </Button>
        </div>
      </header>

      <Court ref={court} difficulty={opponent?.difficulty ?? "easy"}>
        {phase === "preparing" && (
          <p role="status" className={noticeClass}>
            불러오는 중
          </p>
        )}
        {failure && (
          <div role="alert" className={noticeClass}>
            <p className="m-0">{failure}</p>
            <div className="flex gap-2">
              <Button onClick={restart}>다시 시도</Button>
              <Button variant="outline" onClick={() => router.push(href("/"))}>
                홈으로
              </Button>
            </div>
          </div>
        )}
      </Court>

      <footer className="mx-auto mb-4 flex flex-wrap justify-center gap-4 rounded-full border-2 bg-card px-5 py-2 text-caption-1" aria-label="조작 키">
        {KEY_GUIDE.map((k) => (
          <span key={k}>{k}</span>
        ))}
      </footer>

      <Modal
        open={phase === "paused" && !confirmRestart}
        onClose={resume}
        hideClose
        align="center"
        title="일시정지"
        description={`${score.user} : ${score.ai} · ${opponent?.name ?? ""}`}
      >
        <div className="flex flex-col gap-2">
          <Button data-autofocus onClick={resume}>
            계속하기
          </Button>
          <Button variant="outline" onClick={() => (owner === "member" ? setConfirmRestart(true) : startOver())}>
            처음부터 다시
          </Button>
          <Button
            variant="outline"
            onClick={() => {
              forfeit();
              router.push(href("/"));
            }}
          >
            경기 포기하고 홈으로
          </Button>
          <p className="m-0 text-caption-1 text-muted-foreground">포기하면 패배로 기록됩니다(회원)</p>
          <PrivacyLink className="self-center" />
        </div>
      </Modal>

      <Modal
        open={confirmRestart}
        onClose={() => setConfirmRestart(false)}
        align="center"
        title="처음부터 다시 할까요?"
        description="지금 경기는 포기로 기록돼요"
        footer={
          <>
            <Button variant="outline" onClick={() => setConfirmRestart(false)}>
              취소
            </Button>
            <Button data-autofocus variant="destructive" onClick={startOver}>
              포기하고 다시 시작
            </Button>
          </>
        }
      />

      {finished && <ResultCard opponent={opponent} finished={finished} onReplay={restart} />}
    </div>
  );
}
