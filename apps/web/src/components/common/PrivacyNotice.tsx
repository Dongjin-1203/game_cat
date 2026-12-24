// 개인정보 안내 문구(H-01, L-01)와 처리방침(P-01) 링크. 문구는 오너 승인본이므로 임의로 바꾸지 않는다.
import Link from "next/link";

export const PRIVACY_PATH = "/privacy";

interface PrivacyNoticeProps {
  /** 처리방침 주소. 화면에서는 `href(PRIVACY_PATH)`를 넘긴다. */
  href: string;
}

const linkClass =
  "text-foreground underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

/** H-01: 경기 기록을 어디에 쓰는지 알린다. */
export function MatchRecordNotice({ href }: PrivacyNoticeProps) {
  return (
    <>
      경기 기록은 순위와 검증에 쓰고, 누구 것인지 알 수 없게 바꾼 사본만 AI 학습에 씁니다.{" "}
      <Link href={href} prefetch={false} className={linkClass}>
        개인정보 처리방침
      </Link>
    </>
  );
}

/** L-01: 로그인 정보 처리를 알린다. 저장 전 경기 결과 위에 창이 뜰 수 있어 링크는 새 탭으로 연다. */
export function LoginPrivacyNotice({ href }: PrivacyNoticeProps) {
  return (
    <>
      로그인하면{" "}
      <Link href={href} prefetch={false} target="_blank" title="새 탭에서 열림" className={linkClass}>
        개인정보 처리방침
      </Link>
      에 따라 로그인 정보를 처리합니다.
    </>
  );
}
