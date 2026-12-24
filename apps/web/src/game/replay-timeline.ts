// 리플레이의 아무 프레임이나 게임 코어로 다시 계산한다. 처음에 한 번 끝까지 돌리며 중간 상태를 남겨 두고,
// 찾아갈 때는 가까운 중간 상태에서 이어 계산한다.
import { clone, decodeInputs, GAME_ID, type GameState, init, REPLAY_VERSION, RULES_VERSION, step } from "@game-cat/volley-core";

import type { ReplayView } from "@/lib/api/types";

import { scored } from "./match";

const SNAPSHOT_EVERY = 300;

/** 지금 코어로 그대로 재생할 수 있는 리플레이인지. 규칙 버전이 다르면 다른 경기가 된다. */
export function isPlayable(replay: ReplayView["replay"]): boolean {
  return (
    replay.game_id === GAME_ID &&
    replay.version === REPLAY_VERSION &&
    replay.rules_version === RULES_VERSION
  );
}

export class ReplayTimeline {
  readonly total: number;
  private readonly inputs: Uint8Array;
  private readonly snapshots: GameState[];
  /** 득점한 프레임과 그때 점수 */
  private readonly scores: { frame: number; score: [number, number] }[] = [{ frame: 0, score: [0, 0] }];
  private current: GameState;
  private position = 0;

  constructor(replay: ReplayView["replay"]) {
    this.inputs = decodeInputs(replay.inputs);
    this.total = this.inputs.length;
    const state = init(replay.seed);
    this.snapshots = [clone(state)];
    for (let i = 0; i < this.total; i += 1) {
      const events = this.apply(state, i);
      if (scored(events)) this.scores.push({ frame: i + 1, score: [state.score[0], state.score[1]] });
      if ((i + 1) % SNAPSHOT_EVERY === 0) this.snapshots.push(clone(state));
    }
    this.current = clone(this.snapshots[0]);
  }

  private apply(state: GameState, index: number): number {
    return step(state, this.inputs[index] & 0xf, this.inputs[index] >> 4);
  }

  /** `frame`틱까지 진행했을 때의 점수(왼쪽 P1, 오른쪽 P2). */
  scoreAt(frame: number): [number, number] {
    return (this.scores.findLast((point) => point.frame <= frame) ?? this.scores[0]).score;
  }

  /** `frame`틱까지 진행한 상태. 돌려준 객체는 다음 호출 때 바뀐다. */
  stateAt(frame: number): GameState {
    const target = Math.max(0, Math.min(this.total, Math.floor(frame)));
    const nearest = Math.floor(target / SNAPSHOT_EVERY);
    if (target < this.position || nearest * SNAPSHOT_EVERY > this.position) {
      this.current = clone(this.snapshots[nearest]);
      this.position = nearest * SNAPSHOT_EVERY;
    }
    for (; this.position < target; this.position += 1) this.apply(this.current, this.position);
    return this.current;
  }
}
