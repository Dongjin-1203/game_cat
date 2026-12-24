"use client";

// 개인정보 처리방침(P-01) 공통 링크. 모든 화면 하단(SiteFooter)과, 하단을 가리는 창(G-02, R-01, L-02) 안에 둔다.
import Link from "next/link";
import { usePathname } from "next/navigation";

import { useApp } from "@/components/app/AppProvider";
import { cn } from "@/lib/utils";

const PRIVACY_HREF = "/privacy";

/** 경기 화면에서는 진행 중이거나 저장 전인 경기를 잃지 않게 새 탭으로 연다. 다른 곳에서도 새 탭이 필요하면 newTab을 준다. */
export function PrivacyLink({ className, newTab = false }: { className?: string; newTab?: boolean }) {
  const { href } = useApp();
  const pathname = usePathname();
  const opensNewTab = newTab || pathname.startsWith("/play");
  return (
    <Link
      href={href(PRIVACY_HREF)}
      prefetch={false}
      {...(opensNewTab ? { target: "_blank", title: "새 탭에서 열림" } : {})}
      aria-current={pathname === PRIVACY_HREF ? "page" : undefined}
      className={cn(
        "text-label-2 font-bold text-foreground underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        className,
      )}
    >
      개인정보 처리방침
    </Link>
  );
}

/** 모든 화면 하단 공통 영역. 루트 레이아웃에 한 번만 둔다. */
export function SiteFooter() {
  return (
    <footer className="flex justify-center border-t-2 px-4 py-4 max-md:py-3.5">
      <PrivacyLink className="text-label-1" />
    </footer>
  );
}
