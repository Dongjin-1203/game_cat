"use client";

// R-01 경기 결과. 게임 화면 위에 어두운 막과 결과 카드를 띄운다.
import { useRouter } from "next/navigation";
import { type ReactNode, useEffect, useSyncExternalStore } from "react";

import { useApp } from "@/components/app/AppProvider";
import { useExpiredLogin } from "@/components/app/use-member-query";
import { DifficultyBadge, Skeleton } from "@/components/common";
import { Modal } from "@/components/common/Modal";
import { PrivacyLink } from "@/components/common/PrivacyLink";
import { Button } from "@/components/ui/button";
import type { LocalOutcome } from "@/game/match";
import { failureMessage, OUTDATED_MESSAGE } from "@/lib/api/failure";
import type { MatchResult, Opponent } from "@/lib/api/types";
import { formatDelta, formatDuration, isTimeLimitForfeit } from "@/lib/format";
import { playSfx } from "@/lib/sfx";

import type { FinishedMatch } from "./use-match";

export const TIME_LIMIT_TITLE = "30분이 지나 경기가 끝났어요";
export const SAVE_FAILED_MESSAGE = "기록을 저장하지 못했어요";
export const SAVE_LATER_MESSAGE = "다음 로그인 때 기록이 저장돼요";

/** 이긴 판에서 Elo가 내려갔을 때의 이유(#111). 유저 Elo는 랠리 단위라 기대 득점보다 적게 따면 이겨도 내려간다(docs/api/ai-plan.md 2-4). */
export const WIN_ELO_DROP_REASON = "Elo는 랠리마다 매겨요. 이겨도 내 Elo로 기대한 점수보다 적게 따면 내려가요";
/** 진 판(포기 포함)에서 Elo가 올랐을 때의 이유(#111). 기대 득점보다 많이 따면 져도 오른다(docs/api/ai-plan.md 2-4 예시 C·D). */
export const LOSS_ELO_RISE_REASON = "Elo는 랠리마다 매겨요. 져도 내 Elo로 기대한 점수보다 많이 따면 올라요";

function eloReason(result: MatchResult["result"], delta: number): string | null {
  if (result === "win" && delta < 0) return WIN_ELO_DROP_REASON;
  if (result === "loss" && delta > 0) return LOSS_ELO_RISE_REASON;
  return null;
}

/**
 * 회원 경기의 Elo 변화. 이겼는데 내려갔거나 졌는데 올랐으면 버그처럼 보이지 않게 이유를 덧붙인다.
 * 서버 응답을 그대로 받는다. 포기한 판도 서버가 result를 loss로 주므로 status와 상관없이 같은 문구다(#111).
 */
export function EloRecord({ match, elo }: { match: MatchResult; elo: NonNullable<MatchResult["elo"]> }) {
  const reason = eloReason(match.result, elo.delta);
  return (
    <span className="flex flex-col items-center gap-1 text-center">
      <span>
        내 Elo {elo.before} → {elo.after} ({formatDelta(elo.delta)})
      </span>
      {reason && <span className="text-caption-1 break-keep text-muted-foreground">{reason}</span>}
    </span>
  );
}

/** 서버가 저장한 결과를 화면 결과와 같은 모양으로 바꾼다. */
function savedOutcome({ record, result, status, duration_ms }: MatchResult): LocalOutcome {
  return {
    userScore: record.user_score,
    aiScore: record.ai_score,
    won: result === "win",
    timeLimit: isTimeLimitForfeit(status, duration_ms),
    durationMs: duration_ms,
  };
}

