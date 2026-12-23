"use client";

// V-01 리플레이 재생. G-01과 같은 Canvas에 저장된 경기를 재생한다(보기 전용).
// 재생(입력 프레임 → 게임 코어 시뮬레이션)은 게임 코어(#29) 머지 뒤에 붙인다. 지금은 타임라인·조작만 가데이터로 동작한다.
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import { FilterChips, LoadError, LoadingBlock, Skeleton } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { isApiError, type ReplayView } from "@/lib/api/types";
import { formatDateTime, formatDuration, isTimeLimitForfeit } from "@/lib/format";
import { useApiQuery } from "@/lib/use-api-query";

import { CourtPlaceholder, scoreboardClass, screenClass } from "../play/Court";

const FPS = 60;
const SPEEDS = [0.5, 1, 2] as const;
const SEEK_FRAMES = 5 * FPS;
const SPEED_OPTIONS = SPEEDS.map((s) => ({ value: String(s), label: `${s}x` }));

// 재생 위치 막대: 지나간 부분은 --primary로 채운다(backgroundSize로 진행률을 준다)
const rangeClass =
  "h-1.5 flex-1 cursor-pointer appearance-none rounded-full bg-muted bg-[linear-gradient(var(--primary),var(--primary))] bg-no-repeat accent-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-moz-range-thumb]:size-3.5 [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-2 [&::-moz-range-thumb]:border-border [&::-moz-range-thumb]:bg-card [&::-webkit-slider-thumb]:size-3.5 [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-border [&::-webkit-slider-thumb]:bg-card";

const frameToMs = (frame: number) => Math.round((frame * 1000) / FPS);

function Player({ replay }: { replay: ReplayView }) {
  const { href } = useApp();
  const [frame, setFrame] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(1);
  const total = replay.frames;

  // 재생 시계: 코어가 붙으면 이 프레임으로 상태를 다시 계산해 그린다.
  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => {
      setFrame((f) => {
        const next = Math.min(total, f + Math.round((FPS / 10) * speed));
        if (next >= total) setPlaying(false);
        return next;
      });
    }, 100);
    return () => window.clearInterval(id);
  }, [playing, speed, total]);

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
        setPlaying((p) => !p);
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
  }, [total]);

  const { user_score, ai_score } = replay.record;
  // 득점 프레임 수로 지금까지 난 점수 개수를 센다. 누가 냈는지는 코어 재생으로 정해진다.
  const pointsSoFar = replay.point_frames.filter((p) => p <= frame).length;
  const outcome = replay.result === "win" ? "승" : "패";
  // 응답에 status가 없어서 30분 상한은 전체 프레임(108,000)으로 판정한다.
  const forfeitNote = replay.result === "loss" && isTimeLimitForfeit("forfeit", frameToMs(total)) ? " · 30분 종료" : "";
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
        <div className={scoreboardClass}>
          <span>득점 {pointsSoFar}회</span>
          <span>
            최종 {user_score} : {ai_score} {outcome}
            {forfeitNote}
          </span>
        </div>
        <span className="justify-self-end text-muted-foreground">조작 불가 · 보기 전용</span>
      </header>

      <CourtPlaceholder note="리플레이 화면 자리 표시 · 게임 코어 연결 전(#29)" />

      <div className="mx-auto mt-3 mb-5 flex w-[min(860px,calc(100%-48px))] flex-col gap-2 rounded-lg border-2 bg-card px-4 py-3 shadow-sm">
        <div className="flex items-center gap-3 text-caption-1">
          <span>{formatDuration(frameToMs(frame))}</span>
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
          <span>{formatDuration(frameToMs(total))}</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" variant="outline" onClick={prevPoint}>
            ◀◀ 이전 득점
          </Button>
          <Button size="sm" onClick={() => setPlaying((p) => !p)} aria-pressed={playing}>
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

export function ReplayScreen({ matchId }: { matchId: string }) {
  const { client, href, handleAuthError } = useApp();
  const load = useCallback(() => client.getMyMatchReplay(matchId), [client, matchId]);
  const replay = useApiQuery(load);

  useEffect(() => {
    if (replay.state.status === "error") handleAuthError(replay.state.error);
  }, [handleAuthError, replay.state]);

  if (replay.state.status === "success") return <Player replay={replay.state.data} />;

  return (
    <div className="grid min-h-screen place-items-center p-6">
      {replay.state.status === "loading" && (
        <LoadingBlock>
          <Skeleton width={480} height={270} />
        </LoadingBlock>
      )}
      {replay.state.status === "error" &&
        (isApiError(replay.state.error, "NOT_FOUND") ? (
          <div className="flex flex-col items-center gap-4 text-heading-2" role="alert">
            <p>볼 수 없는 리플레이예요</p>
            <Button asChild size="sm" variant="outline" className="rounded-lg shadow-xs">
              <Link href={href("/records")}>← 전적</Link>
            </Button>
          </div>
        ) : (
          <LoadError onRetry={replay.retry} />
        ))}
    </div>
  );
}
