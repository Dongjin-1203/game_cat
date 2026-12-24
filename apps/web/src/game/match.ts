// 경기 한 판: 게임 코어를 한 틱씩 돌리고 양쪽 입력을 리플레이로 남긴다. 화면(Canvas, React)을 모른다.
import {
  EV_SCORE,
  type GameState,
  init,
  isTerminal,
  makeReplay,
  packInputs,
  RULES_VERSION,
  step,
  winner,
} from "@game-cat/volley-core";

import type { MatchResultRequest } from "@/lib/api/types";

export const FPS = 60;
/** 플레이 시간 30분(openapi.yaml: 최대 108,000틱). 여기서 경기를 멈추고 그대로 올린다. */
export const MAX_TICKS = 108_000;

/** 유저는 항상 왼쪽(P1)이다. */
export const USER_SIDE = 0;
export const AI_SIDE = 1;

/** 한쪽 진영의 이번 틱 입력(IN_* 비트). 사람이면 키보드, AI면 모델이다. */
export interface InputSource {
  next(state: GameState, side: number): number;
}

/** 화면이 저장을 기다리지 않고 바로 보여 주는 경기 결과. */
export interface LocalOutcome {
  userScore: number;
  aiScore: number;
  won: boolean;
  timeLimit: boolean;
  durationMs: number;
}

/** 틱 수 → ms. 서버와 같은 식이다(round(틱 × 1000 / 60)). */
export const ticksToMs = (ticks: number) => Math.round((ticks * 1000) / FPS);

export class Match {
  readonly state: GameState;
  private readonly inputs = new Uint8Array(MAX_TICKS);
  private ticks = 0;

  constructor(
    private readonly seed: number,
    private readonly user: InputSource,
    private readonly ai: InputSource,
  ) {
    this.state = init(seed);
  }

  /** 15점이 났거나 30분 상한에 닿았다. */
  get finished(): boolean {
    return isTerminal(this.state) || this.ticks >= MAX_TICKS;
  }

  /** 한 틱 진행하고 코어 이벤트(EV_*)를 돌려준다. 끝난 경기는 움직이지 않는다. */
  tick(): number {
    if (this.finished) return 0;
    const user = this.user.next(this.state, USER_SIDE);
    const ai = this.ai.next(this.state, AI_SIDE);
    this.inputs[this.ticks] = packInputs(user, ai);
    this.ticks += 1;
    return step(this.state, user, ai);
  }

  outcome(): LocalOutcome {
    const [userScore, aiScore] = this.state.score;
    return {
      userScore,
      aiScore,
      won: winner(this.state) === USER_SIDE,
      timeLimit: !isTerminal(this.state) && this.ticks >= MAX_TICKS,
      durationMs: ticksToMs(this.ticks),
    };
  }

  /** 결과 저장 요청 본문. 30분 상한도 `completed`로 보내고 서버가 forfeit으로 정한다. */
  result(endReason: MatchResultRequest["end_reason"]): MatchResultRequest {
    return {
      end_reason: endReason,
      rules_version: RULES_VERSION,
      replay: makeReplay(this.seed, this.inputs.subarray(0, this.ticks)),
    };
  }
}

export const scored = (events: number) => (events & EV_SCORE) !== 0;
