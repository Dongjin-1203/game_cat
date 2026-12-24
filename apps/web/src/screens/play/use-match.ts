"use client";

// G-01 경기 진행: 상대 불러오기 → 경기 시작 → 60fps 고정 스텝 → 결과. 화면은 상태만 받아 그린다.
import { type RefObject, useCallback, useEffect, useRef, useState } from "react";

import { EV_HIT, EV_JUMP } from "@game-cat/volley-core";

import { useApp } from "@/components/app/AppProvider";
import { KeyboardInput } from "@/game/keyboard";
import { FPS, type LocalOutcome, Match, scored } from "@/game/match";
import { loadOpponentAgent } from "@/game/opponent-model";
import type { ApiClient } from "@/lib/api/client";
import { failureMessage } from "@/lib/api/failure";
import type { Opponent } from "@/lib/api/types";
import { mockFinishedMatch } from "@/lib/mock";
import type { PendingResult } from "@/lib/pending-results";
import type { Session } from "@/lib/session";
import { playSfx } from "@/lib/sfx";

import type { CourtHandle } from "./Court";

const STEP_MS = 1000 / FPS;
/** 화면이 멈췄다 돌아오면 이만큼만 따라잡는다. 나머지 시간은 흐르지 않은 것으로 본다. */
const MAX_CATCH_UP_MS = 250;
const GAME_KEYS = new Set(["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Space"]);

export const NO_OPPONENT_MESSAGE = "지금은 대전할 수 있는 상대가 없어요";
export const START_FAILED_MESSAGE = "불러오지 못했어요";

/** 결과 저장에 필요한 값과, 저장을 기다리지 않고 보여 줄 결과(가데이터 검수 화면은 null). */
export interface FinishedMatch {
  outcome: LocalOutcome | null;
  save: Pick<PendingResult, "match_id" | "owner" | "user_id" | "body">;
}

interface LiveMatch {
  match: Match;
  keyboard: KeyboardInput;
  id: string;
  owner: PendingResult["owner"];
  user_id: PendingResult["user_id"];
}

type Phase = "preparing" | "failed" | "playing" | "paused" | "over";

class NoOpponentError extends Error {}

async function findOpponent(session: Session, wanted: string | null): Promise<Opponent> {
  const { items } = await session.client.listOpponents();
  const opponent = items.find((o) => o.opponent_id === wanted) ?? items[0];
  if (!opponent) throw new NoOpponentError();
  return opponent;
}

/** 모델 파일을 먼저 받는다. 시작한 뒤에 실패하면 회원에게 끝나지 않은 경기가 남는다. */
async function startMatch(session: Session, opponent: Opponent, isCancelled: () => boolean): Promise<LiveMatch | null> {
  const agent = await loadOpponentAgent(opponent);
  const owner = await session.ownerForNewMatch();
  if (isCancelled()) return null;
  const started = await session.client.startMatch(opponent.opponent_id);
  if (started.user_side !== "left") throw new Error("unsupported user side");
  const keyboard = new KeyboardInput();
  return { match: new Match(started.seed, keyboard, agent), keyboard, id: started.match_id, ...owner };
}

