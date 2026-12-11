// Who drives each side of the court. The game loop only sees this interface,
// so a human, a rule bot or (from M2) an ONNX model are interchangeable.
import { IN_JUMP, IN_LEFT, IN_RIGHT, IN_SPIKE, botInput, type GameState } from "@game-cat/volley-core";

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
