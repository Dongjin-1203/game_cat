import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { newAccount } from "./stack/synthetic-google";

// API가 거절하는 닉네임 예약어를 서버 코드에서 그대로 읽는다(목록을 테스트에 따로 적지 않는다).
function reservedWords(): string[] {
  const source = readFileSync(new URL("../../api/src/game_cat_api/routers/me.py", import.meta.url), "utf-8");
  const tuple = source.match(/^RESERVED_WORDS = \(([^)]*)\)/m);
  if (!tuple) throw new Error("RESERVED_WORDS not found in me.py");
  return [...tuple[1].matchAll(/"([^"]+)"/g)].map((m) => m[1].toLowerCase());
}

test("e2e 합성 닉네임에 예약어가 섞이지 않는다(#118)", () => {
  const words = reservedWords();
  expect(words).toContain("ai");
  const bad: string[] = [];
  for (let i = 0; i < 20_000; i += 1) {
    const { nickname } = newAccount();
    const key = nickname.toLowerCase();
    if (!/^[가-힣a-z0-9]{2,12}$/.test(key) || words.some((w) => key.includes(w))) bad.push(nickname);
  }
  expect(bad.slice(0, 5)).toEqual([]);
});
