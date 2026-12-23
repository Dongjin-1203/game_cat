"use client";

// R-01 경기 결과. 게임 화면 위에 어두운 막과 결과 카드를 띄운다.
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef } from "react";

import { useApp } from "@/components/app/AppProvider";
import { DifficultyBadge, Skeleton } from "@/components/common";
import { Button } from "@/components/ui/Button";
import { Modal } from "@/components/ui/Modal";
import { isApiError, type Opponent } from "@/lib/api/types";
import { formatDelta, formatDuration, isTimeLimitForfeit } from "@/lib/format";
import { playSfx } from "@/lib/sfx";
import { useApiQuery } from "@/lib/use-api-query";

import play from "./play.module.css";

export const TIME_LIMIT_TITLE = "30분이 지나 경기가 끝났어요";
export const SAVE_FAILED_MESSAGE = "기록을 저장하지 못했어요";

export function ResultCard({ opponent, onReplay }: { opponent: Opponent | null; onReplay: () => void }) {
  const { client, isMember, href, openLogin, handleAuthError } = useApp();
  const router = useRouter();
  const loadResult = useCallback(() => client.submitMatchResult(), [client]);
  const result = useApiQuery(loadResult);
  const state = result.state;
  const expired = state.status === "error" && isApiError(state.error, "UNAUTHORIZED");

  // 경기 중 로그인 만료: 결과 카드를 보인 뒤 그 위에 L-01을 연다. 다시 로그인하면 저장을 자동으로 다시 한다.
  useEffect(() => {
    if (state.status === "error") handleAuthError(state.error);
  }, [handleAuthError, state]);

  const data = state.status === "success" ? state.data : null;
  const timeLimit = data ? isTimeLimitForfeit(data.status, data.duration_ms) : false;
  const title = !data ? "경기 끝" : timeLimit ? TIME_LIMIT_TITLE : data.result === "win" ? "승리!" : "패배";

  const played = useRef<string | null>(null);
  useEffect(() => {
    if (!data || played.current === data.match_id) return;
    played.current = data.match_id;
    playSfx(data.result === "win" ? "win" : "lose");
  }, [data]);

  return (
    <Modal open align="center" title={title}>
      <div className={play.result}>
        {data ? (
          <p className={play.finalScore} aria-label={`최종 점수 ${data.record.user_score} 대 ${data.record.ai_score}`}>
            {data.record.user_score} : {data.record.ai_score}
          </p>
        ) : (
          <Skeleton width={120} height={40} style={{ margin: "0 auto" }} />
        )}
        <p className={play.meta}>
          {opponent && (
            <>
              상대 {opponent.name} <DifficultyBadge difficulty={opponent.difficulty} />
            </>
          )}
          {data && <span>경기 시간 {formatDuration(data.duration_ms)}</span>}
        </p>
        {timeLimit && <p className={play.caption}>기록은 패배로 남아요</p>}

        <div className={play.eloBox} aria-live="polite">
          {state.status === "loading" || expired ? (
            <span role="status" aria-busy="true" className={play.saving}>
              <Skeleton width={180} height={16} />
              <span className={play.srOnly}>결과 저장 중</span>
            </span>
          ) : state.status === "error" ? (
            <span className={play.saveError} role="alert">
              {SAVE_FAILED_MESSAGE}
              <Button size="sm" variant="outline" onClick={result.retry}>
                다시 시도
              </Button>
            </span>
          ) : isMember && data?.elo ? (
            <span>
              내 Elo {data.elo.before} → {data.elo.after} ({formatDelta(data.elo.delta)})
            </span>
          ) : isMember ? (
            <span>Elo 측정 전 상대라 Elo가 바뀌지 않았어요</span>
          ) : (
            <span>게스트 경기는 전적과 Elo에 반영되지 않습니다</span>
          )}
        </div>

        <div className={play.resultActions}>
          <Button data-autofocus onClick={onReplay}>
            다시 하기
          </Button>
          <Button variant="outline" onClick={() => router.push(`${href("/")}#opponents-title`)}>
            다른 상대
          </Button>
          <Button variant="outline" onClick={() => router.push(href("/"))}>
            홈
          </Button>
        </div>

        {!isMember && (
          <div className={play.signup}>
            <span>로그인하면 이 경기부터 전적과 리플레이가 저장됩니다</span>
            <Button variant="outline" className={play.full} onClick={() => openLogin()}>
              구글로 로그인
            </Button>
          </div>
        )}
      </div>
    </Modal>
  );
}
