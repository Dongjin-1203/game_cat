// 키보드 입력을 틱마다 읽는 IN_* 비트로 바꾼다. 키 배치는 화면 안내(← → ↑ Space)와 같다.
import { IN_JUMP, IN_LEFT, IN_RIGHT, IN_SPIKE } from "@game-cat/volley-core";

import type { InputSource } from "./match";

const KEY_BITS: Record<string, number> = {
  ArrowLeft: IN_LEFT,
  ArrowRight: IN_RIGHT,
  ArrowUp: IN_JUMP,
  Space: IN_SPIKE,
};

export class KeyboardInput implements InputSource {
  private readonly held = new Set<string>();
  /** 지난 틱 뒤에 눌린 키. 1/60초보다 짧게 눌러도 한 번은 들어간다. */
  private tapped = 0;

  down(code: string): void {
    const bit = KEY_BITS[code];
    if (bit === undefined) return;
    this.held.add(code);
    this.tapped |= bit;
  }

  up(code: string): void {
    this.held.delete(code);
  }

  /** 일시정지하면 누르고 있던 키를 놓은 것으로 본다. */
  release(): void {
    this.held.clear();
    this.tapped = 0;
  }

  next(): number {
    let bits = this.tapped;
    this.tapped = 0;
    for (const code of this.held) bits |= KEY_BITS[code];
    return bits;
  }
}
