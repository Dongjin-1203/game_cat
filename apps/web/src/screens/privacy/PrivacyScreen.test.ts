import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";

import { PENDING_RESULTS_KEY, type PendingResult } from "@/lib/pending-results";
import { LOGGED_OUT_KEY } from "@/lib/session";

import { findPreviousScreen } from "./previous-screen";
import { PrivacyDocument } from "./PrivacyScreen";

const html = renderToStaticMarkup(createElement(PrivacyDocument, { onBack: () => {} }));
const text = (value: string) => value.replace(/<[^>]+>/g, "");

const TITLES = [
  "개인정보를 처리하는 목적",
  "처리하는 개인정보 항목",
  "처리와 보유 기간",
  "파기 절차와 방법",
  "제3자 제공, 처리 위탁, 국외 이전",
  "안전성 확보 조치",
  "쿠키 설치·운영과 거부",
  "만 14세 미만 아동의 개인정보",
  "개인정보 보호책임자와 문의처",
  "처리방침 변경과 시행일",
];

describe("P-01 개인정보 처리방침", () => {
  it("h1 하나와 정해진 순서의 h2 10개를 보여 준다", () => {
    expect([...html.matchAll(/<h1[^>]*>(.*?)<\/h1>/g)].map((m) => text(m[1]))).toEqual(["개인정보 처리방침"]);
    const headings = [...html.matchAll(/<h2[^>]*>(.*?)<\/h2>/g)].map((m) => text(m[1]));
    expect(headings).toEqual(TITLES.map((title, i) => `${i + 1}. ${title}`));
    expect(html).not.toMatch(/<h[3-6]/);
  });

  it("목차 링크가 순서대로 같은 이름의 항목 제목을 가리킨다", () => {
    const nav = html.match(/<nav[^>]*>.*?<\/nav>/)?.[0] ?? "";
    const links = [...nav.matchAll(/<a href="#([^"]+)"[^>]*>(.*?)<\/a>/g)];
    expect(links.map((m) => m[2])).toEqual(TITLES);
    links.forEach(([, id], i) => {
      const heading = html.match(new RegExp(`<h2[^>]*id="${id}"[^>]*>(.*?)</h2>`));
      expect(text(heading?.[1] ?? "")).toBe(`${i + 1}. ${TITLES[i]}`);
    });
  });

  it("id가 겹치지 않고 맨 위로 링크가 이어진다", () => {
    const ids = [...html.matchAll(/ id="([^"]+)"/g)].map((m) => m[1]);
    expect(new Set(ids).size).toBe(ids.length);
    const top = html.match(/<a href="#([^"]+)"[^>]*>맨 위로 이동<\/a>/)?.[1];
    expect(ids).toContain(top);
  });

  it("빈칸은 모두 【빈칸: 항목명】으로 보인다", () => {
    const blanks = [...text(html).matchAll(/【([^】]*)】/g)].map((m) => m[1]);
    expect(blanks.every((name) => /^빈칸: .+/.test(name))).toBe(true);
    expect(new Set(blanks.map((name) => name.replace("빈칸: ", "")))).toEqual(
      new Set([
        "시행일",
        "운영자 이름",
        "요청 제한 기록 보유 기간",
        "접속 기록 보유 기간",
        "맡는 곳",
        "맡기는 일",
        "국외 이전 내용",
        "문의 메일",
        "운영 환경의 안전조치",
        "보호책임자 이름",
        "전화번호",
      ]),
    );
  });

  it("표마다 같은 내용의 카드가 있다", () => {
    const tables = [...html.matchAll(/<table[^>]*>.*?<\/table>/g)].map((m) => m[0]);
    const cards = [...html.matchAll(/<ul aria-label="([^"]+)"[^>]*>(.*?)<\/ul>/g)];
    expect(tables).toHaveLength(4);
    expect(cards).toHaveLength(4);
    tables.forEach((table, i) => {
      expect(text(table.match(/<caption[^>]*>.*?<\/caption>/)?.[0] ?? "")).toBe(cards[i][1]);
      const cells = [...table.matchAll(/<(?:td|th)[^>]*(?:scope="row"|data-slot="table-cell")[^>]*>(.*?)<\/(?:td|th)>/g)];
      expect([...cards[i][2].matchAll(/<dd[^>]*>(.*?)<\/dd>/g)].map((m) => text(m[1]))).toEqual(cells.map((m) => text(m[1])));
    });
  });

  it("브라우저 저장 공간에 두는 항목을 모두 알리고, 보관한 경기 결과의 기간을 적는다", () => {
    const keys = [...html.matchAll(/<code>(gc\.[a-z_]+)<\/code>/g)].map((m) => m[1]);
    expect(keys).toEqual(["gc.last_opponent", PENDING_RESULTS_KEY, LOGGED_OUT_KEY]);
    expect(text(html)).toContain("보관 기간은 24시간");
    expect(text(html)).toContain("보낼 계정을 확인하려고 회원 ID도 함께 저장합니다");
  });

  it("보관한 경기 결과에 들어 있는 값을 빠짐없이 적는다", () => {
    // 보관 값에 칸을 더하면 여기서 타입 오류가 나, 처리방침 문구도 함께 고치게 한다.
    const described: Record<Exclude<keyof PendingResult, "body"> | keyof PendingResult["body"], string> = {
      game_id: "게임 종류",
      match_id: "경기 번호",
      owner: "회원·게스트 구분",
      user_id: "회원 ID",
      replay: "조작 입력",
      rules_version: "경기 조건",
      end_reason: "끝난 이유",
      saved_at: "보관한 시각",
      retry_at: "다시 보낼 시각",
    };
    const paragraph = text(html.match(/<p[^>]*>(?:(?!<\/p>).)*gc\.pending_results.*?<\/p>/)?.[0] ?? "");
    for (const phrase of Object.values(described)) expect(paragraph).toContain(phrase);
  });

  it("게스트 정보는 계정으로 옮기면 바로 지운다고 적고, 남지 않는 옮긴 기록은 적지 않는다", () => {
    expect(text(html)).toContain("로그인해서 기록을 계정으로 옮기면 바로 지웁니다");
    expect(text(html)).not.toContain("옮겨 간 회원 번호");
    const retention = html.match(/<table[^>]*>(?:(?!<\/table>).)*보유 기간.*?<\/table>/)?.[0] ?? "";
    expect(text(retention)).toContain(
      "마지막 경기 뒤 60일. 게스트 정보는 로그인해서 기록을 계정으로 옮기면 바로 지웁니다",
    );
  });

  it("AI 학습용 사본은 지금 만들지 않는다고 1항에서 한 번만 알린다", () => {
    const all = text(html).replace(/\s+/g, " ");
    expect(all.match(/AI 학습용 사본/g)).toHaveLength(1);
    expect(all).toContain(
      "AI 학습용 사본은 지금 만들지 않습니다. 만들게 되면 누구 것인지 알아볼 수 없게 바꾼 사본만 쓰고, 미리 알려 드립니다.",
    );
    expect(all).not.toMatch(/사본을 만들어|누구의 경기인지 찾을 수/);
  });

  it("본문에서 번호로 가리키는 항목이 맞다", () => {
    const references = [...text(html).matchAll(/(\d+)번(의 기간|의 문의처|에서 설명)/g)].map((m) => [TITLES[Number(m[1]) - 1], m[2]]);
    expect(references).toEqual([
      ["처리하는 개인정보 항목", "에서 설명"],
      ["처리와 보유 기간", "의 기간"],
      ["개인정보 보호책임자와 문의처", "의 문의처"],
    ]);
    expect(text(html).match(/\d+번(?!호)/g)).toHaveLength(references.length);
  });

  it("이전 처리방침 보기는 비활성이다", () => {
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*>이전 처리방침 보기<\/button>/);
  });
});

describe("뒤로 가기", () => {
  const entry = (path: string, i: number) => ({ key: String(i), url: `http://localhost${path}` });

  it("목차 이동 기록을 건너뛰고 이전 화면을 찾는다", () => {
    const entries = ["/", "/records?as=member", "/privacy", "/privacy#items", "/privacy#cookies"].map(entry);
    expect(findPreviousScreen(entries, 4)?.key).toBe("1");
  });

  it("이전 화면이 없으면 null이다", () => {
    expect(findPreviousScreen(["/privacy", "/privacy#items"].map(entry), 1)).toBeNull();
    expect(findPreviousScreen([], -1)).toBeNull();
  });
});
