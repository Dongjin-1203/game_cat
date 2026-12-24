// P-01 "뒤로 가기". 목차를 누르면 같은 화면이 방문 기록에 쌓이므로, 기록을 거슬러 처리방침이 아닌 마지막 화면을 찾는다.

export interface HistoryEntryLike {
  key: string;
  url: string | null;
}

/** 지금 위치보다 앞선 기록 중 다른 화면(경로가 다른) 항목. 없으면 null. */
export function findPreviousScreen<Entry extends HistoryEntryLike>(entries: readonly Entry[], currentIndex: number): Entry | null {
  const pathOf = (entry: Entry | undefined) => (entry?.url ? new URL(entry.url).pathname : null);
  const currentPath = pathOf(entries[currentIndex]);
  for (let i = currentIndex - 1; i >= 0; i -= 1) {
    const path = pathOf(entries[i]);
    if (path !== null && path !== currentPath) return entries[i];
  }
  return null;
}

interface NavigationLike {
  entries: () => HistoryEntryLike[];
  currentEntry: { index: number } | null;
  traverseTo: (key: string) => unknown;
}

/** 이전 화면으로 간다. 이 사이트 안의 이전 화면이 없으면(새 탭, 주소 직접 입력) goHome을 부른다. */
export function goToPreviousScreen(goHome: () => void) {
  // Navigation API가 없는 옛 브라우저에서는 홈으로 보낸다.
  const navigation = (window as unknown as { navigation?: NavigationLike }).navigation;
  const previous = navigation?.currentEntry ? findPreviousScreen(navigation.entries(), navigation.currentEntry.index) : null;
  if (navigation && previous) navigation.traverseTo(previous.key);
  else goHome();
}