export function ResultCard({ opponent, finished, onReplay }: { opponent: Opponent | null; finished: FinishedMatch; onReplay: () => void }) {
  const { session, isMember, login, href } = useApp();
  const router = useRouter();
  const { save } = finished;
  const state = useSyncExternalStore(session.subscribe, () => session.saveState(save.match_id), () => undefined);
  const saved = state?.status === "saved" ? state.result : null;
  const failed = state?.status === "failed" ? state : null;
  const failure = failed?.failure ?? null;

  // 저장 진행은 session이 들고 있다. 저절로 다시 보내거나 다시 로그인해 저장되면 이 카드도 바뀐다.
  useEffect(() => {
    void session.saveResult(save);
  }, [save, session]);
  // 경기 중 로그인 만료: 결과 카드를 보인 뒤 그 위에 L-01을 연다. 다시 로그인하면 저장을 자동으로 다시 한다.
  useExpiredLogin(failed?.error);

  // 승패·점수·시간은 저장을 기다리지 않고 화면 값으로 먼저 보인다.
  const outcome = saved ? savedOutcome(saved) : finished.outcome;
  const title = !outcome ? "경기 끝" : outcome.timeLimit ? TIME_LIMIT_TITLE : outcome.won ? "승리!" : "패배";

  const won = outcome?.won;
  useEffect(() => {
    if (won !== undefined) playSfx(won ? "win" : "lose");
  }, [won]);

  let record: ReactNode;
  if (!state || state.status === "sending" || (failure === "expired" && login)) {
    record = (
      <div role="status" aria-busy="true" className="inline-flex">
        <Skeleton width={180} height={16} />
        <span className="sr-only">결과 저장 중</span>
      </div>
    );
  } else if (failure === "expired" || (failure === "held" && save.owner === "member")) {
    record = <span>{SAVE_LATER_MESSAGE}</span>;
  } else if (failed) {
    record = (
      <span className="inline-flex items-center gap-2 text-destructive" role="alert">
        {failure === "outdated" ? OUTDATED_MESSAGE : failureMessage(failed.error, SAVE_FAILED_MESSAGE)}
        {failure === "outdated" && (
          <Button size="sm" variant="outline" onClick={() => window.location.reload()}>
            새로 고침
          </Button>
        )}
        {failure === "retry" && (
          <Button
            size="sm"
            variant="outline"
            // 서버가 기다리라고 한 시간이 지나면 저절로 다시 보낸다. 그 전에는 누를 수 없다.
            aria-disabled={failed.retryAt !== null || undefined}
            onClick={() => session.retrySave(save.match_id)}
          >
            다시 시도
          </Button>
        )}
      </span>
    );
  } else if (save.owner === "guest") {
    // 이 카드에서 로그인하면 이 경기도 계정으로 옮겨진다.
    record = <span>{isMember ? "옮긴 경기도 전적에 보이고, Elo는 옮긴 뒤 다시 계산합니다" : "게스트 경기는 전적과 Elo에 반영되지 않습니다"}</span>;
  } else if (saved?.elo) {
    record = <EloRecord match={saved} elo={saved.elo} />;
  } else {
    record = <span>Elo 측정 전 상대라 Elo가 바뀌지 않았어요</span>;
  }

  return (
    <Modal open align="center" title={title}>
      <div className="flex flex-col items-stretch gap-3">
        {outcome ? (
          <p className="m-0 font-display text-display-3" aria-label={`최종 점수 ${outcome.userScore} 대 ${outcome.aiScore}`}>
            {outcome.userScore} : {outcome.aiScore}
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
          {outcome && <span>경기 시간 {formatDuration(outcome.durationMs)}</span>}
        </p>
        {outcome?.timeLimit && <p className="m-0 text-caption-1 text-muted-foreground">기록은 패배로 남아요</p>}

        <div className="flex justify-center rounded-md bg-muted px-3 py-2 text-label-1" aria-live="polite">
          {record}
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

        {save.owner === "guest" && !isMember && (
          <div className="flex flex-col gap-2 border-t pt-3 text-caption-1">
            <span>로그인하면 이 경기부터 전적과 리플레이가 저장됩니다</span>
            <Button variant="outline" className="w-full" onClick={session.openLogin}>
              구글로 로그인
            </Button>
          </div>
        )}
        <PrivacyLink className="self-center" />
      </div>
    </Modal>
  );
}
