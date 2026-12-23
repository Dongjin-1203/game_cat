"use client";

// LB-01 리더보드(회원) / LB-02 게스트 / LB-M 모바일 375.
import { useRouter } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import {
  AiBadge,
  DifficultyBadge,
  FilterChips,
  InlineNotice,
  LoadError,
  LoadingBlock,
  MeBadge,
  NO_KEYBOARD_MESSAGE,
  Skeleton,
} from "@/components/common";
import { DataTable, type DataTableColumn } from "@/components/common/DataTable";
import { Button } from "@/components/ui/button";
import type { LeaderboardFilter, LeaderboardMe, LeaderboardRow, MyStats } from "@/lib/api/types";
import { formatDate, formatDuration, formatDurationKo, formatRate } from "@/lib/format";
import { useApiQuery } from "@/lib/use-api-query";
import { cn } from "@/lib/utils";

import { Caption, MoreRow, Page, PageHeader, Panel } from "../layout";

const FILTERS: { value: LeaderboardFilter; label: string }[] = [
  { value: "all", label: "전체" },
  { value: "user", label: "유저" },
  { value: "ai", label: "AI" },
];

function RateBar({ rate, tone, label }: { rate: number | null; tone: "user" | "ai"; label: string }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span className="relative inline-block h-1.5 w-14 overflow-hidden rounded-full bg-muted" aria-hidden="true">
        <span
          className={cn("absolute inset-y-0 left-0 rounded-full", tone === "ai" ? "bg-secondary" : "bg-primary")}
          style={{ width: `${Math.round((rate ?? 0) * 100)}%` }}
        />
      </span>
      <Caption>{label}</Caption>
    </span>
  );
}

/** 표 한 행의 표시값. 유저 행과 AI 행을 같은 칸으로 맞춘다. */
interface RowView {
  key: string;
  rank: number;
  name: ReactNode;
  elo: number;
  record: ReactNode;
  survived: string;
  wonVsAi: string;
  deployed: string;
  action: ReactNode;
  isMe: boolean;
}

function toView(row: LeaderboardRow, playButton: (opponentId: string, name: string) => ReactNode): RowView {
  if (row.kind === "ai") {
    return {
      key: `ai-${row.ai.opponent_id}`,
      rank: row.rank,
      name: (
        <span className="flex items-center gap-2">
          <AiBadge />
          {row.ai.name}
          <DifficultyBadge difficulty={row.ai.difficulty} />
        </span>
      ),
      elo: row.elo,
      record: <RateBar rate={row.ai.user_win_rate} tone="ai" label={`유저 승률 ${formatRate(row.ai.user_win_rate)}`} />,
      survived: "—",
      wonVsAi: "—",
      deployed: formatDate(row.ai.deployed_at),
      action: playButton(row.ai.opponent_id, row.ai.name),
      isMe: false,
    };
  }
  return {
    key: `user-${row.rank}`,
    rank: row.rank,
    name: (
      <span className="flex items-center gap-2">
        {row.user.nickname}
        {row.is_me && <MeBadge />}
      </span>
    ),
    elo: row.elo,
    record: (
      <RateBar
        rate={row.user.win_rate}
        tone="user"
        label={`${row.user.rated_match_count}경기 · 승률 ${formatRate(row.user.win_rate)}`}
      />
    ),
    survived: formatDuration(row.user.best_survived_ms),
    wonVsAi: row.user.has_won_vs_ai ? "있음" : "없음",
    deployed: "—",
    action: null,
    isMe: row.is_me,
  };
}

const COLUMNS: DataTableColumn<RowView>[] = [
  { key: "rank", header: "순위", width: 64 },
  { key: "name", header: "이름", render: (r) => r.name },
  { key: "elo", header: "Elo", width: 80 },
  { key: "record", header: "성적", width: 210, render: (r) => r.record },
  { key: "survived", header: "최고 버틴 시간", width: 120 },
  { key: "wonVsAi", header: "AI 이김", width: 80 },
  { key: "deployed", header: "배포일", width: 100 },
  { key: "action", header: "", width: 80, render: (r) => r.action },
];

