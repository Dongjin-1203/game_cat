"use client";

// 게임 코트(G-01, V-01 공통). 게임 코어 상태를 Canvas에 그린다.
import { type ReactNode, type Ref, useEffect, useImperativeHandle, useRef } from "react";

import { type GameState, init } from "@game-cat/volley-core";

import { CourtRenderer } from "@/game/renderer";
import type { Difficulty } from "@/lib/api/types";

export interface CourtHandle {
  draw(state: GameState): void;
}

export function Court({ ref, difficulty, children }: { ref: Ref<CourtHandle>; difficulty: Difficulty; children?: ReactNode }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const renderer = useRef<CourtRenderer | null>(null);
  // 경기 전에는 첫 서브 자리를 보인다.
  const latest = useRef<GameState>(init(0));

  useImperativeHandle(ref, () => ({
    draw(state) {
      latest.current = state;
      if (canvasRef.current) renderer.current?.draw(canvasRef.current, state);
    },
  }), []);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const redraw = () => renderer.current?.draw(canvas, latest.current);
    renderer.current = new CourtRenderer(difficulty, redraw);
    const observer = new ResizeObserver(() => {
      const ratio = window.devicePixelRatio || 1;
      canvas.width = Math.round(canvas.clientWidth * ratio);
      canvas.height = Math.round(canvas.clientHeight * ratio);
      redraw();
    });
    observer.observe(canvas);
    return () => {
      observer.disconnect();
      renderer.current = null;
    };
  }, [difficulty]);

  return (
    <div className="relative min-h-105 flex-1 overflow-hidden">
      <canvas ref={canvasRef} role="img" aria-label="게임 코트" className="absolute inset-0 size-full" />
      {children}
    </div>
  );
}

/** 게임·리플레이 화면 틀: 하늘색 전체 화면. */
export const screenClass = "flex flex-1 flex-col bg-court-sky";

/** 점수판: 흰 카드 위 큰 점수. */
export const scoreboardClass =
  "flex items-baseline gap-3 rounded-lg border-2 bg-card px-5 py-2 text-caption-1 text-muted-foreground shadow-sm [&_strong]:font-display [&_strong]:text-title-2 [&_strong]:text-foreground";
