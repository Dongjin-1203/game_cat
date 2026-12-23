"use client";

// H-01 홈: 인사말, 게스트 데이터 안내, 상대 고르기(4개), 회원 영역.
import { useRouter } from "next/navigation";
import { useCallback, useSyncExternalStore } from "react";

import { useApp } from "@/components/app/AppProvider";
import { AiCatArt } from "@/components/common/CatArt";
import {
  AlgorithmBadge,
  DifficultyBadge,
  LoadError,
  LoadingBlock,
  NO_KEYBOARD_MESSAGE,
  Notice,
  Skeleton,
} from "@/components/common";
import { Button } from "@/components/ui/button";
import type { Opponent } from "@/lib/api/types";
import { getLastOpponent, subscribeLastOpponent } from "@/lib/last-opponent";
import { useApiQuery } from "@/lib/use-api-query";

import { ActionColumn, Caption, Page, PageHeader, Panel, SectionTitle } from "../layout";
import { StatCards, StatCardsSkeleton } from "../StatCards";

const gridClass = "grid grid-cols-4 gap-4 max-lg:grid-cols-2";
const cardClass = "gap-2 p-4";

function OpponentCard({ opponent, onPlay, disabled }: { opponent: Opponent; onPlay: () => void; disabled: boolean }) {
  return (
    <Panel asChild className={cardClass}>
      <article>
        <div className="grid h-32 place-items-center rounded-md bg-muted">
          <AiCatArt difficulty={opponent.difficulty} name={opponent.name} size={104} />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="m-0 font-display text-headline-1">{opponent.name}</h3>
          <DifficultyBadge difficulty={opponent.difficulty} />
        </div>
        <p className="m-0 text-caption-1 text-muted-foreground">{opponent.tagline}</p>
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-label-2">{opponent.elo === null ? "Elo 배포 때 측정" : `Elo ${opponent.elo}`}</span>
          <AlgorithmBadge algorithm={opponent.algorithm} />
        </div>
        <Button variant="outline" onClick={onPlay} aria-disabled={disabled || undefined} className="mt-auto w-full">
          대전
        </Button>
      </article>
    </Panel>
  );
}

function OpponentSkeleton() {
  return (
    <LoadingBlock>
      <div className={gridClass}>
        {[0, 1, 2, 3].map((i) => (
          <Panel key={i} className={cardClass}>
            <Skeleton height={104} />
            <Skeleton width="60%" height={18} />
            <Skeleton width="90%" height={12} />
            <Skeleton height={40} />
          </Panel>
        ))}
      </div>
    </LoadingBlock>
  );
}

export function HomeScreen() {
  const { client, isMember, hasKeyboard, href, openLogin } = useApp();
  const router = useRouter();
  const loadOpponents = useCallback(() => client.listOpponents(), [client]);
  const loadMe = useCallback(() => client.getMe(), [client]);
  const loadStats = useCallback(() => client.getMyStats(), [client]);
  const opponents = useApiQuery(loadOpponents);
  const me = useApiQuery(loadMe, isMember);
  const stats = useApiQuery(loadStats, isMember);
  const lastOpponent = useSyncExternalStore(subscribeLastOpponent, getLastOpponent, () => null);

  const list = opponents.state.status === "success" ? opponents.state.data.items : [];
  // 빠른 대전: 마지막으로 고른 상대, 첫 판이면 가장 쉬운 상대(목록은 난이도 순).
  const quickTarget = list.find((o) => o.opponent_id === lastOpponent) ?? list[0];
  const play = (opponentId: string) => {
    if (!hasKeyboard) return;
    router.push(href(`/play?opponent=${encodeURIComponent(opponentId)}`));
  };

  const nickname = me.state.status === "success" ? me.state.data.nickname : null;
  const greeting = isMember && nickname ? `안녕하세요, ${nickname}님` : isMember ? "안녕하세요" : "안녕하세요, 게스트님";

  return (
    <Page>
      <PageHeader
        title={greeting}
        subtitle="고양이와 1:1 배구 한 판, 15점 먼저 내면 이겨요"
        actions={
        <ActionColumn>
          <Button
            size="lg"
            onClick={() => quickTarget && play(quickTarget.opponent_id)}
            aria-disabled={!hasKeyboard || !quickTarget || undefined}
          >
            빠른 대전
          </Button>
          <Caption>마지막 상대와 바로 시작 (첫 판: {list[0]?.name ?? "아기 고양이"})</Caption>
        </ActionColumn>
        }
      />

      {!hasKeyboard && (
        <p className="m-0 rounded-lg bg-muted px-4 py-3 text-label-1" role="note">
          {NO_KEYBOARD_MESSAGE}
        </p>
      )}

      {!isMember && (
        <Panel asChild className="px-4 py-3 text-label-2">
        <details>
          <summary className="flex cursor-pointer list-none justify-between gap-4 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
            <span>
              게스트 경기 리플레이는 AI 학습을 위해 로그인 전까지는 익명으로 수집됩니다. 로그인하면 전적이 저장되고
              지금까지 기록도 옮겨집니다.
            </span>
            <span className="shrink-0 underline">자세히</span>
          </summary>
          <p className="mt-2 mb-0 text-caption-1 text-muted-foreground">
            개인정보 처리방침 &quot;경기 리플레이&quot;: 수집 항목은 경기 입력 기록이고, AI 학습에 쓰며, 1년 보관합니다.
            삭제 요청은 처리방침에 적은 문의 메일로 받습니다.
          </p>
        </details>
        </Panel>
      )}

      <section className="flex flex-col gap-4" aria-labelledby="opponents-title">
        <SectionTitle id="opponents-title">상대 고르기</SectionTitle>
        {opponents.state.status === "loading" && <OpponentSkeleton />}
        {opponents.state.status === "error" && <LoadError onRetry={opponents.retry} />}
        {opponents.state.status === "success" &&
          (list.length === 0 ? (
            <Panel>
              <Notice title="지금 대전할 수 있는 상대가 없어요" />
            </Panel>
          ) : (
            <div className={gridClass}>
              {list.map((opponent) => (
                <OpponentCard
                  key={opponent.opponent_id}
                  opponent={opponent}
                  disabled={!hasKeyboard}
                  onPlay={() => play(opponent.opponent_id)}
                />
              ))}
            </div>
          ))}
      </section>

      <section className="flex flex-col gap-4" aria-label="내 기록">
        {isMember ? (
          stats.state.status === "success" ? (
            <StatCards stats={stats.state.data} />
          ) : stats.state.status === "error" ? (
            <LoadError onRetry={stats.retry} />
          ) : (
            <LoadingBlock>
              <StatCardsSkeleton />
            </LoadingBlock>
          )
        ) : (
          <Panel className="flex-row items-center justify-between gap-4 px-5 py-4 text-body-2">
            <span>로그인하면 여기에 내 Elo, 전적, 최근 경기가 보입니다</span>
            <Button variant="outline" onClick={() => openLogin()}>
              구글로 로그인
            </Button>
          </Panel>
        )}
      </section>
    </Page>
  );
}
