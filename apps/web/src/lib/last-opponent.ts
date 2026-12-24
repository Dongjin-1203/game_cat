// 마지막으로 고른 상대를 이 기기에 기억한다(상대 ID만, 계정 정보는 담지 않는다). H-01 무대와 "빠른 대전"이 함께 쓴다.
const KEY = "gc.last_opponent";
const EVENT = "gc:last-opponent";

// 저장소를 못 쓰는 브라우저에서도 이 탭에서는 고른 상대를 유지한다.
let memory: string | null = null;

export function getLastOpponent(): string | null {
  try {
    return window.localStorage.getItem(KEY) ?? memory;
  } catch {
    return memory;
  }
}

export function setLastOpponent(opponentId: string): void {
  memory = opponentId;
  try {
    window.localStorage.setItem(KEY, opponentId);
  } catch {
    // 저장하지 못하면 다음 접속 때 첫 판 상대로 시작한다.
  }
  window.dispatchEvent(new Event(EVENT));
}

export function subscribeLastOpponent(callback: () => void): () => void {
  window.addEventListener(EVENT, callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener(EVENT, callback);
    window.removeEventListener("storage", callback);
  };
}