export function useMatch(wanted: string | null, court: RefObject<CourtHandle | null>, enabled: boolean) {
  const { session, client, isMember, mockQuery } = useApp();
  // 가데이터 모드의 검수 주소: ended=1은 R-01, paused=1은 G-02부터 보인다. "다시 하기"부터는 보통 경기다.
  const preview = mockQuery?.get("ended") === "1" ? "ended" : mockQuery?.get("paused") === "1" ? "paused" : null;
  const [attempt, setAttempt] = useState(0);
  const [phase, setPhase] = useState<Phase>("preparing");
  const [failure, setFailure] = useState<{ message: string; client: ApiClient } | null>(null);
  const [opponent, setOpponent] = useState<Opponent | null>(null);
  const [score, setScore] = useState({ user: 0, ai: 0 });
  const [owner, setOwner] = useState<PendingResult["owner"]>("guest");
  const [finished, setFinished] = useState<FinishedMatch | null>(null);
  const live = useRef<LiveMatch | null>(null);

  const restart = useCallback(() => {
    live.current = null;
    setPhase("preparing");
    setFailure(null);
    setFinished(null);
    setScore({ user: 0, ai: 0 });
    setAttempt((n) => n + 1);
  }, []);

  // 로그인 만료로 시작하지 못했으면 다시 로그인한 뒤 이어서 시작한다.
  if (failure && isMember && failure.client !== client) {
    setFailure(null);
    setPhase("preparing");
    setAttempt((n) => n + 1);
  }

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    const prepare = async () => {
      const found = await findOpponent(session, wanted);
      if (cancelled) return;
      setOpponent(found);
      if (preview === "ended" && attempt === 0) {
        setFinished(mockFinishedMatch(session.getState().user));
        setPhase("over");
        return;
      }
      const started = await startMatch(session, found, () => cancelled);
      if (cancelled || !started) return;
      live.current = started;
      setOwner(started.owner);
      court.current?.draw(started.match.state);
      setPhase((preview === "paused" && attempt === 0) || document.hidden ? "paused" : "playing");
    };
    prepare().catch((error: unknown) => {
      if (cancelled) return;
      const current = session.getState().client;
      session.handleAuthError(error);
      const message = error instanceof NoOpponentError ? NO_OPPONENT_MESSAGE : failureMessage(error, START_FAILED_MESSAGE);
      setFailure({ message, client: current });
      setPhase("failed");
    });
    return () => {
      cancelled = true;
    };
  }, [attempt, court, enabled, preview, session, wanted]);

  const pause = useCallback(() => setPhase((now) => (now === "playing" ? "paused" : now)), []);
  const resume = useCallback(() => setPhase((now) => (now === "paused" ? "playing" : now)), []);

  // 고정 스텝: 화면 주사율과 관계없이 1/60초씩 진행한다.
  useEffect(() => {
    const current = live.current;
    if (phase !== "playing" || !current) return;
    const { match } = current;
    let request = 0;
    let last = performance.now();
    let behind = 0;
    const advance = (now: number) => {
      behind += Math.min(now - last, MAX_CATCH_UP_MS);
      last = now;
      let events = 0;
      while (behind >= STEP_MS && !match.finished) {
        behind -= STEP_MS;
        events |= match.tick();
      }
      court.current?.draw(match.state);
      if (scored(events)) {
        const [user, ai] = match.state.score;
        setScore({ user, ai });
        playSfx("score");
      } else if (events & EV_HIT) playSfx("hit");
      else if (events & EV_JUMP) playSfx("jump");
      if (match.finished) {
        setFinished({
          outcome: match.outcome(),
          save: { match_id: current.id, owner: current.owner, user_id: current.user_id, body: match.result("completed") },
        });
        setPhase("over");
        return;
      }
      request = requestAnimationFrame(advance);
    };
    request = requestAnimationFrame(advance);
    return () => cancelAnimationFrame(request);
  }, [court, phase]);

  // 키 입력. Esc, 탭 전환, 창 포커스 잃음은 일시정지다. 방향키와 Space는 페이지 스크롤과 단추 누르기를 막는다.
  useEffect(() => {
    const current = live.current;
    if (phase !== "playing" || !current) return;
    const { keyboard } = current;
    const onDown = (event: KeyboardEvent) => {
      // 일시정지 창을 닫은 Esc가 여기까지 오면 곧바로 다시 멈춘다. 창이 이미 처리한 키는 건너뛴다.
      if (event.defaultPrevented) return;
      if (event.code === "Escape") return pause();
      if (!GAME_KEYS.has(event.code)) return;
      event.preventDefault();
      keyboard.down(event.code);
    };
    const onUp = (event: KeyboardEvent) => keyboard.up(event.code);
    const onVisibility = () => document.hidden && pause();
    window.addEventListener("keydown", onDown);
    window.addEventListener("keyup", onUp);
    window.addEventListener("blur", pause);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      keyboard.release();
      window.removeEventListener("keydown", onDown);
      window.removeEventListener("keyup", onUp);
      window.removeEventListener("blur", pause);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [pause, phase]);

  /** 회원 경기를 포기(패배)로 저장한다. 응답을 기다리지 않는다. 게스트 경기는 기록하지 않는다. */
  const forfeit = useCallback(() => {
    const current = live.current;
    live.current = null;
    if (current?.owner !== "member") return;
    // 시작하자마자 멈춘 경기도 리플레이에 한 틱은 있어야 한다.
    current.match.tick();
    void session
      .saveResult({ match_id: current.id, owner: current.owner, user_id: current.user_id, body: current.match.result("forfeit") })
      .then((state) => state.status === "failed" && session.handleAuthError(state.error));
  }, [session]);

  return { phase, failure: failure?.message ?? null, opponent, score, owner, finished, pause, resume, restart, forfeit };
}
