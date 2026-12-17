"use client";

import {
  EV_SCORE,
  PHASE_OVER,
  WIN_SCORE,
  init,
  packInputs,
  step,
  winner,
  type GameState,
} from "@game-cat/volley-core";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

import { KeyboardController, ModelAgentController, type PlayerController } from "./controllers";
import { fetchManifest, loadNetwork, type Difficulty, type ModelEntry } from "./models";
import { VIEW_H, VIEW_W, render } from "./renderer";

const STEP_MS = 1000 / 60;
/** Court shown behind the setup card before a match starts. */
const PREVIEW_STATE = init(0);
const MAX_CATCH_UP_MS = 250;

type Screen = "setup" | "loading" | "playing" | "paused" | "over";

// Opponents are the trained models in the manifest. The rule bots stay in the
// core as Elo anchors for training and evaluation, not as opponents.
type Opponent = ModelEntry;

const DIFFICULTY_BADGE: Record<Difficulty, "positive" | "cautionary" | "negative" | "default"> = {
  easy: "positive",
  normal: "cautionary",
  hard: "negative",
  champion: "default",
};

const DIFFICULTY_LABEL: Record<Difficulty, string> = {
  easy: "쉬움",
  normal: "보통",
  hard: "어려움",
  champion: "최강",
};

const DIFFICULTY_ORDER: Difficulty[] = ["easy", "normal", "hard", "champion"];

async function makeOpponentController(o: Opponent): Promise<PlayerController> {
  const net = await loadNetwork(o);
  return new ModelAgentController(net, {
    frameSkip: o.frameSkip,
    temperature: o.temperature,
    reactionDelay: o.reactionDelay,
  });
}

interface Match {
  state: GameState;
  controllers: [PlayerController, PlayerController];
  /** Replay frames (input0 | input1 << 4), uploaded for verification in M3. */
  frames: number[];
  seed: number;
}

