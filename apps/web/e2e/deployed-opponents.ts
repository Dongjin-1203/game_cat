import { readFileSync } from "node:fs";
import path from "node:path";

import type { BrowserContext } from "@playwright/test";

interface ManifestModel {
  id: string;
  name: string;
  tagline: string;
  difficulty: string;
  elo: number | null;
}

/**
 * openapi.yaml 예시에는 상대가 둘뿐이라 2×2 팝업을 검사할 수 없다.
 * 검사 브라우저 안에서만 가데이터의 상대 목록을 배포 manifest의 네 상대로 바꾼다(제품 코드는 그대로다).
 */
export async function withDeployedOpponents(context: BrowserContext) {
  const file = path.join(import.meta.dirname, "../public/models/manifest.json");
  const { models } = JSON.parse(readFileSync(file, "utf-8")) as { models: ManifestModel[] };
  await context.addInitScript((deployed) => {
    const clone = window.structuredClone.bind(window);
    window.structuredClone = ((value: unknown) => {
      const copy = clone(value) as { items?: { tagline?: string }[] };
      const base = copy?.items?.[0];
      if (base?.tagline === undefined) return copy;
      copy.items = deployed.map(({ id, name, tagline, difficulty, elo }) => ({ ...base, opponent_id: id, name, tagline, difficulty, elo }));
      return copy;
    }) as typeof structuredClone;
  }, models);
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
