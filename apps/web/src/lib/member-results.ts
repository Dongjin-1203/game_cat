// 기록·계정을 지운 회원의 보관 결과를 브라우저에서도 지운다.
// 보관 결과(`gc.pending_results`)는 아직 서버에 저장하지 못한 경기 결과다. 지운 경기라 다시 보내도 404다.
const PENDING_RESULTS_KEY = "gc.pending_results";

interface StoredResult {
  game_id?: unknown;
  user_id?: unknown;
}

/** `gameId`를 주면 그 게임 것만 지운다. 게스트와 다른 회원의 결과는 그대로 둔다. */
export function removeMemberResults(userId: string, gameId?: string): void {
  try {
    const text = window.localStorage.getItem(PENDING_RESULTS_KEY);
    if (text === null) return;
    const saved: unknown = JSON.parse(text);
    if (!Array.isArray(saved)) return;
    const isDeleted = (entry: StoredResult | null) =>
      entry?.user_id === userId && (gameId === undefined || entry.game_id === gameId);
    const kept = saved.filter((entry: StoredResult | null) => !isDeleted(entry));
    if (kept.length === 0) window.localStorage.removeItem(PENDING_RESULTS_KEY);
    else if (kept.length < saved.length) window.localStorage.setItem(PENDING_RESULTS_KEY, JSON.stringify(kept));
  } catch {
    // 저장소를 못 쓰거나 읽을 수 없는 값이면 지울 결과도 없다. 서버 삭제는 이미 끝났다.
  }
}
