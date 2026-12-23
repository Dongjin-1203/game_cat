"""호출 제한. 고정 창 계수를 DB 한 문장(INSERT … ON CONFLICT … RETURNING)으로 확인·증가한다.

요청 트랜잭션과 따로 바로 커밋한다. 요청이 실패해 되돌려져도 시도 횟수는 남아야 하기 때문이다.
영구 잠금은 하지 않는다. 지난 창의 행은 매일 정리 작업이 지운다(jobs.py).
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import text
from sqlalchemy.orm import Session

from game_cat_api.security import rate_limited, utcnow

_UPSERT = text(
    """
    INSERT INTO rate_limits (bucket, window_start, count) VALUES (:bucket, :window_start, 1)
    ON CONFLICT (bucket, window_start) DO UPDATE SET count = rate_limits.count + 1
    RETURNING count
    """
)


def _window_start(now: datetime, window: int) -> datetime:
    start = int(now.timestamp()) // window * window
    return datetime.fromtimestamp(start, tz=now.tzinfo)


def hit(db: Session, bucket: str, limit: int, window: int) -> None:
    """한 번 센다. 한도를 넘으면 429 RATE_LIMITED + Retry-After를 던진다."""
    now = utcnow()
    start = _window_start(now, window)
    bind = db.get_bind()
    with bind.connect() as conn:
        count = conn.execute(_UPSERT, {"bucket": bucket, "window_start": start}).scalar_one()
        conn.commit()
    if count > limit:
        retry_after = int(start.timestamp()) + window - int(now.timestamp())
        raise rate_limited(retry_after)
