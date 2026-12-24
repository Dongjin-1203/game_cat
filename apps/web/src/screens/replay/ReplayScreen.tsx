"use client";

// V-01 리플레이 재생. G-01과 같은 Canvas에 저장된 경기를 재생한다(보기 전용).
// 리플레이에는 양쪽 입력이 다 있어서 AI 모델 없이 게임 코어만으로 다시 계산한다.
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import { useMemberQuery } from "@/components/app/use-member-query";
import { FilterChips, LoadError, LoadingBlock, Skeleton } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FPS, ticksToMs } from "@/game/match";
import { isPlayable, ReplayTimeline } from "@/game/replay-timeline";
import { isApiError, type ReplayView } from "@/lib/api/types";
import { formatDateTime, formatDuration, isTimeLimitForfeit, OUTCOME_LABEL, outcomeBadge, TIME_LIMIT_NOTE } from "@/lib/format";

import { Court, type CourtHandle, scoreboardClass, screenClass } from "../play/Court";

const SPEEDS = [0.5, 1, 2] as const;
const SEEK_FRAMES = 5 * FPS;
const SPEED_OPTIONS = SPEEDS.map((s) => ({ value: String(s), label: `${s}x` }));

// 재생 위치 막대: 지나간 부분은 --primary로 채운다(backgroundSize로 진행률을 준다)
const rangeClass =
  "h-1.5 flex-1 cursor-pointer appearance-none rounded-full bg-muted bg-[linear-gradient(var(--primary),var(--primary))] bg-no-repeat accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-moz-range-thumb]:size-3.5 [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-2 [&::-moz-range-thumb]:border-border [&::-moz-range-thumb]:bg-card [&::-webkit-slider-thumb]:size-3.5 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-border [&::-webkit-slider-thumb]:bg-card";

/** 점수판: 지금 점수와 최종 점수. 둘 다 내 점수가 앞이고, 결과는 전적(S-01)과 같은 말로 보인다. */
export function ReplayScoreboard({ replay, score }: { replay: ReplayView; score: [left: number, right: number] }) {
  const { status, result, user_side, record } = replay;
  const [mine, theirs] = user_side === "left" ? score : [score[1], score[0]];
  return (
    <div className={scoreboardClass}>
      <strong aria-label={`지금 점수 ${mine} 대 ${theirs}`}>
        {mine} : {theirs}
      </strong>
      <span>
        최종 {record.user_score} : {record.ai_score} {OUTCOME_LABEL[outcomeBadge(result, status)]}
        {isTimeLimitForfeit(status, record.survived_ms) && ` · ${TIME_LIMIT_NOTE}`}
      </span>
    </div>
  );
}

