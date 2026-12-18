// Who drives each side of the court. The game loop only sees this interface,
// so a human, a rule bot or a trained model are interchangeable.
import {
  IN_JUMP,
  IN_LEFT,
  IN_RIGHT,
  IN_SPIKE,
  PHASE_PAUSE,
  actionToInput,
  botInput,
  mirrorInput,
  observe,
  type GameState,
} from "@game-cat/volley-core";

import type { ScoreNetwork } from "./models";

export interface PlayerController {
  readonly kind: "human" | "bot" | "model";
  /** Returns an absolute IN_* bitmask for this frame. */
  next(state: GameState, side: number): number;
  dispose(): void;
}

const KEY_BITS: Record<string, number> = {
  ArrowLeft: IN_LEFT,
  KeyA: IN_LEFT,
  ArrowRight: IN_RIGHT,
  KeyD: IN_RIGHT,
  ArrowUp: IN_JUMP,
  KeyW: IN_JUMP,
  Space: IN_SPIKE,
  Enter: IN_SPIKE,
  KeyZ: IN_SPIKE,
};

export class KeyboardController implements PlayerController {
  readonly kind = "human";
  private held = new Set<string>();
  /** Keys pressed since the last frame, so a tap shorter than 1/60 s still counts. */
  private tapped = 0;

  private onDown = (e: KeyboardEvent) => {
    if (!(e.code in KEY_BITS)) return;
    e.preventDefault();
    this.held.add(e.code);
    this.tapped |= KEY_BITS[e.code];
  };

  private onUp = (e: KeyboardEvent) => {
    this.held.delete(e.code);
  };

  private onBlur = () => this.held.clear();

  private readonly target: Window;

  constructor(target: Window = window) {
    this.target = target;
    target.addEventListener("keydown", this.onDown);
    target.addEventListener("keyup", this.onUp);
    target.addEventListener("blur", this.onBlur);
  }

  next(): number {
    let bits = this.tapped;
    this.tapped = 0;
    for (const code of this.held) bits |= KEY_BITS[code];
    return bits;
  }

  dispose(): void {
    this.target.removeEventListener("keydown", this.onDown);
    this.target.removeEventListener("keyup", this.onUp);
    this.target.removeEventListener("blur", this.onBlur);
  }
}

export class RuleBotController implements PlayerController {
  readonly kind = "bot";
  private readonly level: number;

  constructor(level: number) {
    this.level = level;
  }

  next(state: GameState, side: number): number {
    return botInput(state, side, this.level);
  }

  dispose(): void {}
}

/**
 * A trained score network (see models.ts: DQN Q-values or PPO logits). Exactly
 * like the training env it decides every `frameSkip` frames from the mirrored
 * observation, restarting the cycle at each serve; the forward pass is
 * synchronous, so a decision applies on the same frame it is made.
 * Difficulty knobs (docs/design.md 4-2): `reactionDelay` frames of stale
 * observations and softmax `temperature` over the action scores (0 = greedy).
 */
export class ModelAgentController implements PlayerController {
  readonly kind = "model";
  private readonly net: ScoreNetwork;
  private readonly opts: { frameSkip: number; temperature: number; reactionDelay: number };
  private action = 0;
  private counter = 0;
  private history: number[][] = [];

  constructor(net: ScoreNetwork, opts: { frameSkip: number; temperature: number; reactionDelay: number }) {
    this.net = net;
    this.opts = opts;
  }

  next(state: GameState, side: number): number {
    this.history.push(observe(state, side));
    if (this.history.length > this.opts.reactionDelay + 1) this.history.shift();
    if (state.phase === PHASE_PAUSE) {
      // Inputs are ignored between points; the training env skips these frames.
      this.counter = 0;
      return 0;
    }
    if (this.counter % this.opts.frameSkip === 0) {
      this.action = chooseAction(this.net.forward(this.history[0]), this.opts.temperature);
    }
    this.counter += 1;
    return mirrorInput(actionToInput(this.action), side);
  }

  dispose(): void {}
}

export function chooseAction(scores: ArrayLike<number>, temperature: number): number {
  let best = 0;
  for (let i = 1; i < scores.length; i++) if (scores[i] > scores[best]) best = i;
  if (temperature <= 0) return best;
  let sum = 0;
  const p = Array.from(scores, (v) => {
    const e = Math.exp((v - scores[best]) / temperature);
    sum += e;
    return e;
  });
  let r = Math.random() * sum;
  for (let i = 0; i < p.length; i++) {
    r -= p[i];
    if (r <= 0) return i;
  }
  return best;
}
