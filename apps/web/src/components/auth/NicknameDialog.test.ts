import { createElement, type ReactNode } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

import { AppProvider } from "@/components/app/AppProvider";

import { NicknameDialog } from "./AuthDialogs";

const location = vi.hoisted(() => ({ pathname: "/", query: "" }));

vi.mock("next/navigation", () => ({
  usePathname: () => location.pathname,
  useRouter: () => ({ push: () => {}, replace: () => {} }),
  useSearchParams: () => new URLSearchParams(location.query),
}));
// Radix Dialog는 포털이라 서버 렌더에 나오지 않는다. 열린 창의 내용만 그린다.
vi.mock("@/components/common/Modal", () => ({
  Modal: ({ open, children }: { open: boolean; children: ReactNode }) => (open ? children : null),
}));

function render(pathname: string, query: string) {
  Object.assign(location, { pathname, query });
  return renderToStaticMarkup(createElement(AppProvider, null, createElement(NicknameDialog)));
}

describe("L-02 닉네임 창", () => {
  it("창 안에 처리방침 링크가 있고 새 탭으로 연다", () => {
    const link = render("/", "as=new_member").match(/<a [^>]*>개인정보 처리방침<\/a>/)?.[0];
    expect(link).toContain('href="/privacy?as=new_member"');
    expect(link).toContain('target="_blank"');
  });

  it("계정 화면에서는 저절로 열리지 않아 닉네임 전 회원도 계정을 지울 수 있다", () => {
    expect(render("/account", "as=new_member")).toBe("");
  });

  it("처리방침 화면에서는 저절로 열려 본문을 가리지 않는다", () => {
    expect(render("/privacy", "as=new_member")).toBe("");
    expect(render("/records", "as=new_member")).toContain("시작하기");
  });
});
