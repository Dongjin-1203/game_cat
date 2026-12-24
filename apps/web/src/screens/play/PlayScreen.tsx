"use client";

// G-01 게임 / G-02 일시정지 / R-01 경기 결과.
// 게임 코어 실행(Canvas, AI 추론, 경기 시작·결과 저장 흐름)은 #29 머지 뒤에 붙인다. 지금은 자리 표시다.
// 가데이터로 R-01을 보려면 주소에 ended=1을 붙인다(예시 선택: variant=member_time_limit_forfeit 등). G-02는 paused=1.
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import { AlgorithmBadge, DifficultyBadge, MeBadge, NO_KEYBOARD_MESSAGE } from "@/components/common";
import { Modal } from "@/components/common/Modal";
import { PrivacyLink } from "@/components/common/PrivacyLink";
import { Button } from "@/components/ui/button";
import { getLastOpponent, setLastOpponent } from "@/lib/last-opponent";
import { useApiQuery } from "@/lib/use-api-query";

import { CourtPlaceholder, scoreboardClass, screenClass } from "./Court";
import { ResultCard } from "./ResultCard";

const KEY_GUIDE = ["← → 이동", "↑ 점프", "Space 스파이크(공중)·다이브(땅)", "방향키+Space 스파이크 각도", "Esc 일시정지"];

export function PlayScreen() {
  const { client, hasKeyboard, href, isMember, updateQuery } = useApp();
  const router = useRouter();
  const searchParams = useSearchParams();
  const ended = searchParams.get("ended") === "1";
  const opponentParam = searchParams.get("opponent");
  const loadOpponents = useCallback(() => client.listOpponents(), [client]);
  const opponents = useApiQuery(loadOpponents);
  const list = opponents.state.status === "success" ? opponents.state.data.items : [];
  const wanted = opponentParam ?? (typeof window === "undefined" ? null : getLastOpponent());
  const opponent = list.find((o) => o.opponent_id === wanted) ?? list[0] ?? null;

  // paused=1: G-02가 열린 상태로 시작(가데이터 검수·캡처용)
  const [paused, setPaused] = useState(searchParams.get("paused") === "1");
  const [confirmRestart, setConfirmRestart] = useState(false);
  // 점수는 게임 코어가 준다(#29). 코어 전에는 0 : 0.
  const score = { user: 0, ai: 0 };

  useEffect(() => {
    if (opponent) setLastOpponent(opponent.opponent_id);
  }, [opponent]);

  // Esc로 일시정지, 탭 전환·창 포커스 잃음이면 자동 일시정지. 방향키·Space는 페이지 스크롤을 막는다.
  useEffect(() => {
    if (!hasKeyboard || ended) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !paused) setPaused(true);
      if (!paused && [" ", "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) {
        event.preventDefault();
      }
    };
    const onHide = () => setPaused(true);
    const onVisibility = () => document.visibilityState === "hidden" && setPaused(true);
    window.addEventListener("keydown", onKey);
    window.addEventListener("blur", onHide);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("blur", onHide);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [ended, hasKeyboard, paused]);

  const restart = () => {
    // 새 경기: 결과 화면을 닫고 같은 상대로 다시 시작한다(코어 연결 뒤 경기 시작 API를 부른다).
    setConfirmRestart(false);
    setPaused(false);
    updateQuery({ ended: null });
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
      <header className="grid grid-cols-[1fr_auto_1fr] items-center gap-4 px-6 py-3">
        <div className="flex items-center gap-2 text-label-1">
          <MeBadge />
          <span>왼쪽 진영</span>
        </div>
        <div className={scoreboardClass} aria-label={`점수 ${score.user} 대 ${score.ai}`}>
          <strong>
            {score.user} : {score.ai}
          </strong>
          <span>15점 선승</span>
        </div>
        <div className="flex items-center justify-end gap-2 text-label-1">
          {opponent && (
            <>
              <span>{opponent.name}</span>
              <DifficultyBadge difficulty={opponent.difficulty} />
              <AlgorithmBadge algorithm={opponent.algorithm} />
            </>
          )}
          <Button size="sm" variant="outline" onClick={() => setPaused(true)}>
            일시정지 (Esc)
          </Button>
        </div>
      </header>

      <CourtPlaceholder note="게임 화면 자리 표시 · 게임 코어 연결 전(#29)" />

      <footer className="mx-auto mb-4 flex flex-wrap justify-center gap-4 rounded-full border-2 bg-card px-5 py-2 text-caption-1" aria-label="조작 키">
        {KEY_GUIDE.map((k) => (
          <span key={k}>{k}</span>
        ))}
      </footer>

      <Modal
        open={paused && !confirmRestart && !ended}
        onClose={() => setPaused(false)}
        hideClose
        align="center"
        title="일시정지"
        description={`${score.user} : ${score.ai} · ${opponent?.name ?? ""}`}
      >
        <div className="flex flex-col gap-2">
          <Button data-autofocus onClick={() => setPaused(false)}>
            계속하기
          </Button>
          <Button variant="outline" onClick={() => (isMember ? setConfirmRestart(true) : restart())}>
            처음부터 다시
          </Button>
          <Button variant="outline" onClick={() => router.push(href("/"))}>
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
            <Button data-autofocus variant="destructive" onClick={restart}>
              포기하고 다시 시작
            </Button>
          </>
        }
      />

      {ended && <ResultCard opponent={opponent} onReplay={restart} />}
    </div>
  );
}