/** 내 순위 카드(Figma LB-01 "내 순위"): 순위, Elo, 바로 위까지 차이, 최고 버틴 시간, AI 이김. */
function MyRankCard({
  card,
  stats,
  onPlay,
  canPlay,
}: {
  card: LeaderboardMe;
  stats: MyStats | null;
  onPlay: (id: string) => void;
  canPlay: boolean;
}) {
  // 최고 버틴 시간은 leaderboard/me에 없어서 me/stats 값을 쓴다(completed 경기만으로 서버가 구한 값).
  // 표기는 Figma대로 "3분 12초"(순위표 칸은 m:ss).
  const record = [
    stats && `최고 버틴 시간 ${formatDurationKo(stats.best_survived_ms)}`,
    `AI 이김 ${card.has_won_vs_ai ? "있음" : "아직 없음"}`,
  ].filter(Boolean);
  const panelClass = "flex-row items-center gap-3 px-5 py-4 text-body-2 max-md:flex-wrap max-md:px-4 max-md:py-3";

  if (card.rank === null) {
    return (
      <Panel className={panelClass}>
        <Caption>내 순위</Caption>
        <span>
          {card.required_matches}경기를 하면 순위에 올라요 (지금 {card.rated_match_count}경기)
        </span>
        <span className="text-label-1 text-muted-foreground">{record.join(" · ")}</span>
      </Panel>
    );
  }
  const above = card.above;
  const summary = [`Elo ${card.elo}`, above && `바로 위 ${above.name}까지 Elo ${above.elo_gap ?? 0}`, ...record].filter(Boolean);
  return (
    <Panel className={panelClass}>
      <Caption>내 순위</Caption>
      <strong className="font-display text-title-3 font-normal">{card.rank}위</strong>
      <span className="text-label-1">{summary.join(" · ")}</span>
      {/* 바로 위가 AI일 때만 대전 버튼. 유저면 숨긴다. */}
      {above?.kind === "ai" && above.opponent_id && (
        <Button
          className="ml-auto max-md:ml-0 max-md:w-full"
          onClick={() => above.opponent_id && onPlay(above.opponent_id)}
          aria-disabled={!canPlay || undefined}
        >
          {above.name}와 대전
        </Button>
      )}
    </Panel>
  );
}

function MobileList({ rows }: { rows: RowView[] }) {
  return (
    <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="순위표">
      {rows.map((row) => (
        <li key={row.key}>
          <Panel asChild className={cn(row.isMe && "bg-highlight")}>
            <details>
              <summary className="flex cursor-pointer list-none items-center gap-2 p-3 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
                <strong>{row.rank}</strong>
                <span className="min-w-0 flex-1">{row.name}</span>
                <strong>{row.elo}</strong>
              </summary>
              <dl className="m-0 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 px-3 pb-3 text-caption-1 [&_dd]:m-0 [&_dt]:text-muted-foreground">
                <dt>성적</dt>
                <dd>{row.record}</dd>
                <dt>최고 버틴 시간</dt>
                <dd>{row.survived}</dd>
                <dt>AI 이김</dt>
                <dd>{row.wonVsAi}</dd>
                <dt>배포일</dt>
                <dd>{row.deployed}</dd>
              </dl>
              {row.action && <div className="px-3 pb-3">{row.action}</div>}
            </details>
          </Panel>
        </li>
      ))}
    </ul>
  );
}

