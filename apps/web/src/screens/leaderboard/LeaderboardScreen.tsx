"use client";

// LB-01 리더보드(회원) / LB-02 게스트 / LB-M 모바일 375.
import { useRouter } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useState } from "react";

import { useApp } from "@/components/app/AppProvider";
import {
  AiBadge,
  DifficultyBadge,
  InlineNotice,
  LoadError,
  LoadingBlock,
  MeBadge,
  NO_KEYBOARD_MESSAGE,
  Skeleton,
} from "@/components/common";
import { Button } from "@/components/ui/Button";
import { Table, type TableColumn } from "@/components/ui/Table";
import type { LeaderboardFilter, LeaderboardMe, LeaderboardRow } from "@/lib/api/types";
import { formatDate, formatDuration, formatRate } from "@/lib/format";
import { useApiQuery } from "@/lib/use-api-query";

import styles from "../screen.module.css";
import lb from "./leaderboard.module.css";

const FILTERS: { value: LeaderboardFilter; label: string }[] = [
  { value: "all", label: "전체" },
  { value: "user", label: "유저" },
  { value: "ai", label: "AI" },
];

function RateBar({ rate, tone, label }: { rate: number | null; tone: "user" | "ai"; label: string }) {
  return (
    <span className={lb.rate}>
      <span className={lb.track} aria-hidden="true">
        <span className={tone === "ai" ? lb.fillAi : lb.fillUser} style={{ width: `${Math.round((rate ?? 0) * 100)}%` }} />
      </span>
      <span className={styles.caption}>{label}</span>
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
        <span className={styles.row}>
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
      <span className={styles.row}>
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

const COLUMNS: TableColumn<RowView>[] = [
  { key: "rank", header: "순위", width: 64 },
  { key: "name", header: "이름", render: (r) => r.name },
  { key: "elo", header: "Elo", width: 80 },
  { key: "record", header: "성적", width: 210, render: (r) => r.record },
  { key: "survived", header: "최고 버틴 시간", width: 120 },
  { key: "wonVsAi", header: "AI 이김", width: 80 },
  { key: "deployed", header: "배포일", width: 100 },
  { key: "action", header: "", width: 80, render: (r) => r.action },
];

function MyRankCard({ card, onPlay, canPlay }: { card: LeaderboardMe; onPlay: (id: string) => void; canPlay: boolean }) {
  if (card.rank === null) {
    return (
      <div className={`${styles.panel} ${lb.myRank}`}>
        <span className={styles.caption}>내 순위</span>
        <span>
          {card.required_matches}경기를 하면 순위에 올라요 (지금 {card.rated_match_count}경기)
        </span>
      </div>
    );
  }
  const above = card.above;
  return (
    <div className={`${styles.panel} ${lb.myRank}`}>
      <span className={styles.caption}>내 순위</span>
      <strong className={lb.rankValue}>{card.rank}위</strong>
      <span className={lb.rankText}>
        Elo {card.elo}
        {above && ` · 바로 위 ${above.name}까지 Elo ${above.elo_gap ?? 0}`}
      </span>
      {/* 바로 위가 AI일 때만 대전 버튼. 유저면 숨긴다. */}
      {above?.kind === "ai" && above.opponent_id && (
        <Button
          className={lb.push}
          onClick={() => above.opponent_id && onPlay(above.opponent_id)}
          aria-disabled={!canPlay || undefined}
        >
          {above.name}와 대전
        </Button>
      )}
    </div>
  );
}

function MobileList({ rows }: { rows: RowView[] }) {
  return (
    <ul className={lb.mobileList} aria-label="순위표">
      {rows.map((row) => (
        <li key={row.key}>
          <details className={`${styles.panel} ${lb.mobileRow} ${row.isMe ? lb.me : ""}`}>
            <summary>
              <strong>{row.rank}</strong>
              <span className={lb.mobileName}>{row.name}</span>
              <strong>{row.elo}</strong>
            </summary>
            <dl className={lb.mobileDetail}>
              <dt>성적</dt>
              <dd>{row.record}</dd>
              <dt>최고 버틴 시간</dt>
              <dd>{row.survived}</dd>
              <dt>AI 이김</dt>
              <dd>{row.wonVsAi}</dd>
              <dt>배포일</dt>
              <dd>{row.deployed}</dd>
            </dl>
            {row.action}
          </details>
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
  const board = useApiQuery(loadBoard);
  const card = useApiQuery(loadCard, isMember);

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
    <div className={styles.page}>
      <div className={styles.pageHeader}>
        <div>
          <h1 className={styles.title}>리더보드</h1>
          <p className={styles.subtitle}>유저와 AI를 같은 Elo로 줄 세웁니다. 유저는 5경기 이상부터 오릅니다</p>
        </div>
        <div className={styles.segmented} role="group" aria-label="순위표 필터">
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

      {!hasKeyboard && <p className={styles.caption}>{NO_KEYBOARD_MESSAGE}</p>}

      {isMember ? (
        card.state.status === "success" ? (
          <MyRankCard card={card.state.data} onPlay={play} canPlay={hasKeyboard} />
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

      <section className={`${styles.panel} ${lb.board}`} aria-label="순위표">
        {board.state.status === "loading" && (
          <LoadingBlock>
            <div className={lb.skeletonRows}>
              {[0, 1, 2, 3, 4, 5].map((i) => (
                <Skeleton key={i} height={28} />
              ))}
            </div>
          </LoadingBlock>
        )}
        {board.state.status === "error" && <LoadError onRetry={board.retry} />}
        {board.state.status === "success" && (
          <>
            <div className={lb.desktop}>
              <Table
                caption="리더보드 순위표"
                columns={COLUMNS}
                rows={rows}
                rowKey={(r) => r.key}
                rowClassName={(r) => (r.isMe ? lb.me : undefined)}
                emptyMessage="아직 순위가 없어요"
              />
            </div>
            <div className={lb.mobile}>
              {rows.length === 0 ? <p className={lb.mobileEmpty}>아직 순위가 없어요</p> : <MobileList rows={rows} />}
            </div>
            <div className={styles.moreRow}>
              <span className={styles.caption}>Elo는 유저는 경기마다 갱신하고, AI는 배포 때 잰 값입니다</span>
              {nextCursor && (
                <Button variant="outline" size="sm" onClick={loadMore} loading={extra?.loading}>
                  더 보기
                </Button>
              )}
            </div>
          </>
        )}
      </section>
    </div>
  );
}
