// 브라우저 저장소(localStorage) 감싸개. 저장소를 못 쓰는 브라우저에서도 이 탭에서는 값을 유지한다.
export interface KeyValueStore {
  get(key: string): string | null;
  set(key: string, value: string): void;
  remove(key: string): void;
}

export function createBrowserStore(): KeyValueStore {
  // 저장소에 쓰지 못한 값만 여기에 둔다.
  const memory = new Map<string, string>();
  return {
    get(key) {
      if (memory.has(key)) return memory.get(key) ?? null;
      try {
        return window.localStorage.getItem(key);
      } catch {
        return null;
      }
    },
    set(key, value) {
      try {
        window.localStorage.setItem(key, value);
        memory.delete(key);
      } catch {
        memory.set(key, value);
      }
    },
    remove(key) {
      memory.delete(key);
      try {
        window.localStorage.removeItem(key);
      } catch {
        // 저장소를 못 쓰면 지울 것도 없다.
      }
    },
  };
}
