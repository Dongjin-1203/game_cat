"use client";

// S-01 전적(회원) / S-02 전적(게스트·회원 빈 상태).
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import { PlayerCatArt } from "@/components/common/CatArt";
import {
  DifficultyBadge,
  LoadError,
  LoadingBlock,
  NO_KEYBOARD_MESSAGE,
  OutcomeBadgeView,
  Skeleton,
} from "@/components/common";
import { Button } from "@/components/ui/Button";
import { Table, type TableColumn } from "@/components/ui/Table";
import type { MatchResultFilter, MyMatchItem } from "@/lib/api/types";
import { formatDateTime, formatDelta, isTimeLimitForfeit, outcomeBadge } from "@/lib/format";
import { useApiQuery } from "@/lib/use-api-query";

import { StatCards, StatCardsSkeleton } from "../StatCards";
import styles from "../screen.module.css";
import records from "./records.module.css";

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

function QuickPlayButton({ size = "md" }: { size?: "md" | "lg" }) {
  const quick = useQuickPlay();
  return (
    <Button size={size} onClick={quick.play} aria-disabled={quick.disabled || undefined}>
      빠른 대전
    </Button>
  );
}

function GuestRecords() {
  const { client, openLogin } = useApp();
  const loadGuest = useCallback(() => client.getGuestSummary(), [client]);
  const guest = useApiQuery(loadGuest);
  const count = guest.state.status === "success" ? guest.state.data.match_count : 0;
  return (
    <div className={`${styles.panel} ${records.empty}`}>
      <PlayerCatArt size={120} alt="" />
      <p className={records.emptyTitle}>전적은 로그인하면 저장돼요</p>
      {count > 0 && <p className={styles.caption}>게스트로 한 경기 {count}판은 로그인할 때 계정으로 옮겨집니다</p>}
      <Button onClick={() => openLogin()}>구글로 로그인</Button>
    </div>
  );
}

function MatchTable({ items, filter }: { items: MyMatchItem[]; filter: MatchResultFilter }) {
  const { href } = useApp();
  const columns: TableColumn<MyMatchItem>[] = [
    { key: "started_at", header: "날짜·시간", width: 150, render: (row) => formatDateTime(row.started_at) },
    {
      key: "opponent",
      header: "상대",
      render: (row) => (
        <span className={styles.row}>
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
        <span className={styles.row}>
          <OutcomeBadgeView outcome={outcomeBadge(row.result, row.status)} />
          {isTimeLimitForfeit(row.status, row.record.survived_ms) && <span className={styles.caption}>30분 종료</span>}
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
          <Link className={records.replayLink} href={href(`/records/${row.match_id}/replay`)}>
            리플레이
          </Link>
        ) : (
          <span className={styles.caption} title="리플레이가 없거나 보관 기간이 지났어요">
            없음
          </span>
        ),
    },
  ];
  return (
    <Table
      caption="내 경기 목록"
      columns={columns}
      rows={items}
      rowKey={(row) => row.match_id}
      emptyMessage={filter === "all" ? "아직 경기가 없어요" : "이 조건의 경기가 없어요"}
    />
  );
}

function MemberRecords() {
  const { client, handleAuthError } = useApp();
  const [filter, setFilter] = useState<MatchResultFilter>("all");
  const [extra, setExtra] = useState<{ items: MyMatchItem[]; cursor: string | null; loading: boolean } | null>(null);
  const loadStats = useCallback(() => client.getMyStats(), [client]);
  const loadMatches = useCallback(() => client.listMyMatches({ result: filter }), [client, filter]);
  const stats = useApiQuery(loadStats);
  const matches = useApiQuery(loadMatches);

  useEffect(() => {
    if (stats.state.status === "error") handleAuthError(stats.state.error);
    if (matches.state.status === "error") handleAuthError(matches.state.error);
  }, [handleAuthError, matches.state, stats.state]);

  // 필터·시나리오가 바뀌면 "더 보기"로 붙인 목록을 버린다.
  // (함수를 useState에 그대로 넣으면 초기화 함수로 불리므로 객체로 감싼다)
  const [extraKey, setExtraKey] = useState({ load: loadMatches });
  if (extraKey.load !== loadMatches) {
    setExtraKey({ load: loadMatches });
    setExtra(null);
  }

  const noMatches =
    stats.state.status === "success" && stats.state.data.rated_match_count === 0 && filter === "all";

  if (noMatches) {
    return (
      <div className={`${styles.panel} ${records.empty}`}>
        <PlayerCatArt size={120} alt="" />
        <p className={records.emptyTitle}>아직 경기가 없어요. 첫 판을 해 보세요</p>
        <QuickPlayButton />
      </div>
    );
  }

  const firstPage = matches.state.status === "success" ? matches.state.data : null;
  const items = [...(firstPage?.items ?? []), ...(extra?.items ?? [])];
  const nextCursor = extra ? extra.cursor : (firstPage?.next_cursor ?? null);

  const loadMore = async () => {
    if (!nextCursor) return;
    setExtra((prev) => ({ items: prev?.items ?? [], cursor: nextCursor, loading: true }));
    try {
      const page = await client.listMyMatches({ result: filter, cursor: nextCursor });
      setExtra((prev) => ({ items: [...(prev?.items ?? []), ...page.items], cursor: page.next_cursor, loading: false }));
    } catch {
      setExtra((prev) => ({ items: prev?.items ?? [], cursor: nextCursor, loading: false }));
    }
  };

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

      <section className={styles.panel} aria-label="경기 목록">
        <div className={records.toolbar}>
          <div className={styles.segmented} role="group" aria-label="결과 필터">
            {FILTERS.map((f) => (
              <button
                key={f.value}
                type="button"
                className={styles.chip}
                aria-pressed={filter === f.value}
                onClick={() => setFilter(f.value)}
              >
                {f.label}
              </button>
            ))}
          </div>
        </div>
        {matches.state.status === "loading" && (
          <LoadingBlock>
            <div className={records.skeletonRows}>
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
            <div className={styles.moreRow}>
              <span className={styles.caption}>
                {stats.state.status === "success" && `전체 ${stats.state.data.rated_match_count}경기 중 ${items.length}경기 표시`}
              </span>
              {nextCursor && (
                <Button variant="outline" size="sm" onClick={loadMore} loading={extra?.loading}>
                  더 보기
                </Button>
              )}
            </div>
          </>
        )}
      </section>
    </>
  );
}

export function RecordsScreen() {
  const { isMember, hasKeyboard } = useApp();
  return (
    <div className={styles.page}>
      <div className={styles.pageHeader}>
        <h1 className={styles.title}>내 전적</h1>
        {isMember && (
          <div className={styles.actionColumn}>
            <QuickPlayButton />
            {!hasKeyboard && <span className={styles.caption}>{NO_KEYBOARD_MESSAGE}</span>}
          </div>
        )}
      </div>
      {isMember ? <MemberRecords /> : <GuestRecords />}
    </div>
  );
}

