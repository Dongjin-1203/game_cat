import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { LoginPrivacyNotice, MatchRecordNotice, PRIVACY_PATH } from "./PrivacyNotice";

const cases = [
  {
    name: "H-01",
    component: MatchRecordNotice,
    text: "경기 기록은 순위와 검증에 쓰고, 누구 것인지 알 수 없게 바꾼 사본만 AI 학습에 씁니다. 개인정보 처리방침",
  },
  {
    name: "L-01",
    component: LoginPrivacyNotice,
    text: "로그인하면 개인정보 처리방침에 따라 로그인 정보를 처리합니다.",
  },
];

describe.each(cases)("$name 개인정보 안내", ({ component, text }) => {
  const html = renderToStaticMarkup(createElement(component, { href: PRIVACY_PATH }));

  it("승인된 문구를 그대로 보여 준다", () => {
    expect(html.replace(/<[^>]+>/g, "")).toBe(text);
  });

  it("처리방침 글자가 /privacy로 이어진다", () => {
    expect(html).toMatch(/<a [^>]*href="\/privacy"[^>]*>개인정보 처리방침<\/a>/);
  });
});
