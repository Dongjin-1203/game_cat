import { afterEach, describe, expect, it, vi } from "vitest";

import { getLastOpponent, setLastOpponent, subscribeLastOpponent } from "./last-opponent";

function stubWindow(storage: Partial<Storage>) {
  vi.stubGlobal("window", Object.assign(new EventTarget(), { localStorage: storage }));
}

afterEach(() => vi.unstubAllGlobals());

describe("고른 상대 기억", () => {
  it("기기에 저장하고 구독자에게 알린다", () => {
    const saved = new Map<string, string>();
    stubWindow({ getItem: (k) => saved.get(k) ?? null, setItem: (k, v) => void saved.set(k, v) });
    const listener = vi.fn();
    subscribeLastOpponent(listener);
    setLastOpponent("volley-hard");
    expect([...saved.values()]).toEqual(["volley-hard"]);
    expect(getLastOpponent()).toBe("volley-hard");
    expect(listener).toHaveBeenCalledOnce();
  });

  it("저장소를 못 써도 이 탭에서는 고른 상대를 유지한다", () => {
    const blocked = () => {
      throw new Error("blocked");
    };
    stubWindow({ getItem: blocked, setItem: blocked });
    setLastOpponent("volley-champion");
    expect(getLastOpponent()).toBe("volley-champion");
  });
});
