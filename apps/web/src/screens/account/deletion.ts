// 기록 삭제·계정 삭제의 문구. 지워지는 것과 남는 것은 openapi.yaml(deleteMyMatches, deleteMe)의 범위를 따른다.
import { DeletionUnconfirmedError, failureMessage, OtherOwnerError } from "@/lib/api/failure";
import { isApiError } from "@/lib/api/types";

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
/** 처리방침 6항 "삭제해도 남는 것"과 같은 내용이다. 함께 고친다. 정하지 않은 기간은 처리방침에 빈칸으로 둔다. */
const KEPT = [
  "서버 접속 기록(IP 주소, 경기 번호)",
  "요청 제한용 IP 주소와 요청 횟수",
  "백업에 들어 있는 기록",
  "문의 메일과 처리 기록(처리를 마친 뒤 1년)",
  "AI 상대의 Elo",
];
export const TRAINING_COPY_NOTE = "AI 학습용 사본은 지금 만들지 않습니다.";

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

/** 401은 여기 오지 않는다(로그인 만료 안내가 맡는다). */
export function deletionFailureMessage(error: unknown): string {
  if (error instanceof OtherOwnerError) return "다른 계정으로 로그인되어 있어 삭제하지 않았어요. 창을 닫고 계정을 확인해 주세요";
  if (error instanceof DeletionUnconfirmedError) {
    return "삭제됐는지 확인하지 못했어요. 새로 고침해서 계정과 기록이 남아 있는지 확인해 주세요";
  }
  // 404·422는 같은 요청을 다시 보내도 같다. 열어 둔 화면이 옛 버전일 때 난다.
  if (isApiError(error, "NOT_FOUND") || isApiError(error, "VALIDATION_ERROR")) {
    return "삭제하지 못했어요. 새로 고침한 뒤 다시 시도해 주세요";
  }
  return failureMessage(error, "삭제하지 못했어요. 다시 시도해 주세요");
}