function Player({ replay }: { replay: ReplayView }) {
  const { href } = useApp();
  const [frame, setFrame] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(1);
  const timeline = useMemo(() => new ReplayTimeline(replay.replay), [replay]);
  const { total } = timeline;
  const court = useRef<CourtHandle>(null);
  const score = timeline.scoreAt(frame);

  useEffect(() => {
    court.current?.draw(timeline.stateAt(frame));
  }, [frame, timeline]);

  // 재생 시계: 지난 시간만큼 프레임을 옮긴다. 끝에 닿으면 멈춘다.
  useEffect(() => {
    if (!playing) return;
    let request = 0;
    let last = performance.now();
    let elapsed = 0;
    const advance = (now: number) => {
      elapsed += ((now - last) * FPS * speed) / 1000;
      last = now;
      const frames = Math.floor(elapsed);
      elapsed -= frames;
      if (frames > 0) setFrame((f) => Math.min(total, f + frames));
      request = requestAnimationFrame(advance);
    };
    request = requestAnimationFrame(advance);
    return () => cancelAnimationFrame(request);
  }, [playing, speed, total]);
  if (playing && frame >= total) setPlaying(false);

  const togglePlay = useCallback(() => {
    // 끝까지 본 뒤 다시 누르면 처음부터 본다.
    if (!playing && frame >= total) setFrame(0);
    setPlaying(!playing);
  }, [frame, playing, total]);
  const seek = useCallback((target: number) => setFrame(Math.max(0, Math.min(total, target))), [total]);
  const prevPoint = () => seek([...replay.point_frames].reverse().find((p) => p < frame - 1) ?? 0);
  const nextPoint = () => seek(replay.point_frames.find((p) => p > frame) ?? total);

  // 키: Space 재생/정지, ← → 5초 이동. 페이지 스크롤을 막는다.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest("button, a, input")) return;
      if (event.key === " ") {
        event.preventDefault();
        togglePlay();
      } else if (event.key === "ArrowLeft") {
        event.preventDefault();
        setFrame((f) => Math.max(0, f - SEEK_FRAMES));
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        setFrame((f) => Math.min(total, f + SEEK_FRAMES));
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [togglePlay, total]);

  const progress = total === 0 ? 0 : (frame / total) * 100;

  return (
    <div className={screenClass}>
      <header className="grid grid-cols-[1fr_auto_1fr] items-center gap-4 px-6 py-3 text-label-2">
        <div className="flex items-center gap-2">
          <Button asChild size="sm" variant="outline" className="rounded-lg shadow-xs">
            <Link href={href("/records")}>← 전적</Link>
          </Button>
          <Badge variant="inverse">리플레이</Badge>
          <span>
            {formatDateTime(replay.started_at)} · 나 vs {replay.opponent.name}
          </span>
        </div>
        <ReplayScoreboard replay={replay} score={score} />
        <span className="justify-self-end text-muted-foreground">조작 불가 · 보기 전용</span>
      </header>

      <Court ref={court} difficulty={replay.opponent.difficulty} />

      <div className="mx-auto mt-3 mb-5 flex w-[min(860px,calc(100%-48px))] flex-col gap-2 rounded-lg border-2 bg-card px-4 py-3 shadow-sm">
        <div className="flex items-center gap-3 text-caption-1">
          <span>{formatDuration(ticksToMs(frame))}</span>
          <input
            type="range"
            min={0}
            max={total}
            value={frame}
            onChange={(e) => seek(Number(e.target.value))}
            aria-label="재생 위치"
            className={rangeClass}
            style={{ backgroundSize: `${progress}% 100%` }}
          />
          <span>{formatDuration(ticksToMs(total))}</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" onClick={prevPoint}>
            ◀◀ 이전 득점
          </Button>
          <Button size="sm" onClick={togglePlay} aria-pressed={playing}>
            {playing ? "일시정지" : "재생"}
          </Button>
          <Button size="sm" variant="outline" onClick={nextPoint}>
            다음 득점 ▶▶
          </Button>
          <div className="ml-auto inline-flex items-center gap-1">
            <span className="text-caption-1 text-muted-foreground">속도</span>
            <FilterChips
              label="재생 속도"
              options={SPEED_OPTIONS}
              value={String(speed)}
              onChange={(value) => setSpeed(Number(value) as (typeof SPEEDS)[number])}
            />
          </div>
          <span className="w-full text-right text-caption-1 text-muted-foreground">Space 재생/정지 · ← → 5초 이동</span>
        </div>
      </div>
    </div>
  );
}

function Unavailable() {
  const { href } = useApp();
  return (
    <div className="flex flex-col items-center gap-4 text-heading-2" role="alert">
      <p>볼 수 없는 리플레이예요</p>
      <Button asChild size="sm" variant="outline" className="rounded-lg shadow-xs">
        <Link href={href("/records")}>← 전적</Link>
      </Button>
    </div>
  );
}

export function ReplayScreen({ matchId }: { matchId: string }) {
  const { client, session, status } = useApp();
  const load = useCallback(() => client.getMyMatchReplay(matchId), [client, matchId]);
  const { state, retry } = useMemberQuery(load);

  if (status === "member" && state.status === "success" && isPlayable(state.data.replay)) return <Player replay={state.data} />;

  // 게스트에게는 볼 수 있는 리플레이가 없다(본인 회원 경기만). 규칙 버전이 다른 옛 리플레이도 다시 계산할 수 없다.
  const unavailable =
    status === "guest" || (status === "member" && (state.status === "success" || isApiError(state.error, "NOT_FOUND")));
  const failed = status === "unknown" || (status === "member" && state.status === "error");
  return (
    <div className="grid flex-1 place-items-center p-6">
      {unavailable ? (
        <Unavailable />
      ) : failed ? (
        <LoadError onRetry={status === "unknown" ? session.check : retry} />
      ) : (
        <LoadingBlock>
          <Skeleton width={480} height={270} />
        </LoadingBlock>
      )}
    </div>
  );
}
