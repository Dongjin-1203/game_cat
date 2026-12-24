"use client";

// S-01 지표 카드 4개(H-01 회원 영역은 같은 지표를 점수판 한 줄로 쓴다).
import { Skeleton } from "@/components/common";
import type { MyStats } from "@/lib/api/types";
import { formatDelta, formatRate } from "@/lib/format";

import { Caption, Panel } from "./layout";

const gridClass = "grid grid-cols-4 gap-4 max-md:grid-cols-2";
const cardClass = "gap-1 p-4";

export function statItems(stats: MyStats) {
  return [
    { label: "내 Elo", value: String(stats.elo), sub: `지난 경기 ${formatDelta(stats.elo_delta_last)}` },
    { label: "전적", value: `${stats.wins}승 ${stats.losses}패`, sub: `포기 ${stats.forfeits}` },
    { label: "승률", value: formatRate(stats.win_rate), sub: `최근 10경기 승률 ${formatRate(stats.recent10_win_rate)}` },
    { label: "연승", value: `${stats.current_streak}연승`, sub: `최고 ${stats.best_streak}연승` },
  ];
}

export function StatCards({ stats }: { stats: MyStats }) {
  return (
    <div className={gridClass}>
      {statItems(stats).map((item) => (
        <Panel key={item.label} className={cardClass}>
          <Caption>{item.label}</Caption>
          <span className="font-display text-title-3">{item.value}</span>
          <Caption>{item.sub}</Caption>
        </Panel>
      ))}
    </div>
  );
}

export function StatCardsSkeleton() {
  return (
    <div className={gridClass}>
      {[0, 1, 2, 3].map((i) => (
        <Panel key={i} className={cardClass}>
          <Skeleton width="40%" height={12} />
          <Skeleton width="70%" height={28} />
          <Skeleton width="60%" height={12} />
        </Panel>
      ))}
    </div>
  );
}
