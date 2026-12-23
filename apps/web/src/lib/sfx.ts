// 효과음 5개(타격, 득점, 점프, 승리, 패배). 파일 출처와 라이선스는 public/sfx/LICENSE.md.
// 게임 화면(타격·득점·점프)은 게임 코어(#29)가 붙을 때 부른다. 지금은 R-01이 승리·패배를 부른다.
export const SFX = {
  hit: "/sfx/hit.wav",
  score: "/sfx/score.wav",
  jump: "/sfx/jump.wav",
  win: "/sfx/win.wav",
  lose: "/sfx/lose.wav",
} as const;

export type SfxName = keyof typeof SFX;

/** 소리를 한 번 낸다. 브라우저가 자동 재생을 막으면 조용히 넘어간다(소리는 필수 정보가 아니다). */
export function playSfx(name: SfxName, volume = 0.6): void {
  if (typeof Audio === "undefined") return;
  const audio = new Audio(SFX[name]);
  audio.volume = volume;
  audio.play().catch(() => {});
}
