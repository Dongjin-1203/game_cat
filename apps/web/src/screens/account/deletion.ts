// 기록 삭제·계정 삭제의 문구와 실행. 지워지는 것과 남는 것은 openapi.yaml(deleteMyMatches, deleteMe)의 범위를 따른다.
import type { ApiClient } from "@/lib/api/mock-client";
import { GAME_ID, isApiError } from "@/lib/api/types";
import { removeMemberResults } from "@/lib/member-results";

export type DeletionKind = "records" | "account";

interface DeletionCopy {
  /** 화면의 단추와 확인 창의 실행 단추 */
  action: string;
  summary: string;
  title: string;
  removed: string[];
  kept: string[];
}

const RECORDS = [
  "원본 리플레이(다시 보기)",
  "경기 기록(아직 저장하지 못한 결과 포함)",
  "계정으로 옮긴 게스트 기록",
  "전적과 Elo",
  "리더보드 항목",
];
const KEPT = ["누구의 경기인지 알 수 없게 만든 AI 학습용 사본", "AI 상대의 Elo"];

export const DELETION_COPY: Record<DeletionKind, DeletionCopy> = {
  records: {
    action: "기록 삭제",
    summary: "Volley Cat 경기 기록과 전적을 모두 지웁니다. 계정과 닉네임은 남습니다.",
    title: "기록을 삭제할까요?",
    removed: RECORDS,
    kept: ["계정과 닉네임", ...KEPT],
  },
  account: {
    action: "계정 삭제",
    summary: "모든 게임의 기록과 회원 정보를 지우고 로그아웃합니다.",
    title: "계정을 삭제할까요?",
    removed: ["회원 정보(닉네임 포함)", "모든 기기의 로그인 상태", ...RECORDS],
    kept: KEPT,
  },
};

/** 서버에서 지운 다음 이 브라우저에 남은 그 회원의 결과도 지운다. 서버가 실패하면 브라우저 것도 그대로 둔다. */
export async function runDeletion(kind: DeletionKind, client: ApiClient, userId: string): Promise<void> {
  if (kind === "records") {
    await client.deleteMyMatches({ confirm: true });
    removeMemberResults(userId, GAME_ID);
  } else {
    await client.deleteMe({ confirm: true });
    removeMemberResults(userId);
  }
}

/** 401은 여기 오지 않는다(로그인 만료 안내가 맡는다). */
export function deletionFailureMessage(error: unknown): string {
  if (isApiError(error, "RATE_LIMITED")) return "잠시 후 다시 시도해 주세요";
  // 404·422는 같은 요청을 다시 보내도 같다. 열어 둔 화면이 옛 버전일 때 난다.
  if (isApiError(error, "NOT_FOUND") || isApiError(error, "VALIDATION_ERROR")) {
    return "삭제하지 못했어요. 새로 고침한 뒤 다시 시도해 주세요";
  }
  return "삭제하지 못했어요. 다시 시도해 주세요";
}
