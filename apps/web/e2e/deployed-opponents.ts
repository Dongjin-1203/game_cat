import { readFileSync } from "node:fs";
import path from "node:path";

import type { BrowserContext } from "@playwright/test";

interface ManifestModel {
  id: string;
  name: string;
  tagline: string;
  /** 없으면 서버처럼 opponent_id를 대신 쓴다. */
  character_key?: string;
  difficulty: string;
  elo: number | null;
}

/**
 * openapi.yaml 예시에는 상대가 둘뿐이라 2×2 팝업을 검사할 수 없다.
 * 검사 브라우저 안에서만 가데이터의 상대 목록을 배포 manifest의 네 상대로 바꾼다(제품 코드는 그대로다).
 * `characterKeys`를 주면 manifest 대신 그 값을 쓴다(상대 순서대로, null이면 키가 없는 manifest).
 */
export async function withDeployedOpponents(context: BrowserContext, characterKeys?: (string | null)[]) {
  const file = path.join(import.meta.dirname, "../public/models/manifest.json");
  const { models } = JSON.parse(readFileSync(file, "utf-8")) as { models: ManifestModel[] };
  const opponents = models.map(({ id, name, tagline, character_key, difficulty, elo }, i) => ({
    opponent_id: id,
    name,
    tagline,
    character_key: (characterKeys ? characterKeys[i] : character_key) ?? id,
    difficulty,
    elo,
  }));
  await context.addInitScript((deployed) => {
    const clone = window.structuredClone.bind(window);
    window.structuredClone = ((value: unknown) => {
      const copy = clone(value) as { items?: { tagline?: string }[] };
      const base = copy?.items?.[0];
      if (base?.tagline === undefined) return copy;
      copy.items = deployed.map((opponent) => ({ ...base, ...opponent }));
      return copy;
    }) as typeof structuredClone;
  }, opponents);
}

/** 가데이터 회원의 닉네임을 바꾼다(검사 브라우저 안에서만). */
export async function withNickname(context: BrowserContext, nickname: string) {
  await context.addInitScript((name) => {
    const clone = window.structuredClone.bind(window);
    window.structuredClone = ((value: unknown) => {
      const copy = clone(value) as { user?: { nickname?: string | null }; nickname?: string | null };
      if (copy?.user?.nickname) copy.user.nickname = name;
      if (copy?.nickname) copy.nickname = name;
      return copy;
    }) as typeof structuredClone;
  }, nickname);
}
