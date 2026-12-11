// Who drives each side of the court. The game loop only sees this interface,
// so a human, a rule bot or (from M2) an ONNX model are interchangeable.
import {
  IN_JUMP,
  IN_LEFT,
  IN_RIGHT,
  IN_SPIKE,
  actionToInput,
  botInput,
  mirrorInput,
  observe,
  type GameState,
} from "@game-cat/volley-core";
import type { InferenceSession } from "onnxruntime-web";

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

  constructor(private target: Window = window) {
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
  constructor(private level: number) {}

  next(state: GameState, side: number): number {
    return botInput(state, side, this.level);
  }

  dispose(): void {}
}

/**
 * A trained Q-network running in the browser (onnxruntime-web).
 * Like the training env, it decides every `frameSkip` frames from the mirrored
 * observation. Inference is async, so the chosen action applies from the next
 * frame on (a ~1 frame delay, much shorter than a decision interval).
 * Difficulty knobs (docs/design.md 4-2): `reactionDelay` frames of stale
 * observations and softmax `temperature` over Q-values (0 = greedy).
 */
export class OnnxAgentController implements PlayerController {
  readonly kind = "model";
  private action = 0;
  private counter = 0;
  private pending = false;
  private history: number[][] = [];
  private disposed = false;

  constructor(
    private session: InferenceSession,
    private ort: typeof import("onnxruntime-web/wasm"),
    private opts: { frameSkip: number; temperature: number; reactionDelay: number },
  ) {}

  next(state: GameState, side: number): number {
    this.history.push(observe(state, side));
    if (this.history.length > this.opts.reactionDelay + 1) this.history.shift();
    if (this.counter % this.opts.frameSkip === 0 && !this.pending) {
      this.decide(this.history[0]);
    }
    this.counter += 1;
    return mirrorInput(actionToInput(this.action), side);
  }

  private decide(obs: number[]): void {
    this.pending = true;
    const input = new this.ort.Tensor("float32", Float32Array.from(obs), [1, obs.length]);
    this.session
      .run({ obs: input })
      .then((out) => {
        if (this.disposed) return;
        this.action = chooseAction(out.q.data as Float32Array, this.opts.temperature);
      })
      .catch((err) => console.error("[OnnxAgentController] inference failed", err))
      .finally(() => {
        this.pending = false;
      });
  }

  dispose(): void {
    this.disposed = true;
  }
}

export function chooseAction(q: ArrayLike<number>, temperature: number): number {
  let best = 0;
  for (let i = 1; i < q.length; i++) if (q[i] > q[best]) best = i;
  if (temperature <= 0) return best;
  let sum = 0;
  const p = Array.from(q, (v) => {
    const e = Math.exp((v - q[best]) / temperature);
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
