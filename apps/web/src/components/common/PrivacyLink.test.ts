import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppProvider } from "@/components/app/AppProvider";
import RootLayout from "@/app/layout";

const location = vi.hoisted(() => ({ pathname: "/", query: "" }));

vi.mock("next/navigation", () => ({
  usePathname: () => location.pathname,
  useRouter: () => ({ push: () => {}, replace: () => {} }),
  useSearchParams: () => new URLSearchParams(location.query),
}));
vi.mock("next/font/google", () => ({
  Bagel_Fat_One: () => ({ variable: "" }),
  Noto_Sans_KR: () => ({ variable: "" }),
}));

import { SiteFooter } from "./PrivacyLink";

function renderFooter(pathname: string, query = "") {
  Object.assign(location, { pathname, query });
  return renderToStaticMarkup(createElement(AppProvider, null, createElement(SiteFooter)));
}

describe("하단 공통 링크", () => {
  beforeEach(() => Object.assign(location, { pathname: "/", query: "" }));

  it("루트 레이아웃에 한 번 있어 모든 화면에 나온다", () => {
    const html = renderToStaticMarkup(createElement(RootLayout, null, createElement("main", null, "화면")));
    expect(html.match(/<footer/g)).toHaveLength(1);
    expect(html).toMatch(/<footer[^>]*><a [^>]*href="\/privacy"[^>]*>개인정보 처리방침<\/a><\/footer>/);
  });

  it.each(["/", "/records", "/leaderboard", "/records/1/replay"])("%s에서는 같은 탭으로 연다", (pathname) => {
    expect(renderFooter(pathname)).not.toContain("target=");
  });

  it("경기 화면에서는 새 탭으로 연다", () => {
    expect(renderFooter("/play")).toMatch(/target="_blank"/);
  });

  it("로그인 상태(가데이터)를 유지하고, 처리방침 화면에서는 현재 화면으로 표시한다", () => {
    const html = renderFooter("/privacy", "as=member");
    expect(html).toContain('href="/privacy?as=member"');
    expect(html).toContain('aria-current="page"');
  });
});
