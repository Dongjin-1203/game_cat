"""매일 도는 정리 작업: 기한 지난 경기 포기 처리, 만료 세션·지난 호출 제한 행 삭제.

실행(apps/api에서): `uv run python -m game_cat_api.jobs`. 스케줄러 연결은 8단계(DevOps).
리플레이 1년 만료 삭제는 클라우드 저장소와 함께 8단계에서 더한다.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session

from game_cat_api.db import get_sessionmaker
from game_cat_api.models import LoginSession, RateLimit
from game_cat_api.security import utcnow
from game_cat_api.services import expire_overdue, recompute_rating


def run_daily(db: Session) -> dict[str, int]:
    now = utcnow()
    touched = expire_overdue(db, now=now)
    for user_id, game_id in sorted(touched, key=lambda t: (str(t[0]), t[1])):
        recompute_rating(db, user_id, game_id)
    sessions = db.execute(delete(LoginSession).where(LoginSession.expires_at <= now)).rowcount
    limits = db.execute(
        delete(RateLimit).where(RateLimit.window_start < now - timedelta(days=1))
    ).rowcount
    db.commit()
    return {"ratings": len(touched), "sessions": sessions or 0, "rate_limits": limits or 0}


def main() -> None:
    with get_sessionmaker()() as db:
        print(run_daily(db))


if __name__ == "__main__":
    main()