export function VolleyGame() {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const matchRef = useRef<Match | null>(null);
  const [screen, setScreen] = useState<Screen>("setup");
  const [humanSide, setHumanSide] = useState(0);
  const [opponents, setOpponents] = useState<Opponent[] | null>(null);
  const [opponent, setOpponent] = useState<Opponent | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [score, setScore] = useState<[number, number]>([0, 0]);
  const [winnerSide, setWinnerSide] = useState(-1);

  const disposeMatch = useCallback(() => {
    matchRef.current?.controllers.forEach((c) => c.dispose());
    matchRef.current = null;
  }, []);

  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    const scale = canvas.width / VIEW_W;
    ctx.setTransform(scale, 0, 0, scale, 0, 0);
    render(ctx, matchRef.current?.state ?? PREVIEW_STATE, { humanSide });
  }, [humanSide]);

  // Trained models published by the ML pipeline, easiest first.
  useEffect(() => {
    let cancelled = false;
    fetchManifest().then((models) => {
      if (cancelled) return;
      const sorted = [...models].sort(
        (a, b) => DIFFICULTY_ORDER.indexOf(a.difficulty) - DIFFICULTY_ORDER.indexOf(b.difficulty),
      );
      setOpponents(sorted);
      setOpponent(sorted[0] ?? null);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const start = useCallback(async () => {
    if (!opponent) return;
    disposeMatch();
    setLoadError(null);
    setScreen("loading");
    let ai: PlayerController;
    try {
      ai = await makeOpponentController(opponent);
    } catch (err) {
      console.error(err);
      setLoadError("AI 모델을 불러오지 못했습니다. 다른 상대를 선택해 주세요.");
      setScreen("setup");
      return;
    }
    const human = new KeyboardController();
    const seed = (Math.random() * 0x100000000) >>> 0;
    matchRef.current = {
      state: init(seed),
      controllers: humanSide === 0 ? [human, ai] : [ai, human],
      frames: [],
      seed,
    };
    setScore([0, 0]);
    setWinnerSide(-1);
    setScreen("playing");
  }, [disposeMatch, humanSide, opponent]);

  // Fixed-timestep loop: physics always advances in 1/60 s steps.
  useEffect(() => {
    if (screen !== "playing") return;
    let raf = 0;
    let last = performance.now();
    let acc = 0;
    const tick = (now: number) => {
      acc += Math.min(now - last, MAX_CATCH_UP_MS);
      last = now;
      const match = matchRef.current;
      if (!match) return;
      while (acc >= STEP_MS) {
        acc -= STEP_MS;
        const { state, controllers } = match;
        const i0 = controllers[0].next(state, 0);
        const i1 = controllers[1].next(state, 1);
        match.frames.push(packInputs(i0, i1));
        const events = step(state, i0, i1);
        if (events & EV_SCORE) setScore([state.score[0], state.score[1]]);
        if (state.phase === PHASE_OVER) {
          draw();
          setWinnerSide(winner(state));
          setScreen("over");
          return;
        }
      }
      draw();
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [screen, draw]);

  // Esc toggles pause.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.code !== "Escape") return;
      setScreen((s) => (s === "playing" ? "paused" : s === "paused" ? "playing" : s));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  // Keep the canvas backing store sharp at any size / DPR.
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const resize = () => {
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.round(canvas.clientWidth * dpr);
      canvas.height = Math.round((canvas.clientWidth * dpr * VIEW_H) / VIEW_W);
      draw();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(canvas);
    resize();
    return () => ro.disconnect();
  }, [draw]);

  useEffect(() => disposeMatch, [disposeMatch]);

  const won = winnerSide === humanSide;
  const sideLabel = (side: number) => (side === humanSide ? "나" : (opponent?.name ?? "AI"));

  return (
    <div className="flex w-full flex-col gap-4">
      <div className="flex items-center justify-between gap-4">
        <ScoreChip label={sideLabel(0)} score={score[0]} highlight={humanSide === 0} />
        <span className="text-caption-1 text-muted-foreground">{WIN_SCORE}점 선승</span>
        <ScoreChip label={sideLabel(1)} score={score[1]} highlight={humanSide === 1} align="right" />
      </div>

      <div className="relative overflow-hidden rounded-lg border border-border shadow-sm">
        <canvas
          ref={canvasRef}
          className="block aspect-[800/450] w-full bg-primary-subtle"
          aria-label="Volley Cat 게임 화면"
        />

        {screen === "setup" && (
          <Overlay>
            <Card className="w-full max-w-md">
              <CardHeader className="p-4 pb-0">
                <CardTitle>대전 설정</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-3 p-4">
                <div className="flex items-center justify-between gap-3">
                  <span className="text-label-2 text-muted-foreground">내 위치</span>
                  <Segmented
                    className="w-40"
                    options={[
                      { value: 0, label: "왼쪽" },
                      { value: 1, label: "오른쪽" },
                    ]}
                    value={humanSide}
                    onChange={setHumanSide}
                  />
                </div>
                <Field label="상대">
                  {opponents === null ? (
                    <p className="text-caption-1 text-muted-foreground">AI 목록 불러오는 중…</p>
                  ) : opponents.length === 0 ? (
                    <p className="text-caption-1 text-negative">배포된 AI 모델이 없습니다.</p>
                  ) : (
                    <div className="grid grid-cols-2 gap-2">
                      {opponents.map((o) => (
                        <button
                          key={o.id}
                          type="button"
                          onClick={() => {
                            setOpponent(o);
                            // Fetch the weights while the player finishes setup.
                            loadNetwork(o).catch(() => {});
                          }}
                          className={cn(
                            "flex flex-col gap-1 rounded-md border px-3 py-2 text-left transition-colors",
                            o.id === opponent?.id
                              ? "border-primary bg-primary-subtle"
                              : "border-border bg-background hover:bg-accent",
                          )}
                        >
                          <span className="flex items-center justify-between gap-2">
                            <span className="truncate text-label-1">{o.name}</span>
                            <Badge variant={DIFFICULTY_BADGE[o.difficulty]}>{DIFFICULTY_LABEL[o.difficulty]}</Badge>
                          </span>
                          {o.elo != null && <span className="text-caption-1 text-muted-foreground">Elo {o.elo}</span>}
                        </button>
                      ))}
                    </div>
                  )}
                </Field>
                {loadError && <p className="text-caption-1 text-negative">{loadError}</p>}
                <Button onClick={start} disabled={!opponent}>
                  대전 시작
                </Button>
              </CardContent>
            </Card>
          </Overlay>
        )}

        {screen === "loading" && (
          <Overlay>
            <p className="text-label-1 text-muted-foreground">AI 모델 불러오는 중…</p>
          </Overlay>
        )}

        {screen === "paused" && (
          <Overlay>
            <Card className="w-full max-w-xs">
              <CardContent className="flex flex-col gap-3">
                <p className="text-headline-1">일시정지</p>
                <Button onClick={() => setScreen("playing")}>계속하기</Button>
                <Button
                  variant="outline"
                  onClick={() => {
                    disposeMatch();
                    setScreen("setup");
                  }}
                >
                  설정으로
                </Button>
              </CardContent>
            </Card>
          </Overlay>
        )}

        {screen === "over" && (
          <Overlay>
            <Card className="w-full max-w-xs">
              <CardContent className="flex flex-col gap-3">
                <Badge variant={won ? "positive" : "negative"} className="self-start">
                  {won ? "승리" : "패배"}
                </Badge>
                <p className="text-title-3">
                  {score[humanSide]} : {score[1 - humanSide]}
                </p>
                <Button onClick={start}>다시 하기</Button>
                <Button
                  variant="outline"
                  onClick={() => {
                    disposeMatch();
                    setScreen("setup");
                  }}
                >
                  설정으로
                </Button>
              </CardContent>
            </Card>
          </Overlay>
        )}
      </div>

      <KeyGuide />
    </div>
  );
}

function Overlay({ children }: { children: ReactNode }) {
  return (
    <div className="absolute inset-0 flex items-center justify-center overflow-y-auto bg-background/60 p-3 backdrop-blur-sm">
      {children}
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-2">
      <span className="text-label-2 text-muted-foreground">{label}</span>
      {children}
    </div>
  );
}

function Segmented<T extends string | number>({
  options,
  value,
  onChange,
  className,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (v: T) => void;
  className?: string;
}) {
  return (
    <div className={cn("grid grid-cols-2 gap-1 rounded-md bg-muted p-1", className)}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          onClick={() => onChange(o.value)}
          className={cn(
            "h-8 rounded-sm text-label-2 transition-colors",
            o.value === value ? "bg-background text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

function ScoreChip({
  label,
  score,
  highlight,
  align = "left",
}: {
  label: string;
  score: number;
  highlight: boolean;
  align?: "left" | "right";
}) {
  return (
    <div className={cn("flex items-center gap-3", align === "right" && "flex-row-reverse")}>
      <span className={cn("text-label-1", highlight ? "text-primary" : "text-muted-foreground")}>{label}</span>
      <span className="text-title-2 tabular-nums">{score}</span>
    </div>
  );
}

function KeyGuide() {
  const keys: [string, string][] = [
    ["← → / A D", "이동"],
    ["↑ / W", "점프"],
    ["Space / Z", "스파이크 (공중), 다이브 (땅 + 방향키)"],
    ["Esc", "일시정지"],
  ];
  return (
    <ul className="flex flex-wrap gap-x-6 gap-y-2 text-caption-1 text-muted-foreground">
      {keys.map(([k, v]) => (
        <li key={k}>
          <kbd className="rounded-xs border border-border bg-muted px-1.5 py-0.5 font-sans text-foreground">{k}</kbd> {v}
        </li>
      ))}
    </ul>
  );
}
