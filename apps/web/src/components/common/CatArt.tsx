// 캐릭터 그림(팀 Figma에서 내보낸 SVG, public/art/LICENSE.md). 게임 밖 화면에서만 쓴다.
// 게임 화면 Canvas 그림은 게임 코어 히트박스에 맞춰 따로 그린다(src/game/renderer.ts).
import Image from "next/image";

import { aiCatArt } from "@/lib/ai-cat-art";
import type { Opponent } from "@/lib/api/types";

/** 상대가 없으면(불러오는 중, 오류) 기본 그림을 그린다. */
export function AiCatArt({ opponent, name, size = 96 }: { opponent: Opponent | null; name: string; size?: number }) {
  return <Image src={aiCatArt(opponent)} alt={name} width={size} height={size} />;
}

export function PlayerCatArt({ size = 96, alt = "내 고양이" }: { size?: number; alt?: string }) {
  return <Image src="/art/player-cat-stand.svg" alt={alt} width={size} height={size} />;
}
