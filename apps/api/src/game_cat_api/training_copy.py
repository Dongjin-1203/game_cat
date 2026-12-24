"""학습용 익명 사본(back-model.md 7절). 경기 전체가 아니라 랠리 단위로, 원본을 지울 때만 만든다.

매일 정리 작업이 두 함수를 부른다.
1. `take(match, delete_original)`: 원본에서 랠리를 꺼내고, 원본을 지운 다음, 랠리를 대기 테이블에 넣는다.
   같은 트랜잭션에서 경기 행에 남은 값 가운데 랠리와 맞춰 볼 수 있는 것을 비우거나 뭉갠다.
2. `settle(db, now=now)`: 원본이 모두 지워진 달의 묶음을 섞어 `training_rallies`에 한 번에 넣는다.

묶음은 (게임, 규칙 버전, 상대, 달)이고 경기 50판과 플레이어 10명을 모두 채워야 넣는다. 못 채운 달은
분기가 끝날 때 같은 분기의 남은 달과 합쳐 다시 보고, 그래도 모자라면 버린다. 랠리가 기다리는 기간은 최대 석 달이다.
플레이어 수는 분기 묶음마다 새로 만든 무작위 솔트의 해시로 세고, 묶음이 끝나면 해시와 솔트를 지운다.

지켜야 할 것:
- 원본과 사본을 잇는 값(경기 번호, 시드, 점수, 랠리 순서, 만든 시각)을 테이블에도 로그에도 남기지 않는다.
- PostgreSQL은 행마다 넣은 트랜잭션 번호를 숨은 칸(xmin)에 둔다. `take`가 넣은 행은 경기 행과 번호가 같다.
  그래서 `settle`이 남은 대기 행도 매번 섞어 새 트랜잭션으로 다시 쓴다. `take`를 부른 실행은 끝에 꼭 `settle`을 부른다.
- 사본을 만들지 못해도 원본 삭제는 막지 않는다(60일 보관이 먼저다).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import random
import secrets
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, insert, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, object_session
from volley_core import constants as core
from volley_core.core import init, is_terminal, step
from volley_core.replay import GAME_ID as VOLLEY_GAME_ID

from game_cat_api import storage
from game_cat_api.models import (
    Match,
    TrainingPendingPlayer,
    TrainingPendingRally,
    TrainingPendingSalt,
    TrainingRally,
)

logger = logging.getLogger("game_cat_api")

# 원본 보관 기간. 달이 끝나고 이만큼 지나면 그 달의 원본은 모두 지워졌다.
ORIGINAL_RETENTION = timedelta(days=60)
MIN_MATCHES = 50
MIN_PLAYERS = 10
# 경기 행에 남기는 길이의 단위: 1분
FRAMES_BUCKET = 60 * 60

SIDES = ("user", "ai")
_LOCK_KEY = 450003
_shuffle = random.SystemRandom().shuffle


@dataclass(frozen=True)
class SettleResult:
    published: int = 0
    discarded: int = 0
    waiting: int = 0


def split_rallies(seed: int, inputs: bytes) -> list[dict[str, Any]]:
    """경기를 다시 돌려 득점으로 끝난 랠리만 꺼낸다. 유저는 늘 P1이다.

    랠리마다 선수와 공이 처음 자리로 돌아가므로 `server`, `serve_vx`, `inputs`만으로 재현된다.
    """
    state = init(seed)
    rallies: list[dict[str, Any]] = []
    begin: int | None = None
    server = serve_vx = 0
    for tick, byte in enumerate(inputs):
        if is_terminal(state):
            break
        if state.phase == core.PHASE_PLAYING and begin is None:
            begin, server, serve_vx = tick, state.server, state.ball.vx
        events = step(state, byte & 0xF, byte >> 4)
        if events & core.EV_SCORE:
            rallies.append(
                {
                    "server": SIDES[server],
                    "serve_vx": serve_vx,
                    "inputs": bytes(inputs[begin : tick + 1]),
                    # 득점한 쪽이 다음 서브를 한다.
                    "winner": SIDES[state.server],
                    "fault": bool(events & core.EV_FAULT),
                }
            )
            begin = None
    return rallies


def _read_original(match: Match) -> tuple[str, list[dict[str, Any]]] | None:
    """(상대, 랠리). 사본을 만들 수 없으면 None."""
    if match.replay_key is None or (match.user_id is None and match.guest_id is None):
        return None
    try:
        document = storage.load(match.replay_key)
        if document is None or document["game_id"] != VOLLEY_GAME_ID:
            return None
        # 옛 규칙의 경기는 지금 코어로 재현되지 않는다.
        if document["rules_version"] != core.RULES_VERSION:
            return None
        inputs = base64.b64decode(document["inputs"], validate=True)
        return document["opponent"]["opponent_id"], split_rallies(document["seed"], inputs)
    except (storage.StorageError, KeyError, TypeError, ValueError) as exc:
        logger.warning("training copy skipped reason=%s", type(exc).__name__)
        return None


def _coarse(ticks: int) -> int:
    return (ticks + FRAMES_BUCKET // 2) // FRAMES_BUCKET * FRAMES_BUCKET


def _blur(match: Match) -> None:
    """원본이 없으면 쓰지 않는 값을 비운다. 점수, 승패, Elo, 끝난 경기의 버틴 시간은 남긴다."""
    match.seed = None
    match.point_frames = None
    match.rally_results = None
    # 저장 응답에는 정확한 경기 길이가, 본문 해시에는 시드와 입력이 들어 있다.
    match.result_response = None
    match.request_sha256 = None
    if match.frames is not None:
        match.frames = _coarse(match.frames)
    # 중간에 끝난 경기는 랠리가 한두 개일 수 있어 정확한 길이만으로 좁혀진다.
    if match.status != "completed" and match.survived_ticks is not None:
        match.survived_ticks = _coarse(match.survived_ticks)


def _quarter(month: date) -> date:
    """분기의 첫날."""
    return date(month.year, (month.month - 1) // 3 * 3 + 1, 1)


def _player_hash(db: Session, match: Match, group: dict[str, Any]) -> str:
    """같은 분기 묶음 안에서만 같은 값이다. 솔트가 없으면 새로 만든다."""
    bundle = {k: v for k, v in group.items() if k != "month"} | {
        "quarter": _quarter(group["month"])
    }
    db.execute(
        pg_insert(TrainingPendingSalt)
        .values(**bundle, salt=secrets.token_bytes(32))
        .on_conflict_do_nothing()
    )
    salt = db.scalar(select(TrainingPendingSalt.salt).filter_by(**bundle))
    assert salt is not None
    player = match.user_id or match.guest_id
    return hmac.new(salt, str(player).encode(), hashlib.sha256).hexdigest()


def take(match: Match, delete_original: Callable[[], object]) -> None:
    """원본을 지우고 랠리를 대기 테이블로 옮긴다. 커밋은 부른 쪽이 한다.

    `delete_original`이 예외를 내면 아무것도 바꾸지 않고 그대로 올린다. 원본이 남은 채 사본이
    생기거나, 다시 돌렸을 때 사본이 두 벌 생기지 않는다.
    """
    db = object_session(match)
    assert db is not None
    original = _read_original(match)
    delete_original()
    _blur(match)
    if original is None or not original[1]:
        return
    opponent_id, rallies = original
    started = match.started_at.astimezone(UTC)
    group = {
        "game_id": match.game_id,
        "rules_version": core.RULES_VERSION,
        "opponent_id": opponent_id,
        "month": date(started.year, started.month, 1),
    }
    db.execute(
        insert(TrainingPendingRally),
        [{"sample_id": uuid.uuid4(), **group, **rally} for rally in rallies],
    )
    counted = pg_insert(TrainingPendingPlayer).values(
        **group, player_hash=_player_hash(db, match, group), match_count=1
    )
    db.execute(
        counted.on_conflict_do_update(
            index_elements=list(TrainingPendingPlayer.__table__.primary_key.columns),
            set_={"match_count": TrainingPendingPlayer.match_count + 1},
        )
    )


def _add_months(month: date, count: int) -> date:
    index = month.year * 12 + month.month - 1 + count
    return date(index // 12, index % 12 + 1, 1)


def _originals_gone(end: date, now: datetime) -> bool:
    """`end`(다음 기간의 첫날) 전에 시작한 경기의 원본이 모두 기한을 넘겼는지."""
    return now >= datetime(end.year, end.month, 1, tzinfo=UTC) + ORIGINAL_RETENTION


def _big_enough(players: Iterable[TrainingPendingPlayer]) -> bool:
    rows = list(players)
    return (
        sum(p.match_count for p in rows) >= MIN_MATCHES
        and len({p.player_hash for p in rows}) >= MIN_PLAYERS
    )


def _periods(players: list[TrainingPendingPlayer], now: datetime) -> dict[tuple, str | None]:
    """끝난 묶음마다 내보낼 기간 이름, 버릴 묶음은 None. 더 기다릴 묶음은 넣지 않는다."""
    months: dict[tuple, list[TrainingPendingPlayer]] = defaultdict(list)
    for p in players:
        months[(p.game_id, p.rules_version, p.opponent_id, p.month)].append(p)
    decided: dict[tuple, str | None] = {}
    quarters: dict[tuple, list[tuple]] = defaultdict(list)
    for group, rows in months.items():
        month = group[3]
        if _originals_gone(_add_months(month, 1), now) and _big_enough(rows):
            decided[group] = f"{month:%Y-%m}"
        else:
            quarters[(*group[:3], _quarter(month))].append(group)
    for (*_, quarter), groups in quarters.items():
        if _originals_gone(_add_months(quarter, 3), now):
            enough = _big_enough(p for group in groups for p in months[group])
            name = f"{quarter:%Y}-Q{quarter.month // 3 + 1}"
            decided.update(dict.fromkeys(groups, name if enough else None))
    return decided


def settle(db: Session, *, now: datetime) -> SettleResult:
    """끝난 묶음을 내보내거나 버리고, 남은 대기 행을 섞어 다시 쓴다. 스스로 커밋한다."""
    # `take`가 쓴 트랜잭션과 나눈다(xmin).
    db.commit()
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK_KEY})
    players = list(db.scalars(select(TrainingPendingPlayer)))
    decided = _periods(players, now)

    columns = [c for c in TrainingPendingRally.__table__.columns if c.name != "sample_id"]
    rows = [
        dict(r) for r in db.execute(delete(TrainingPendingRally).returning(*columns)).mappings()
    ]
    _shuffle(rows)
    publish: list[dict[str, Any]] = []
    keep: list[dict[str, Any]] = []
    for row in rows:
        group = (row["game_id"], row["rules_version"], row["opponent_id"], row["month"])
        row["sample_id"] = uuid.uuid4()
        if group not in decided:
            keep.append(row)
        elif (period := decided[group]) is not None:
            del row["month"]
            publish.append({**row, "period": period})
    if publish:
        db.execute(insert(TrainingRally), publish)
    if keep:
        db.execute(insert(TrainingPendingRally), keep)
    for p in players:
        if (p.game_id, p.rules_version, p.opponent_id, p.month) in decided:
            db.delete(p)
    for salt in db.scalars(select(TrainingPendingSalt)):
        if _originals_gone(_add_months(salt.quarter, 3), now):
            db.delete(salt)
    db.commit()
    result = SettleResult(len(publish), len(rows) - len(publish) - len(keep), len(keep))
    logger.info(
        "training copy settled published=%d discarded=%d waiting=%d",
        result.published,
        result.discarded,
        result.waiting,
    )
    return result
