"use client";

// 공통 레이아웃: 화면 폭 전체의 상단 간판(로고, 홈·전적·리더보드 탭, 로그인)과 본문. 좁은 화면은 로고와 탭 아이콘 + 작은 글자다.
import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { DropdownMenu } from "radix-ui";
import type { ReactNode } from "react";

import { useApp } from "@/components/app/AppProvider";
import { PlayerCatArt } from "@/components/common/CatArt";
import { Button } from "@/components/ui/button";
import { ACCOUNT_PATH } from "@/lib/account-path";
import { cn } from "@/lib/utils";

import { PawIcon, TrophyIcon, VolleyballIcon } from "./SignIcons";

const focusRing = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring";

const menuItemClass =
  "flex h-11 cursor-pointer items-center rounded-md px-3 text-label-1 text-foreground no-underline outline-none data-highlighted:bg-muted data-highlighted:outline-2 data-highlighted:outline-ring";

const NAV = [
  { href: "/", label: "홈", Icon: PawIcon },
  { href: "/records", label: "전적", Icon: VolleyballIcon },
  { href: "/leaderboard", label: "리더보드", Icon: TrophyIcon },
] as const;

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname.startsWith(href);
}

/** 간판 오른쪽 끝: 게스트는 "로그인", 회원은 내 고양이 얼굴과 닉네임(누르면 계정 관리·로그아웃 메뉴). */
function SignAccount() {
  const { href, session, status, user } = useApp();
  const router = useRouter();

  // 확인하기 전에 "로그인"을 보이면 회원에게 단추가 잠깐 나왔다 사라진다. 자리만 잡아 둔다.
  if (status === "checking") return <span className="h-11 w-24 max-md:w-17" role="status" aria-label="로그인 상태 확인 중" />;
  if (!user) {
    return (
      <Button variant="outline" onClick={session.openLogin} className="h-11 px-6 max-md:px-3">
        로그인
      </Button>
    );
  }
  const nickname = user.nickname ?? "닉네임 정하기 전";
  const logout = () => {
    session.logout();
    router.push(href("/"));
  };
  return (
    <DropdownMenu.Root>
      <DropdownMenu.Trigger
        className={cn(
          "flex h-13 max-w-60 min-w-11 cursor-pointer items-center gap-2 rounded-lg px-2 text-primary-foreground",
          "max-md:w-17 max-md:flex-col max-md:justify-center max-md:gap-0.5 max-md:px-0",
          focusRing,
        )}
      >
        {/* 서 있는 고양이 그림에서 얼굴만 보이게 자른다 */}
        <span className="relative size-9 shrink-0 overflow-hidden rounded-full border-2 bg-card max-md:size-7" aria-hidden="true">
          <span className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 [&_img]:max-w-none">
            <PlayerCatArt size={52} alt="" />
          </span>
        </span>
        <span className="max-w-full min-w-0 truncate text-label-1 font-bold max-md:text-caption-1">
          <span className="sr-only">내 계정 </span>
          {nickname}
        </span>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="end" sideOffset={8} className="z-40 min-w-36 rounded-lg border-2 bg-popover p-1 shadow-sm">
          <DropdownMenu.Item asChild className={menuItemClass}>
            <Link href={href(ACCOUNT_PATH)}>계정 관리</Link>
          </DropdownMenu.Item>
          <DropdownMenu.Item onSelect={logout} className={menuItemClass}>
            로그아웃
          </DropdownMenu.Item>
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

function Signboard() {
  const pathname = usePathname();
  const { href } = useApp();
  return (
    <header className="border-b-3 bg-primary text-primary-foreground">
      <div className="mx-auto flex h-signboard max-w-content items-center justify-between px-10 max-lg:px-6 max-md:h-signboard-narrow max-md:px-3">
        <Link
          href={href("/")}
          aria-label="고양이 오락실 한판하냥, 홈으로"
          className={cn("flex shrink-0 items-center gap-2.5 rounded-lg font-display whitespace-nowrap no-underline", focusRing)}
        >
          <Image src="/art/logo.svg" alt="" width={56} height={56} className="max-md:size-11" />
          <span className="flex items-center gap-2 max-lg:hidden">
            <span className="text-[24px] leading-8">고양이 오락실</span>
            <span className="text-[14px] leading-5">한판하냥</span>
          </span>
        </Link>
        <nav aria-label="주 메뉴">
          <ul className="m-0 flex list-none gap-3 p-0 max-md:gap-1">
            {NAV.map(({ href: path, label, Icon }) => (
              <li key={path}>
                <Link
                  href={href(path)}
                  aria-current={isActive(pathname, path) ? "page" : undefined}
                  className={cn(
                    "flex h-13 items-center justify-center gap-2 rounded-lg border-2 border-transparent px-5 font-display text-[18px] leading-[26px] whitespace-nowrap no-underline",
                    "max-md:w-15 max-md:flex-col max-md:gap-0.5 max-md:px-0 max-md:font-sans max-md:text-caption-1 max-md:leading-4 max-md:font-medium",
                    "aria-[current=page]:border-border aria-[current=page]:bg-card aria-[current=page]:text-foreground max-md:aria-[current=page]:font-bold",
                    focusRing,
                  )}
                >
                  <Icon />
                  {label}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        <SignAccount />
      </div>
    </header>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  // 홈은 경기 무대가 화면 폭을 다 쓰므로 본문 여백을 스스로 둔다.
  const fullBleed = usePathname() === "/";
  return (
    <div className="flex flex-1 flex-col">
      <Signboard />
      <main className={cn("w-full flex-1", !fullBleed && "mx-auto max-w-content px-10 py-8 max-lg:px-6 max-md:px-4 max-md:py-5")}>
        {children}
      </main>
    </div>
  );
}
