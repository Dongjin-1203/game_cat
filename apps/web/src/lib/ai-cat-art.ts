// AI 고양이 그림 고르기(public/art/LICENSE.md). 서버의 character_key로 고른다.
// manifest에 character_key가 없으면 서버가 opponent_id를 대신 내보낸다. 모르는 키는 난이도로, 난이도도 모르면 기본 그림으로 대신한다.
import type { Opponent } from "./api/types";

const DEFAULT_ART = "/art/ai-cat-easy.svg";

const BY_CHARACTER = new Map<string, string>([
  ["kitten", DEFAULT_ART],
  ["trainee", "/art/ai-cat-normal.svg"],
  ["veteran", "/art/ai-cat-hard.svg"],
  ["champion", "/art/ai-cat-champion.svg"],
]);

const CHARACTER_BY_DIFFICULTY = new Map<string, string>([
  ["easy", "kitten"],
  ["normal", "trainee"],
  ["hard", "veteran"],
  ["champion", "champion"],
]);

export function aiCatArt(opponent: Pick<Opponent, "character_key" | "difficulty"> | null): string {
  if (!opponent) return DEFAULT_ART;
  return (
    BY_CHARACTER.get(opponent.character_key) ??
    BY_CHARACTER.get(CHARACTER_BY_DIFFICULTY.get(opponent.difficulty) ?? "") ??
    DEFAULT_ART
  );
}
