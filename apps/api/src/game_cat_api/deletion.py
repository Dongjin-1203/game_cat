"""회원이 스스로 하는 기록 삭제와 계정 삭제. 범위는 back-model.md 7절 삭제 범위를 따른다.

지우는 것: 원본 리플레이 파일, 경기 행(결과를 안 보낸 경기, 옮긴 게스트 기록 포함), 게임별 전적 행.
리더보드는 조회 때 계산하므로 전적 행이 없으면 빠진다. 계정 삭제는 회원·세션·연결된 게스트 행도 지운다.
남기는 것: 다른 회원과 연결 안 된 게스트의 데이터, AI 상대(Elo 포함). 학습 사본은 지금 만들지 않는다.

- 순서: 행을 잠그고, 파일을 지우고, 행을 지운 뒤 커밋한다. 파일 삭제가 실패하면 행이 남아 다시 시도할 수 있다.
  반대로 하면 가리키는 행이 없는 원본 파일이 남는다.
- 잠금: 결과 저장·기록 이전은 여러 경기 행을 다른 순서로 잠근다. 서로 기다리다 멈추지 않도록 여기서는
  기다리지 않고(NOWAIT) 잠그고, 못 잠그면 모두 풀고 잠시 뒤 처음부터 다시 한다.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import delete, or_, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from game_cat_api import storage
from game_cat_api.models import Guest, Match, RateLimit, User, UserGameRating

LOCK_ATTEMPTS = 50
LOCK_WAIT_SECONDS = 0.1
# lock_not_available, deadlock_detected
_RETRY_SQLSTATES = {"55P03", "40P01"}


@dataclass(frozen=True)
class Deleted:
    """로그에 남길 건수. ID는 담지 않는다."""

    matches: int = 0
    replays: int = 0


def _with_retry(db: Session, work: Callable[[], Deleted]) -> Deleted:
    for attempt in range(1, LOCK_ATTEMPTS + 1):
        try:
            result = work()
            db.commit()
            return result
        except OperationalError as exc:
            db.rollback()
            if getattr(exc.orig, "sqlstate", None) not in _RETRY_SQLSTATES:
                raise
            if attempt == LOCK_ATTEMPTS:
                raise
        time.sleep(LOCK_WAIT_SECONDS)
    raise AssertionError("unreachable")


def _delete_records(db: Session, user_id: uuid.UUID, game_id: str | None) -> Deleted:
    """`game_id`가 없으면 모든 게임. 회원 행은 호출한 쪽이 먼저 잠근다."""
    # 이 회원에게 연결된 게스트의 경기 중 옮길 때 끝나지 않아 게스트 쪽에 남은 것도 회원의 기록이다.
    linked_guests = select(Guest.guest_id).where(Guest.linked_user_id == user_id)
    matches = select(Match.match_id, Match.game_id, Match.started_at, Match.replay_key).where(
        or_(
            Match.user_id == user_id,
            Match.user_id.is_(None) & Match.guest_id.in_(linked_guests),
        )
    )
    ratings = select(UserGameRating.game_id).where(UserGameRating.user_id == user_id)
    if game_id is not None:
        matches = matches.where(Match.game_id == game_id)
        ratings = ratings.where(UserGameRating.game_id == game_id)
    rows = db.execute(matches.with_for_update(nowait=True)).all()
    rated_games = db.scalars(ratings.with_for_update(nowait=True)).all()

    replays = 0
    for row in rows:
        if row.replay_key is None and not storage.root_exists():
            # 리플레이를 한 번도 저장하지 않은 서버에는 폴더가 없다. 저장한 적이 있는 경기면 아래에서 실패한다.
            continue
        # 파일을 쓴 뒤 커밋에 실패한 경기는 replay_key가 비어 있다. 키는 경기에서 정해지므로 다시 구해 지운다.
        key = row.replay_key or storage.replay_key(row.game_id, row.started_at, row.match_id)
        replays += storage.delete(key)
    if rows:
        db.execute(delete(Match).where(Match.match_id.in_([row.match_id for row in rows])))
    if rated_games:
        db.execute(
            delete(UserGameRating).where(
                UserGameRating.user_id == user_id, UserGameRating.game_id.in_(rated_games)
            )
        )
    return Deleted(matches=len(rows), replays=replays)


def _lock_user(db: Session, user_id: uuid.UUID) -> bool:
    """회원 행을 잠가 삭제 중에 새 경기나 옮긴 기록이 붙지 않게 한다. 이미 없으면 False."""
    query = select(User.user_id).where(User.user_id == user_id).with_for_update(nowait=True)
    return db.scalar(query) is not None


def delete_game_records(db: Session, user_id: uuid.UUID, game_id: str) -> Deleted:
    def work() -> Deleted:
        if not _lock_user(db, user_id):
            return Deleted()
        return _delete_records(db, user_id, game_id)

    return _with_retry(db, work)


def delete_account(db: Session, user_id: uuid.UUID) -> Deleted:
    def work() -> Deleted:
        if not _lock_user(db, user_id):
            return Deleted()
        deleted = _delete_records(db, user_id, None)
        guest_ids = db.scalars(
            delete(Guest).where(Guest.linked_user_id == user_id).returning(Guest.guest_id)
        ).all()
        # 호출 제한 행의 이름에도 회원·게스트 ID가 있다(예: match:user:<ID>, result:guest:<ID>).
        subjects = [f":user:{user_id}", *(f":guest:{guest_id}" for guest_id in guest_ids)]
        db.execute(delete(RateLimit).where(or_(*(RateLimit.bucket.endswith(s) for s in subjects))))
        # 세션은 회원 행을 지울 때 외래 키로 함께 지워진다.
        db.execute(delete(User).where(User.user_id == user_id))
        return deleted

    return _with_retry(db, work)
