"use client";

// S-01 지표 카드 4개(H-01 회원 영역은 같은 카드를 줄여 쓴다).
import { Skeleton } from "@/components/common";
import type { MyStats } from "@/lib/api/types";
import { formatDelta, formatRate } from "@/lib/format";

import styles from "./screen.module.css";

export function StatCards({ stats }: { stats: MyStats }) {
  const items = [
    { label: "내 Elo", value: String(stats.elo), sub: `지난 경기 ${formatDelta(stats.elo_delta_last)}` },
    { label: "전적", value: `${stats.wins}승 ${stats.losses}패`, sub: `포기 ${stats.forfeits}` },
    { label: "승률", value: formatRate(stats.win_rate), sub: `최근 10경기 승률 ${formatRate(stats.recent10_win_rate)}` },
    { label: "연승", value: `${stats.current_streak}연승`, sub: `최고 ${stats.best_streak}연승` },
  ];
  return (
    <div className={styles.statGrid}>
      {items.map((item) => (
        <div key={item.label} className={`${styles.panel} ${styles.stat}`}>
          <span className={styles.statLabel}>{item.label}</span>
          <span className={styles.statValue}>{item.value}</span>
          <span className={styles.caption}>{item.sub}</span>
        </div>
      ))}
    </div>
  );
}

export function StatCardsSkeleton() {
  return (
    <div className={styles.statGrid}>
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className={`${styles.panel} ${styles.stat}`}>
          <Skeleton width="40%" height={12} />
          <Skeleton width="70%" height={28} />
          <Skeleton width="60%" height={12} />
        </div>
      ))}
    </div>
  );
}
