"use client";

// P-01 개인정보 처리방침. 정적 문서라 API를 쓰지 않는다. 본문은 policy.tsx에 있다.
import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { useApp } from "@/components/app/AppProvider";
import { Button } from "@/components/ui/button";

import { PageHeader, Panel, SectionTitle } from "../layout";
import { Blank, POLICY_INTRO, POLICY_SECTIONS, policyLinkClass } from "./policy";
import { goToPreviousScreen } from "./previous-screen";

const TOP_ID = "privacy-top";

export function PrivacyDocument({ onBack }: { onBack: () => void }) {
  return (
    <article id={TOP_ID} tabIndex={-1} className="flex max-w-3xl flex-col gap-6 break-keep wrap-anywhere outline-none">
      <div className="flex flex-col items-start gap-4">
        <Button size="sm" variant="outline" onClick={onBack}>
          ← 뒤로 가기
        </Button>
        <PageHeader
          title="개인정보 처리방침"
          subtitle={
            <>
              시행일 <Blank name="시행일" />
            </>
          }
        />
      </div>

      <div className="flex flex-col gap-3 text-body-1">{POLICY_INTRO}</div>

      <Panel asChild className="gap-3 p-5">
        <nav aria-labelledby="privacy-toc">
          <p id="privacy-toc" className="m-0 font-display text-heading-2">
            목차
          </p>
          <ol className="m-0 flex list-decimal flex-col gap-2 pl-6 text-body-2">
            {POLICY_SECTIONS.map((section) => (
              <li key={section.id}>
                <a href={`#${section.id}`} className={policyLinkClass}>
                  {section.title}
                </a>
              </li>
            ))}
          </ol>
        </nav>
      </Panel>

      {POLICY_SECTIONS.map((section, index) => (
        <section key={section.id} aria-labelledby={section.id} className="flex flex-col gap-3 border-t-2 pt-6 text-body-1">
          <div>
            {/* 목차로 이동하면 제목에 포커스가 가서 키보드·화면 읽기 프로그램이 이어서 읽는다 */}
            <SectionTitle id={section.id} tabIndex={-1} className="scroll-mt-6 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
              {index + 1}. {section.title}
            </SectionTitle>
            {section.basis && <p className="mt-1 mb-0 text-caption-1 text-muted-foreground">{section.basis}</p>}
          </div>
          {section.body}
        </section>
      ))}

      <div className="flex flex-wrap items-center justify-between gap-3 border-t-2 pt-6">
        {/* 변경 이력은 첫 버전이라 없다(2단계에서는 비활성) */}
        <Button size="sm" variant="outline" disabled>
          이전 처리방침 보기
        </Button>
        <a href={`#${TOP_ID}`} className={`text-label-1 ${policyLinkClass}`}>
          맨 위로 이동
        </a>
      </div>
    </article>
  );
}

export function PrivacyScreen() {
  const { href } = useApp();
  const router = useRouter();

  // 항목 주소(/privacy#cookies)로 바로 들어오면 본문이 브라우저의 앵커 이동보다 늦게 그려지므로 한 번 직접 옮긴다.
  useEffect(() => {
    const target = document.getElementById(window.location.hash.slice(1));
    if (!target) return;
    target.scrollIntoView();
    target.focus({ preventScroll: true });
    // 웹 글꼴이 적용되면 앞 항목의 높이가 바뀌므로 위치를 다시 맞춘다.
    let active = true;
    void document.fonts.ready.then(() => active && target.scrollIntoView());
    return () => {
      active = false;
    };
  }, []);

  return <PrivacyDocument onBack={() => goToPreviousScreen(() => router.push(href("/")))} />;
}
