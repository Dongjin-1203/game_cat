import { afterEach, describe, expect, it, vi } from "vitest";

import { removeMemberResults } from "./member-results";

const KEY = "gc.pending_results";
const MINE = "00000000-0000-4000-8000-000000000001";
const entry = (match_id: string, user_id: string | null, game_id = "volleyball") => ({ match_id, game_id, user_id });

function stubStorage(value: string | null) {
  const saved = new Map<string, string>([["gc.last_opponent", "volley-easy"]]);
  if (value !== null) saved.set(KEY, value);
  vi.stubGlobal("window", {
    localStorage: {
      getItem: (k: string) => saved.get(k) ?? null,
      setItem: (k: string, v: string) => void saved.set(k, v),
      removeItem: (k: string) => void saved.delete(k),
    },
  });
  return saved;
}

afterEach(() => vi.unstubAllGlobals());

describe("지운 회원의 보관 결과 정리", () => {
  const other = entry("other", "00000000-0000-4000-8000-000000000002");
  const guest = entry("guest", null);

  it("그 회원 것만 지우고 다른 회원과 게스트의 결과는 남긴다", () => {
    const saved = stubStorage(JSON.stringify([entry("a", MINE), other, entry("b", MINE, "other-game"), guest]));
    removeMemberResults(MINE);
    expect(JSON.parse(saved.get(KEY) ?? "")).toEqual([other, guest]);
  });

  it("게임을 주면 그 게임 것만 지운다", () => {
    const elsewhere = entry("b", MINE, "other-game");
    const saved = stubStorage(JSON.stringify([entry("a", MINE), elsewhere]));
    removeMemberResults(MINE, "volleyball");
    expect(JSON.parse(saved.get(KEY) ?? "")).toEqual([elsewhere]);
  });

  it("남는 결과가 없으면 항목 자체를 지운다", () => {
    const saved = stubStorage(JSON.stringify([entry("a", MINE)]));
    removeMemberResults(MINE);
    expect([...saved.keys()]).toEqual(["gc.last_opponent"]);
  });

  it.each([null, "{잘못된 값", '{"a":1}', "[null]"])("보관 결과가 없거나 읽을 수 없으면(%s) 그대로 둔다", (value) => {
    const saved = stubStorage(value);
    expect(() => removeMemberResults(MINE)).not.toThrow();
    expect(saved.get(KEY) ?? null).toBe(value);
  });

  it("저장소를 못 써도 실패하지 않는다", () => {
    vi.stubGlobal("window", {
      get localStorage() {
        throw new Error("blocked");
      },
    });
    expect(() => removeMemberResults(MINE)).not.toThrow();
  });
});
