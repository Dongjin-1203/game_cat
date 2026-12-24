// 아직 서버에 저장되지 않은 경기 결과(front-requests 4-2 "보관 결과"). 보내기 전에 먼저 넣고,
// 저장되거나 다시 보내도 소용없는 응답(404, 409, 422)을 받으면 지운다. 나머지는 24시간까지 둔다.
// 누구 경기인지 회원 ID나 게스트 표시로 적어 두고, 그 주인일 때만 보낸다(session.ts). 닉네임·이메일·토큰은 담지 않는다.
import type { MatchResultRequest } from "./api/types";
import type { KeyValueStore } from "./browser-store";

export const PENDING_RESULTS_KEY = "gc.pending_results";

/** 경기를 시작했을 때의 주인 종류. */
export type MatchOwner = "member" | "guest";

/** 서버의 제출 기한(경기 시작 뒤 24시간)이 지나면 다시 보낼 수 없다. */
const KEEP_MS = 24 * 60 * 60 * 1000;

/** 회원 경기면 그 회원의 `user_id`, 게스트 경기면 null. */
export interface MatchOwnerRef {
  owner: MatchOwner;
  user_id: string | null;
}

export interface PendingResult extends MatchOwnerRef {
  game_id: string;
  match_id: string;
  body: MatchResultRequest;
  /** ISO 8601 */
  saved_at: string;
  /** 429를 받았을 때 `Retry-After`가 끝나는 시각(ISO 8601). 새로 고쳐도 그 전에는 다시 보내지 않는다. */
  retry_at?: string;
}

function isPendingResult(value: unknown): value is PendingResult {
  if (typeof value !== "object" || value === null) return false;
  const entry = value as Partial<PendingResult>;
  return (
    typeof entry.match_id === "string" &&
    typeof entry.saved_at === "string" &&
    (entry.owner === "member" ? typeof entry.user_id === "string" : entry.owner === "guest" && entry.user_id === null) &&
    typeof entry.body === "object" &&
    entry.body !== null
  );
}

export class PendingResults {
  constructor(private readonly store: KeyValueStore) {}

  /** 볼 때마다 기한이 지났거나 읽을 수 없는 결과를 저장소에서도 지운다. */
  list(): PendingResult[] {
    const text = this.store.get(PENDING_RESULTS_KEY);
    if (text === null) return [];
    let saved: unknown;
    try {
      saved = JSON.parse(text);
    } catch {
      saved = null;
    }
    const oldest = Date.now() - KEEP_MS;
    const entries = (Array.isArray(saved) ? saved : []).filter(isPendingResult).filter((entry) => Date.parse(entry.saved_at) > oldest);
    if (!Array.isArray(saved) || entries.length !== saved.length) this.write(entries);
    return entries;
  }

  put(entry: PendingResult): void {
    this.write([...this.list().filter((e) => e.match_id !== entry.match_id), entry]);
  }

  remove(matchId: string): void {
    this.write(this.list().filter((e) => e.match_id !== matchId));
  }

  find(matchId: string): PendingResult | null {
    return this.list().find((e) => e.match_id === matchId) ?? null;
  }

  private write(entries: PendingResult[]): void {
    if (entries.length === 0) this.store.remove(PENDING_RESULTS_KEY);
    else this.store.set(PENDING_RESULTS_KEY, JSON.stringify(entries));
  }
}
