// 게임 화면 자리 표시. 코트·네트·고양이·공은 게임 코어(#29)가 붙으면 Canvas로 그린다.
// 그때 그림은 코어 히트박스(몸통 원 하나)에 맞춘다. 지금은 자리 표시 도형만 둔다.
import play from "./play.module.css";

export function CourtPlaceholder({ note }: { note: string }) {
  return (
    <div className={play.court} role="img" aria-label="게임 코트 자리 표시">
      <span className={play.courtNote}>{note}</span>
      <span className={play.ball} />
      <span className={play.net} />
      <span className={`${play.cat} ${play.catLeft}`}>나 고양이</span>
      <span className={`${play.cat} ${play.catRight}`}>AI 고양이</span>
      <span className={play.floor} />
    </div>
  );
}
