// 캐릭터 그림(팀 Figma에서 내보낸 SVG, public/art/LICENSE.md). 게임 밖 화면에서만 쓴다.
// 게임 화면 Canvas 그림은 게임 코어(#29) 히트박스에 맞춰 따로 그린다.
import Image from "next/image";

import type { Difficulty } from "@/lib/api/types";

const AI_ART: Record<Difficulty, string> = {
  easy: "/art/ai-cat-easy.svg",
  normal: "/art/ai-cat-normal.svg",
  hard: "/art/ai-cat-hard.svg",
  champion: "/art/ai-cat-champion.svg",
};

export function AiCatArt({ difficulty, name, size = 96 }: { difficulty: Difficulty; name: string; size?: number }) {
  return <Image src={AI_ART[difficulty]} alt={name} width={size} height={size} />;
}

export function PlayerCatArt({ size = 96, alt = "내 고양이" }: { size?: number; alt?: string }) {
  return <Image src="/art/player-cat-stand.svg" alt={alt} width={size} height={size} />;
}
