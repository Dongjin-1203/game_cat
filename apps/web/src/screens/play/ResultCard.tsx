"use client";

// R-01 경기 결과. 게임 화면 위에 어두운 막과 결과 카드를 띄운다.
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef } from "react";

import { useApp } from "@/components/app/AppProvider";
import { DifficultyBadge, Skeleton } from "@/components/common";
import { Modal } from "@/components/common/Modal";
import { PrivacyLink } from "@/components/common/PrivacyLink";
import { Button } from "@/components/ui/button";
import { isApiError, type Opponent } from "@/lib/api/types";
import { formatDelta, formatDuration, isTimeLimitForfeit } from "@/lib/format";
import { playSfx } from "@/lib/sfx";
import { useApiQuery } from "@/lib/use-api-query";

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
      <div className="flex flex-col items-stretch gap-3">
        {data ? (
          <p className="m-0 font-display text-display-3" aria-label={`최종 점수 ${data.record.user_score} 대 ${data.record.ai_score}`}>
            {data.record.user_score} : {data.record.ai_score}
          </p>
        ) : (
          <Skeleton width={120} height={40} className="mx-auto" />
        )}
        <p className="m-0 flex flex-wrap items-center justify-center gap-2 text-label-2 text-muted-foreground">
          {opponent && (
            <>
              상대 {opponent.name} <DifficultyBadge difficulty={opponent.difficulty} />
            </>
          )}
          {data && <span>경기 시간 {formatDuration(data.duration_ms)}</span>}
        </p>
        {timeLimit && <p className="m-0 text-caption-1 text-muted-foreground">기록은 패배로 남아요</p>}

        <div className="flex justify-center rounded-md bg-muted px-3 py-2 text-label-1" aria-live="polite">
          {state.status === "loading" || expired ? (
            <div role="status" aria-busy="true" className="inline-flex">
              <Skeleton width={180} height={16} />
              <span className="sr-only">결과 저장 중</span>
            </div>
          ) : state.status === "error" ? (
            <span className="inline-flex items-center gap-2 text-destructive" role="alert">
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

        <div className="flex justify-center gap-2">
          <Button data-autofocus onClick={onReplay}>
            다시 하기
          </Button>
          <Button variant="outline" onClick={() => router.push(`${href("/")}#change-opponent`)}>
            다른 상대
          </Button>
          <Button variant="outline" onClick={() => router.push(href("/"))}>
            홈
          </Button>
        </div>

        {!isMember && (
          <div className="flex flex-col gap-2 border-t pt-3 text-caption-1">
            <span>로그인하면 이 경기부터 전적과 리플레이가 저장됩니다</span>
            <Button variant="outline" className="w-full" onClick={() => openLogin()}>
              구글로 로그인
            </Button>
          </div>
        )}
        <PrivacyLink className="self-center" />
      </div>
    </Modal>
  );
}
