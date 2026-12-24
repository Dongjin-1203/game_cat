"use client";

// S-01 전적(회원) / S-02 전적(게스트·회원 빈 상태).
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import { useExpiredLogin, useMemberQuery } from "@/components/app/use-member-query";
import { PlayerCatArt } from "@/components/common/CatArt";
import {
  DifficultyBadge,
  FilterChips,
  LoadError,
  LoadingBlock,
  MoreButton,
  NO_KEYBOARD_MESSAGE,
  OutcomeBadgeView,
  Skeleton,
} from "@/components/common";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { Button } from "@/components/ui/button";
import type { MatchResultFilter, MyMatchItem } from "@/lib/api/types";
import { formatDateTime, formatDelta, isTimeLimitForfeit, outcomeBadge, TIME_LIMIT_NOTE } from "@/lib/format";
import { useApiQuery, usePagedQuery } from "@/lib/use-api-query";

import { ActionColumn, Caption, MoreRow, Page, PageHeader, Panel } from "../layout";
import { StatCards, StatCardsSkeleton } from "../StatCards";

const emptyClass = "items-center gap-3 px-6 py-10 text-center";
const emptyTitleClass = "m-0 font-display text-heading-2";

const FILTERS: { value: MatchResultFilter; label: string }[] = [
  { value: "all", label: "전체" },
  { value: "win", label: "승" },
  { value: "loss", label: "패" },
];

function useQuickPlay() {
  const { hasKeyboard, href } = useApp();
  const router = useRouter();
  return {
    disabled: !hasKeyboard,
    play: () => hasKeyboard && router.push(href("/play")),
  };
}

function QuickPlayButton() {
  const quick = useQuickPlay();
  return (
    <Button onClick={quick.play} aria-disabled={quick.disabled || undefined}>
      빠른 대전
    </Button>
  );
}

function GuestRecords() {
  const { client, session } = useApp();
  const loadGuest = useCallback(() => client.getGuestSummary(), [client]);
  const guest = useApiQuery(loadGuest);
  const count = guest.state.status === "success" ? guest.state.data.match_count : 0;
  return (
    <Panel className={emptyClass}>
      <PlayerCatArt size={120} alt="" />
      <p className={emptyTitleClass}>전적은 로그인하면 저장돼요</p>
      {count > 0 && <p className="m-0 text-caption-1 text-muted-foreground">게스트로 한 경기 {count}판은 로그인할 때 계정으로 옮겨집니다</p>}
      <Button onClick={session.openLogin}>구글로 로그인</Button>
    </Panel>
  );
}

function MatchTable({ items, filter }: { items: MyMatchItem[]; filter: MatchResultFilter }) {
  const { href } = useApp();
  const columns: DataTableColumn<MyMatchItem>[] = [
    { key: "started_at", header: "날짜·시간", width: 150, render: (row) => formatDateTime(row.started_at) },
    {
      key: "opponent",
      header: "상대",
      render: (row) => (
        <span className="flex items-center gap-2">
          {row.opponent.name}
          <DifficultyBadge difficulty={row.opponent.difficulty} />
        </span>
      ),
    },
    {
      key: "result",
      header: "결과",
      width: 120,
      render: (row) => (
        <span className="flex items-center gap-2">
          <OutcomeBadgeView outcome={outcomeBadge(row.result, row.status)} />
          {isTimeLimitForfeit(row.status, row.record.survived_ms) && <Caption>{TIME_LIMIT_NOTE}</Caption>}
        </span>
      ),
    },
    { key: "record", header: "점수", width: 90, render: (row) => `${row.record.user_score} : ${row.record.ai_score}` },
    { key: "elo_delta", header: "Elo 변화", width: 90, render: (row) => formatDelta(row.elo_delta) },
    {
      key: "replay_available",
      header: "리플레이",
      width: 110,
      render: (row) =>
        row.replay_available ? (
          <Button asChild size="sm" variant="outline" className="rounded-lg shadow-xs">
            <Link href={href(`/records/${row.match_id}/replay`)}>리플레이</Link>
          </Button>
        ) : (
          <Caption title="리플레이가 없거나 보관 기간이 지났어요">없음</Caption>
        ),
    },
  ];
  return (
    <DataTable
      caption="내 경기 목록"
      columns={columns}
      rows={items}
      rowKey={(row) => row.match_id}
      emptyMessage={filter === "all" ? "아직 경기가 없어요" : "이 조건의 경기가 없어요"}
    />
  );
}

function MemberRecords() {
  const { client } = useApp();
  const [filter, setFilter] = useState<MatchResultFilter>("all");
  const loadStats = useCallback(() => client.getMyStats(), [client]);
  const loadMatches = useCallback((cursor: string | null) => client.listMyMatches({ result: filter, cursor }), [client, filter]);
  const stats = useMemberQuery(loadStats);
  const matches = usePagedQuery(loadMatches);
  const { items, more } = matches;
  useExpiredLogin(matches.state.error ?? more.error);

  const noMatches =
    stats.state.status === "success" && stats.state.data.rated_match_count === 0 && filter === "all";

  if (noMatches) {
    return (
      <Panel className={emptyClass}>
        <PlayerCatArt size={120} alt="" />
        <p className={emptyTitleClass}>아직 경기가 없어요. 첫 판을 해 보세요</p>
        <QuickPlayButton />
      </Panel>
    );
  }

  return (
    <>
      {stats.state.status === "success" ? (
        <StatCards stats={stats.state.data} />
      ) : stats.state.status === "error" ? (
        <LoadError onRetry={stats.retry} />
      ) : (
        <LoadingBlock>
          <StatCardsSkeleton />
        </LoadingBlock>
      )}

      <Panel asChild>
      <section aria-label="경기 목록">
        <div className="flex justify-between border-b p-4">
          <FilterChips label="결과 필터" options={FILTERS} value={filter} onChange={setFilter} />
        </div>
        {matches.state.status === "loading" && (
          <LoadingBlock>
            <div className="flex flex-col gap-3 p-4">
              {[0, 1, 2, 3, 4].map((i) => (
                <Skeleton key={i} height={28} />
              ))}
            </div>
          </LoadingBlock>
        )}
        {matches.state.status === "error" && <LoadError onRetry={matches.retry} />}
        {matches.state.status === "success" && (
          <>
            <MatchTable items={items} filter={filter} />
            <MoreRow>
              <Caption>
                {stats.state.status === "success" && `전체 ${stats.state.data.rated_match_count}경기 중 ${items.length}경기 표시`}
              </Caption>
              <MoreButton more={more} />
            </MoreRow>
          </>
        )}
      </section>
      </Panel>
    </>
  );
}

export function RecordsScreen() {
  const { isMember, hasKeyboard, session, status } = useApp();
  return (
    <Page>
      <PageHeader
        title="내 전적"
        actions={
          isMember && (
            <ActionColumn>
              <QuickPlayButton />
              {!hasKeyboard && <Caption>{NO_KEYBOARD_MESSAGE}</Caption>}
            </ActionColumn>
          )
        }
      />
      {status === "checking" && (
        <LoadingBlock>
          <StatCardsSkeleton />
        </LoadingBlock>
      )}
      {status === "unknown" && <LoadError onRetry={session.check} />}
      {status === "guest" && <GuestRecords />}
      {status === "member" && <MemberRecords />}
    </Page>
  );
}

