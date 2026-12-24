"""매일 도는 정리 작업: 기한 지난 경기 포기 처리, 만료 세션·지난 호출 제한 행 삭제,
60일 지난 원본 리플레이와 게스트 삭제(retention.py), 학습용 익명 사본 만들기(training_copy.py).

실행(apps/api에서): `uv run python -m game_cat_api.jobs`. 스케줄러 연결은 8단계(DevOps).
여러 번 돌려도 결과가 같다. 한 번에 지우는 양에 상한이 있고, 다음 실행이 이어서 지운다.
기한이 지났는데 남은 것(`remaining`)이나 지우지 못한 파일(`failed`)이 있으면 경고를 남기고
종료 코드 1로 끝난다.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from game_cat_api.config import get_settings
from game_cat_api.db import get_sessionmaker
from game_cat_api.models import LoginSession, RateLimit
from game_cat_api.retention import purge_expired
from game_cat_api.security import utcnow
from game_cat_api.services import expire_overdue, recompute_rating
from game_cat_api.training_copy import settle


def run_daily(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    now = now or utcnow()
    touched = expire_overdue(db, now=now)
    for user_id, game_id in sorted(touched, key=lambda t: (str(t[0]), t[1])):
        recompute_rating(db, user_id, game_id)
    sessions = db.execute(delete(LoginSession).where(LoginSession.expires_at <= now)).rowcount
    # IP가 든 행은 제한 시간이 끝나면 필요 없다. 가장 긴 창(기본 1시간)이 끝난 행을 모두 지운다.
    settings = get_settings()
    longest = timedelta(seconds=max(settings.rate_login_window, settings.rate_hour_window))
    limits = db.execute(delete(RateLimit).where(RateLimit.window_start <= now - longest)).rowcount
    db.commit()
    purged = purge_expired(db, now=now)
    # 이번에 지운 원본의 랠리를 사본으로 넣거나 버린다. 실패하면 작업도 실패로 끝난다.
    settle(db)
    return {
        "ratings": len(touched),
        "sessions": sessions or 0,
        "rate_limits": limits or 0,
        "replays": purged.replays,
        "guest_matches": purged.guest_matches,
        "guests": purged.guests,
        "failed": purged.failed,
        "remaining": purged.remaining,
    }


def main() -> None:
    with get_sessionmaker()() as db:
        summary = run_daily(db)
    print(summary)
    if summary["failed"] or summary["remaining"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
