"use client";

// 데스크톱 1440 기준 왼쪽 메뉴(248) + 상단바(64). 메뉴: 홈, 전적, 리더보드.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useCallback } from "react";

import { useApp } from "@/components/app/AppProvider";
import { GuestBadge } from "@/components/common";
import { Button } from "@/components/ui/Button";
import { useApiQuery } from "@/lib/use-api-query";

import styles from "./Shell.module.css";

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
      <div className={styles.account}>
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
    <div className={styles.account}>
      <span className={styles.avatar} aria-hidden="true" />
      <span className={styles.nickname}>{nicknameLabel}</span>
      {elo !== null && <span className={styles.elo}>Elo {elo}</span>}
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
    <div className={styles.root}>
      <nav className={styles.sidebar} aria-label="주 메뉴">
        <Link href={href("/")} className={styles.logo}>
          <span className={styles.logoMark} aria-hidden="true" />
          Volley Cat
        </Link>
        <ul className={styles.navList}>
          {NAV.map((item) => (
            <li key={item.href}>
              <Link
                href={href(item.href)}
                className={styles.navItem}
                aria-current={current?.href === item.href ? "page" : undefined}
              >
                {item.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <div className={styles.main}>
        <header className={styles.topbar}>
          <span className={styles.crumb}>{current?.label ?? ""}</span>
          <TopbarAccount />
        </header>
        <main className={styles.content}>{children}</main>
      </div>
    </div>
  );
}
