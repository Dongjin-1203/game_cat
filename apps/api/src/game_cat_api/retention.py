"""보관 기간과 기한이 지난 데이터 삭제(back-model.md 7절).

- 원본 리플레이: 경기 시작(`started_at`) 뒤 60일. 파일만 지우고 경기 행(점수·Elo)은 남긴다.
- 회원으로 옮기지 않은 게스트: 마지막 경기 시작 뒤 60일(경기가 없으면 만든 시각 뒤 60일).
  경기 행, 남은 리플레이 파일, 게스트 행을 모두 지운다.
- 주인이 없는 경기(기록을 옮길 때 끝나지 않았는데 파일을 지우지 못해 남긴 행): 경기 시작 뒤 60일.

60일은 60 × 24시간이고 시각은 모두 UTC로 비교한다. 정확히 60일이 된 순간부터 기한이 지난 것으로 본다.
파일을 먼저 지우고 DB를 커밋한다. 없는 파일을 지우는 것도 성공이라, 중간에 멈춰도 다시 돌리면 된다.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, and_, delete, exists, func, select
from sqlalchemy.orm import Session

from game_cat_api import storage, training_copy
from game_cat_api.models import Guest, Match
from game_cat_api.services import FINISHED

logger = logging.getLogger("game_cat_api")

REPLAY_RETENTION = timedelta(days=60)
GUEST_RETENTION = timedelta(days=60)
# 한 번에 커밋하는 행 수와 한 번 실행에서 처리하는 행 수의 상한
BATCH_SIZE = 100
MAX_ROWS_PER_RUN = 5_000


def replay_expired(started_at: datetime, now: datetime) -> bool:
    return started_at <= now - REPLAY_RETENTION


@dataclass
class PurgeResult:
    replays: int = 0
    guest_matches: int = 0
    guests: int = 0
    # 파일을 지우지 못해 DB도 그대로 둔 경기 수. 다음 실행이 다시 시도한다.
    failed: int = 0
    # 기한이 지났는데 아직 남은 리플레이·경기·게스트 수(상한 도달, 삭제 실패, 다른 요청이 잠근 행)
    remaining: int = 0
    _failed_ids: set[uuid.UUID] = field(default_factory=set, repr=False)

    @property
    def rows(self) -> int:
        return self.replays + self.guest_matches + self.guests


def _delete_replay_file(match: Match) -> None:
    if match.replay_key is None and not storage.root_exists():
        # 리플레이를 한 번도 저장하지 않은 서버에는 폴더가 없다. 키가 있는데 폴더가 없으면 아래에서 실패한다.
        return
    # 저장 뒤 커밋이 실패한 경기는 replay_key가 비어 있어도 파일이 남을 수 있어 같은 규칙의 키로 지운다.
    storage.delete(
        match.replay_key or storage.replay_key(match.game_id, match.started_at, match.match_id)
    )


def _try_delete_file(match: Match, result: PurgeResult) -> bool:
    try:
        # 학습용 익명 사본의 랠리를 꺼내면서 지운다. 사본 테이블에는 실행 끝에 settle이 쓴다.
        training_copy.take(match, lambda: _delete_replay_file(match))
    except storage.StorageError as exc:
        logger.error("replay purge failed match_id=%s reason=%s", match.match_id, exc)
        result._failed_ids.add(match.match_id)
        result.failed += 1
        return False
    return True


def _expired_replay(now: datetime) -> ColumnElement[bool]:
    return and_(
        Match.started_at <= now - REPLAY_RETENTION,
        Match.replay_deleted_at.is_(None),
        Match.status.in_(FINISHED),
    )


def _expired_guest(now: datetime) -> ColumnElement[bool]:
    cutoff = now - GUEST_RETENTION
    return and_(
        Guest.linked_user_id.is_(None),
        Guest.created_at <= cutoff,
        ~exists().where(Match.guest_id == Guest.guest_id, Match.started_at > cutoff),
    )


def _expired_leftover(now: datetime) -> ColumnElement[bool]:
    """회원 것도, 아직 옮길 수 있는 게스트 것도 아닌 경기. 이전은 한 번뿐이라 더는 옮겨지지 않는다."""
    return and_(
        Match.started_at <= now - GUEST_RETENTION,
        Match.user_id.is_(None),
        ~exists().where(Guest.guest_id == Match.guest_id, Guest.linked_user_id.is_(None)),
    )


def _purge_replays(db: Session, now: datetime, result: PurgeResult, batch: int, cap: int) -> None:
    while result.rows < cap:
        matches = db.scalars(
            select(Match)
            .where(_expired_replay(now), Match.match_id.not_in(result._failed_ids))
            .order_by(Match.started_at, Match.match_id)
            .limit(min(batch, cap - result.rows))
            .with_for_update(skip_locked=True)
        ).all()
        if not matches:
            return
        for match in matches:
            if _try_delete_file(match, result):
                match.replay_key = None
                match.replay_deleted_at = now
                result.replays += 1
        db.commit()


def _purge_leftovers(db: Session, now: datetime, result: PurgeResult, batch: int, cap: int) -> None:
    while result.rows < cap:
        matches = db.scalars(
            select(Match)
            .where(_expired_leftover(now), Match.match_id.not_in(result._failed_ids))
            .order_by(Match.started_at, Match.match_id)
            .limit(min(batch, cap - result.rows))
            .with_for_update(skip_locked=True)
        ).all()
        if not matches:
            return
        for match in matches:
            if match.replay_deleted_at is not None or _try_delete_file(match, result):
                db.delete(match)
                result.guest_matches += 1
        db.commit()


def _purge_guests(db: Session, now: datetime, result: PurgeResult, batch: int, cap: int) -> None:
    skipped: set[uuid.UUID] = set()
    while result.rows < cap:
        limit = min(batch, cap - result.rows)
        # 게스트 행을 잠그면 새 경기 시작(외래 키 확인)과 기록 이전이 이 배치가 끝날 때까지 기다린다.
        locked = set(
            db.scalars(
                select(Guest.guest_id)
                .where(_expired_guest(now), Guest.guest_id.not_in(skipped))
                .order_by(Guest.created_at, Guest.guest_id)
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
        )
        if not locked:
            db.rollback()
            return
        # 고르는 동안 시작한 경기가 있을 수 있어 잠근 뒤 다시 본다.
        active = set(
            db.scalars(
                select(Match.guest_id).where(
                    Match.guest_id.in_(locked), Match.started_at > now - GUEST_RETENTION
                )
            )
        )
        skipped |= active
        targets = locked - active
        matches = db.scalars(
            select(Match)
            .where(Match.guest_id.in_(targets), Match.user_id.is_(None))
            .order_by(Match.started_at, Match.match_id)
            .limit(limit)
            .with_for_update()
        ).all()
        if matches:
            for match in matches:
                # 이번 실행에서 이미 실패한 파일은 다시 시도하지 않고 게스트째로 다음 실행에 넘긴다.
                if match.match_id in result._failed_ids or (
                    match.replay_deleted_at is None and not _try_delete_file(match, result)
                ):
                    assert match.guest_id is not None
                    skipped.add(match.guest_id)
                    continue
                db.delete(match)
                result.guest_matches += 1
        else:
            db.execute(
                delete(Guest)
                .where(Guest.guest_id.in_(targets))
                .execution_options(synchronize_session=False)
            )
            result.guests += len(targets)
        db.commit()


def purge_expired(
    db: Session, *, now: datetime, batch: int = BATCH_SIZE, cap: int = MAX_ROWS_PER_RUN
) -> PurgeResult:
    """기한이 지난 리플레이와 게스트를 지운다. `batch`행마다 커밋하고 모두 합쳐 `cap`행에서 멈춘다."""
    result = PurgeResult()
    _purge_replays(db, now, result, batch, cap)
    _purge_leftovers(db, now, result, batch, cap)
    _purge_guests(db, now, result, batch, cap)
    replays = db.scalar(select(func.count()).select_from(Match).where(_expired_replay(now)))
    leftovers = db.scalar(select(func.count()).select_from(Match).where(_expired_leftover(now)))
    guests = db.scalar(select(func.count()).select_from(Guest).where(_expired_guest(now)))
    result.remaining = (replays or 0) + (leftovers or 0) + (guests or 0)
    if result.remaining:
        logger.warning(
            "retention purge incomplete remaining=%d processed=%d cap=%d failed=%d",
            result.remaining,
            result.rows,
            cap,
            result.failed,
        )
    return result
