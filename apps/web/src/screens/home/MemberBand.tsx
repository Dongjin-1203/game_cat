"use client";

// H-01 회원 영역. 게스트는 로그인 안내, 회원은 S-01 지표를 점수판 한 줄로 줄여 보인다.
import { useCallback } from "react";

import { useApp } from "@/components/app/AppProvider";
import { useMemberQuery } from "@/components/app/use-member-query";
import { LoadError, LoadingBlock, Skeleton } from "@/components/common";
import { Button } from "@/components/ui/button";

import { Panel } from "../layout";
import { statItems } from "../StatCards";

const bandClass = "rounded-lg bg-foreground px-7 py-[18px] text-card max-md:p-5";

function GuestBand() {
  const { session } = useApp();
  return (
    <div className={`${bandClass} flex items-center justify-between gap-4 max-md:flex-col max-md:items-stretch max-md:gap-3.5`}>
      <p className="m-0 text-[18px] leading-[26px] font-bold max-md:text-body-2">로그인하면 내 Elo와 전적이 저장돼요</p>
      {/* 어두운 바탕이라 이 단추만 포커스 링이 흰색이고 그림자가 없다 */}
      <Button variant="outline" size="lg" onClick={session.openLogin} className="px-7 text-body-2 font-medium shadow-none focus-visible:outline-card">
        구글로 로그인
      </Button>
    </div>
  );
}

function BandLoading() {
  return (
    <div className={bandClass}>
      <LoadingBlock>
        <Skeleton height={48} className="opacity-20" />
      </LoadingBlock>
    </div>
  );
}

function BandError({ onRetry }: { onRetry: () => void }) {
  return (
    <Panel>
      <LoadError onRetry={onRetry} />
    </Panel>
  );
}

function MemberScoreboard() {
  const { client } = useApp();
  const loadStats = useCallback(() => client.getMyStats(), [client]);
  const { state, retry } = useMemberQuery(loadStats);
  if (state.status === "error") return <BandError onRetry={retry} />;
  if (state.status === "loading") return <BandLoading />;
  return (
    <dl className={`${bandClass} m-0 grid grid-cols-4 gap-4 text-center max-md:gap-2 max-md:px-3`}>
      {statItems(state.data).map((item) => (
        <div key={item.label} className="flex flex-col">
          <dt className="text-caption-1">{item.label}</dt>
          <dd className="m-0 font-display text-heading-1 font-normal break-keep max-md:text-body-1">{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function MemberBand() {
  const { session, status } = useApp();
  return (
    <section aria-label="내 기록" className="mx-auto w-full max-w-content px-10 pt-5 pb-8 max-lg:px-6 max-md:px-4 max-md:pb-6">
      {status === "checking" && <BandLoading />}
      {status === "unknown" && <BandError onRetry={session.check} />}
      {status === "guest" && <GuestBand />}
      {status === "member" && <MemberScoreboard />}
    </section>
  );
}
