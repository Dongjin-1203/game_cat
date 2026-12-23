// 빠른 대전의 "마지막으로 고른 상대"를 이 브라우저에 기억한다(상대 ID만, 계정 정보는 담지 않는다).
const KEY = "gc.last_opponent";
const EVENT = "gc:last-opponent";

export function getLastOpponent(): string | null {
  try {
    return window.localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function setLastOpponent(opponentId: string): void {
  try {
    window.localStorage.setItem(KEY, opponentId);
    window.dispatchEvent(new Event(EVENT));
  } catch {
    // 저장소를 못 쓰면 첫 판 상대로 시작한다.
  }
}

export function subscribeLastOpponent(callback: () => void): () => void {
  window.addEventListener(EVENT, callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener(EVENT, callback);
    window.removeEventListener("storage", callback);
  };
}
