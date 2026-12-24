// 가데이터 모드에서 경기를 하지 않고 R-01을 볼 때 쓰는 끝난 경기. 화면 값은 결과 저장 예시(openapi.yaml)에서 온다.
import type { FinishedMatch } from "@/screens/play/use-match";

import type { User } from "../api/types";

export function mockFinishedMatch(user: User | null): FinishedMatch {
  return {
    outcome: null,
    save: {
      match_id: "00000000-0000-4000-8000-000000000000",
      owner: user ? "member" : "guest",
      user_id: user?.user_id ?? null,
      body: {
        end_reason: "completed",
        rules_version: 0,
        replay: { game_id: "volleyball", version: 0, rules_version: 0, seed: 0, inputs: "" },
      },
    },
  };
}
