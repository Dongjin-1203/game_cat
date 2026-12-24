import { type BrowserContext, expect, test } from "@playwright/test";

import { botInput, init, isTerminal, makeReplay, packInputs, step } from "../../../packages/game-core-ts/src/index.ts";

const MATCH_ID = "c7a4e210-0000-4000-8000-000000001001";
const MAX_TICKS = 108_000;

/** 봇끼리 둔 합성 경기. `ticks`에서 멈추면 포기한 경기가 된다. */
function botMatch(seed: number, levels: [number, number], ticks = MAX_TICKS) {
  const state = init(seed);
  const inputs: number[] = [];
  const points: number[] = [];
  while (!isTerminal(state) && inputs.length < ticks) {
    const before = state.score[0] + state.score[1];
    const pair = [botInput(state, 0, levels[0]), botInput(state, 1, levels[1])] as const;
    inputs.push(packInputs(...pair));
    step(state, ...pair);
    if (state.score[0] + state.score[1] > before) points.push(inputs.length);
  }
  const completed = isTerminal(state);
  const [user_score, ai_score] = state.score;
  const won = completed && user_score > ai_score;
  const survived_ms = Math.round((inputs.length * 1000) / 60);
  return {
    match: { status: completed ? "completed" : "forfeit", result: won ? "win" : "loss", record: { won, survived_ms, user_score, ai_score } },
    replay: { frames: inputs.length, point_frames: points, replay: makeReplay(seed, inputs) },
  };
}

/** 검사 브라우저 안에서만 가데이터의 한 경기를 바꾼다. 전적 목록과 리플레이에 같은 결과를 넣는다. */
async function withMatch(context: BrowserContext, played: ReturnType<typeof botMatch>) {
  await context.addInitScript(({ id, match, replay }) => {
    const clone = window.structuredClone.bind(window);
    window.structuredClone = ((value: unknown) => {
      const copy = clone(value) as { match_id?: string; replay?: unknown; items?: { match_id?: string }[] };
      if (copy?.match_id === id && copy.replay) Object.assign(copy, match, replay);
      const row = copy?.items?.find((item) => item.match_id === id);
      if (row) Object.assign(row, match);
      return copy;
    }) as typeof structuredClone;
  }, { id: MATCH_ID, ...played });
}

const cases = [
  { name: "win", word: "승", note: "", status: "completed", play: () => botMatch(3, [1, 0]) },
  { name: "loss", word: "패", note: "", status: "completed", play: () => botMatch(2, [0, 1]) },
  { name: "forfeit", word: "포기", note: "", status: "forfeit", play: () => botMatch(2, [0, 1], 6000) },
  { name: "time-limit", word: "포기", note: "30분 종료", status: "forfeit", play: () => botMatch(1, [1, 1]) },
];

for (const { name, word, note, status, play } of cases) {
  test(`전적과 리플레이가 같은 결과를 보인다: ${word} ${note}`, async ({ page, context }, info) => {
    const played = play();
    expect(played.match.status).toBe(status);
    await withMatch(context, played);
    const { user_score: mine, ai_score: theirs } = played.match.record;

    await page.goto("/records?as=member");
    const row = page.getByRole("row").filter({ has: page.locator(`a[href*="${MATCH_ID}"]`) });
    await expect(row.getByRole("cell").nth(2)).toHaveText(`${word}${note}`);
    await expect(row).toContainText(`${mine} : ${theirs}`);

    await row.getByRole("link", { name: "리플레이" }).click();
    await expect(page.getByText(/^최종/)).toHaveText(`최종 ${mine} : ${theirs} ${word}${note && ` · ${note}`}`);
    await expect(page.getByLabel("지금 점수 0 대 0")).toBeVisible();
    // 끝으로 옮기면 지금 점수가 최종 점수와 같다
    await page.getByLabel("재생 위치").focus();
    await page.keyboard.press("End");
    await expect(page.getByLabel(`지금 점수 ${mine} 대 ${theirs}`)).toBeVisible();

    if (process.env.E2E_SHOTS && info.project.name === "wide") {
      await page.screenshot({ path: `${process.env.E2E_SHOTS}/web-74-v01-${name}.png`, animations: "disabled" });
    }
  });
}
