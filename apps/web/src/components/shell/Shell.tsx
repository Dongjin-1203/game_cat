"use client";

// 데스크톱 1440 기준 왼쪽 메뉴(248) + 상단바(64). 메뉴: 홈, 전적, 리더보드.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useCallback } from "react";

import { useApp } from "@/components/app/AppProvider";
import { GuestBadge } from "@/components/common";
import { Button } from "@/components/ui/button";
import { useApiQuery } from "@/lib/use-api-query";
import { cn } from "@/lib/utils";

const focusRing = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

const NAV = [
  { href: "/", label: "홈" },
  { href: "/records", label: "전적" },
  { href: "/leaderboard", label: "리더보드" },
] as const;

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}

function TopbarAccount() {
  const { client, isMember, openLogin, updateQuery } = useApp();
  const loadMe = useCallback(() => client.getMe(), [client]);
  const loadStats = useCallback(() => client.getMyStats(), [client]);
  const me = useApiQuery(loadMe, isMember);
  const stats = useApiQuery(loadStats, isMember);

  if (!isMember) {
    return (
      <div className="flex items-center gap-2">
        <GuestBadge />
        <Button size="sm" onClick={() => openLogin()}>
          구글로 로그인
        </Button>
      </div>
    );
  }
  const nickname = me.state.status === "success" ? me.state.data.nickname : null;
  const nicknameLabel = me.state.status !== "success" ? "" : (nickname ?? "닉네임 정하기 전");
  const elo = stats.state.status === "success" ? stats.state.data.elo : null;
  return (
    <div className="flex items-center gap-2">
      <span className="size-7 rounded-full border-2 bg-secondary" aria-hidden="true" />
      <span className="text-label-1 font-bold">{nicknameLabel}</span>
      {elo !== null && <span className="text-caption-1 text-muted-foreground max-md:hidden">Elo {elo}</span>}
      <Button size="sm" variant="ghost" onClick={() => updateQuery({ as: null, state: null, dialog: null })}>
        로그아웃
      </Button>
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { href } = useApp();
  const current = NAV.find((item) => isActive(pathname, item.href));

  return (
    // 모바일(375): 왼쪽 메뉴를 위로 접는다(LB-M은 내용만 보인다)
    <div className="grid min-h-screen grid-cols-[var(--spacing-sidebar)_minmax(0,1fr)] max-md:grid-cols-[minmax(0,1fr)] max-md:grid-rows-[auto_1fr]">
      <nav
        className="flex flex-col gap-6 border-r-2 bg-card px-4 py-5 max-md:flex-row max-md:items-center max-md:gap-3 max-md:overflow-x-auto max-md:border-r-0 max-md:border-b-2 max-md:py-3"
        aria-label="주 메뉴"
      >
        <Link href={href("/")} className={cn("inline-flex items-center gap-2 font-display text-headline-1 font-normal no-underline", focusRing)}>
          <span className="size-6 rounded-sm bg-foreground" aria-hidden="true" />
          Volley Cat
        </Link>
        <ul className="m-0 flex list-none flex-col gap-1 p-0 max-md:flex-row">
          {NAV.map((item) => (
            <li key={item.href}>
              <Link
                href={href(item.href)}
                className={cn(
                  "block rounded-md px-3 py-2 text-label-1 text-muted-foreground no-underline",
                  "aria-[current=page]:bg-muted aria-[current=page]:font-bold aria-[current=page]:text-foreground",
                  focusRing,
                )}
                aria-current={current?.href === item.href ? "page" : undefined}
              >
                {item.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <div className="flex min-w-0 flex-col">
        <header className="flex h-topbar items-center justify-between border-b-2 bg-card px-6 max-md:px-4">
          <span className="text-label-1 text-muted-foreground max-md:hidden">{current?.label ?? ""}</span>
          <TopbarAccount />
        </header>
        <main className="w-full max-w-content flex-1 px-6 py-8 max-md:px-4 max-md:py-5">{children}</main>
      </div>
    </div>
  );
}
