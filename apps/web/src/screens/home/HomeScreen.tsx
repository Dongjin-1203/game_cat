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
import { Button } from "@/components/ui/Button";
import type { Opponent } from "@/lib/api/types";
import { getLastOpponent, subscribeLastOpponent } from "@/lib/last-opponent";
import { useApiQuery } from "@/lib/use-api-query";

import { StatCards, StatCardsSkeleton } from "../StatCards";
import styles from "../screen.module.css";
import home from "./home.module.css";

function OpponentCard({ opponent, onPlay, disabled }: { opponent: Opponent; onPlay: () => void; disabled: boolean }) {
  return (
    <article className={`${styles.panel} ${home.card}`}>
      <div className={home.art}>
        <AiCatArt difficulty={opponent.difficulty} name={opponent.name} size={104} />
      </div>
      <div className={styles.row}>
        <h3 className={home.name}>{opponent.name}</h3>
        <DifficultyBadge difficulty={opponent.difficulty} />
      </div>
      <p className={styles.caption}>{opponent.tagline}</p>
      <div className={styles.row}>
        <span className={home.elo}>{opponent.elo === null ? "Elo 배포 때 측정" : `Elo ${opponent.elo}`}</span>
        <AlgorithmBadge algorithm={opponent.algorithm} />
      </div>
      <Button variant="outline" onClick={onPlay} aria-disabled={disabled || undefined} className={home.full}>
        대전
      </Button>
    </article>
  );
}

function OpponentSkeleton() {
  return (
    <LoadingBlock>
      <div className={home.grid}>
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className={`${styles.panel} ${home.card}`}>
            <Skeleton height={104} />
            <Skeleton width="60%" height={18} />
            <Skeleton width="90%" height={12} />
            <Skeleton height={40} />
          </div>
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
    <div className={styles.page}>
      <div className={styles.pageHeader}>
        <div>
          <h1 className={styles.title}>{greeting}</h1>
          <p className={styles.subtitle}>고양이와 1:1 배구 한 판, 15점 먼저 내면 이겨요</p>
        </div>
        <div className={styles.actionColumn}>
          <Button
            size="lg"
            onClick={() => quickTarget && play(quickTarget.opponent_id)}
            aria-disabled={!hasKeyboard || !quickTarget || undefined}
          >
            빠른 대전
          </Button>
          <span className={styles.caption}>
            마지막 상대와 바로 시작 (첫 판: {list[0]?.name ?? "아기 고양이"})
          </span>
        </div>
      </div>

      {!hasKeyboard && (
        <p className={home.keyboard} role="note">
          {NO_KEYBOARD_MESSAGE}
        </p>
      )}

      {!isMember && (
        <details className={`${styles.panel} ${home.guestNotice}`}>
          <summary>
            <span>
              게스트 경기 리플레이는 AI 학습을 위해 로그인 전까지는 익명으로 수집됩니다. 로그인하면 전적이 저장되고
              지금까지 기록도 옮겨집니다.
            </span>
            <span className={home.more}>자세히</span>
          </summary>
          <p className={styles.caption}>
            개인정보 처리방침 &quot;경기 리플레이&quot;: 수집 항목은 경기 입력 기록이고, AI 학습에 쓰며, 1년 보관합니다.
            삭제 요청은 처리방침에 적은 문의 메일로 받습니다.
          </p>
        </details>
      )}

      <section className={home.section} aria-labelledby="opponents-title">
        <h2 id="opponents-title" className={styles.sectionTitle}>
          상대 고르기
        </h2>
        {opponents.state.status === "loading" && <OpponentSkeleton />}
        {opponents.state.status === "error" && <LoadError onRetry={opponents.retry} />}
        {opponents.state.status === "success" &&
          (list.length === 0 ? (
            <div className={styles.panel}>
              <Notice title="지금 대전할 수 있는 상대가 없어요" />
            </div>
          ) : (
            <div className={home.grid}>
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

      <section className={home.section} aria-label="내 기록">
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
          <div className={`${styles.panel} ${home.memberArea}`}>
            <span>로그인하면 여기에 내 Elo, 전적, 최근 경기가 보입니다</span>
            <Button variant="outline" onClick={() => openLogin()}>
              구글로 로그인
            </Button>
          </div>
        )}
      </section>
    </div>
  );
}