export function LeaderboardScreen() {
  const { client, isMember, hasKeyboard, href, openLogin, handleAuthError } = useApp();
  const router = useRouter();
  const [filter, setFilter] = useState<LeaderboardFilter>("all");
  const [extra, setExtra] = useState<{ rows: LeaderboardRow[]; cursor: string | null; loading: boolean } | null>(null);
  const loadBoard = useCallback(() => client.getLeaderboard({ filter }), [client, filter]);
  const loadCard = useCallback(() => client.getMyLeaderboardCard(), [client]);
  const loadStats = useCallback(() => client.getMyStats(), [client]);
  const board = useApiQuery(loadBoard);
  const card = useApiQuery(loadCard, isMember);
  // 내 순위 카드의 최고 버틴 시간. 실패해도 카드는 보이고 그 값만 뺀다.
  const stats = useApiQuery(loadStats, isMember);

  useEffect(() => {
    if (card.state.status === "error") handleAuthError(card.state.error);
  }, [card.state, handleAuthError]);

  const [extraKey, setExtraKey] = useState({ load: loadBoard });
  if (extraKey.load !== loadBoard) {
    setExtraKey({ load: loadBoard });
    setExtra(null);
  }

  const play = (opponentId: string) => {
    if (!hasKeyboard) return;
    router.push(href(`/play?opponent=${encodeURIComponent(opponentId)}`));
  };
  const playButton = (opponentId: string, name: string) => (
    <Button
      size="sm"
      variant="outline"
      onClick={() => play(opponentId)}
      aria-disabled={!hasKeyboard || undefined}
      aria-label={`${name}와 대전`}
    >
      대전
    </Button>
  );

  const firstPage = board.state.status === "success" ? board.state.data : null;
  const rows = [...(firstPage?.items ?? []), ...(extra?.rows ?? [])].map((r) => toView(r, playButton));
  const nextCursor = extra ? extra.cursor : (firstPage?.next_cursor ?? null);

  const loadMore = async () => {
    if (!nextCursor) return;
    setExtra((prev) => ({ rows: prev?.rows ?? [], cursor: nextCursor, loading: true }));
    try {
      const page = await client.getLeaderboard({ filter, cursor: nextCursor });
      setExtra((prev) => ({ rows: [...(prev?.rows ?? []), ...page.items], cursor: page.next_cursor, loading: false }));
    } catch {
      setExtra((prev) => ({ rows: prev?.rows ?? [], cursor: nextCursor, loading: false }));
    }
  };

  return (
    <Page>
      <PageHeader
        title="리더보드"
        subtitle="유저와 AI를 같은 Elo로 줄 세웁니다. 유저는 5경기 이상부터 오릅니다"
        actions={<FilterChips label="순위표 필터" options={FILTERS} value={filter} onChange={setFilter} />}
      />

      {!hasKeyboard && <p className="m-0 text-caption-1 text-muted-foreground">{NO_KEYBOARD_MESSAGE}</p>}

      {isMember ? (
        card.state.status === "success" ? (
          <MyRankCard
            card={card.state.data}
            stats={stats.state.status === "success" ? stats.state.data : null}
            onPlay={play}
            canPlay={hasKeyboard}
          />
        ) : card.state.status === "loading" ? (
          <LoadingBlock>
            <Skeleton height={64} />
          </LoadingBlock>
        ) : null
      ) : (
        <InlineNotice
          action={
            <Button size="sm" variant="outline" onClick={() => openLogin()}>
              구글로 로그인
            </Button>
          }
        >
          게스트는 순위에 오르지 않아요. 로그인하고 5경기를 하면 이름이 올라갑니다
        </InlineNotice>
      )}

      {/* LB-M 모바일 375: 표 대신 순위·이름·Elo 목록. 행을 누르면 성적·버틴 시간·AI 이김·배포일을 펼친다 */}
      <Panel asChild className="overflow-hidden max-md:border-0 max-md:bg-transparent max-md:shadow-none">
      <section aria-label="순위표">
        {board.state.status === "loading" && (
          <LoadingBlock>
            <div className="flex flex-col gap-3 p-4">
              {[0, 1, 2, 3, 4, 5].map((i) => (
                <Skeleton key={i} height={28} />
              ))}
            </div>
          </LoadingBlock>
        )}
        {board.state.status === "error" && <LoadError onRetry={board.retry} />}
        {board.state.status === "success" && (
          <>
            <div className="max-md:hidden">
              <DataTable
                caption="리더보드 순위표"
                columns={COLUMNS}
                rows={rows}
                rowKey={(r) => r.key}
                rowClassName={(r) => (r.isMe ? "bg-highlight hover:bg-highlight" : undefined)}
                emptyMessage="아직 순위가 없어요"
              />
            </div>
            <div className="hidden max-md:block">
              {rows.length === 0 ? (
                <p className="m-0 px-4 py-10 text-center text-muted-foreground">아직 순위가 없어요</p>
              ) : (
                <MobileList rows={rows} />
              )}
            </div>
            <MoreRow>
              <Caption>Elo는 유저는 경기마다 갱신하고, AI는 배포 때 잰 값입니다</Caption>
              {nextCursor && (
                <Button variant="outline" size="sm" onClick={loadMore} loading={extra?.loading}>
                  더 보기
                </Button>
              )}
            </MoreRow>
          </>
        )}
      </section>
      </Panel>
    </Page>
  );
}
