"""학습용 익명 사본(back-model.md 7절). 경기 전체가 아니라 랠리 단위로, 원본을 지울 때만 만든다.

매일 정리 작업이 두 함수를 부른다.
1. `take(match, delete_original)`: 원본에서 랠리를 꺼내 메모리에 두고 원본을 지운다. 경기 행에 남은 값
   가운데 랠리와 맞춰 볼 수 있는 것을 비우거나 뭉갠다. 랠리는 아직 DB에 쓰지 않는다.
2. `settle(db, now=now)`: 경기 행을 먼저 커밋하고, 모아 둔 랠리를 대기 행과 섞어 새 트랜잭션으로 쓴다.
   원본이 모두 지워진 달의 묶음은 `training_rallies`에 한 번에 넣는다. 같은 세션으로 불러야 한다.

묶음은 (게임, 규칙 버전, 상대, 달)이고 경기 50판과 플레이어 10명을 채우고, 한 사람의 경기가 20%를
넘지 않아야 넣는다. 못 채운 달은
분기가 끝날 때 같은 분기의 남은 달과 합쳐 다시 보고, 그래도 모자라면 버린다. 랠리가 기다리는 기간은 최대 석 달이다.
플레이어 수는 분기 묶음마다 새로 만든 무작위 솔트의 해시로 세고, 묶음이 끝나면 해시와 솔트를 지운다.

지켜야 할 것:
- 원본과 사본을 잇는 값(경기 번호, 시드, 점수, 랠리 순서, 만든 시각)을 테이블에도 로그에도 남기지 않는다.
- PostgreSQL은 행마다 쓴 트랜잭션 번호(xmin)와 저장 위치(ctid)를 숨은 칸에 둔다. 경기 행과 랠리를 한
  트랜잭션에서 쓰면 이어진다. 그래서 대기 테이블은 `settle`만 쓰고, 매번 모든 행을 섞어 다시 쓴다.
  `settle` 전에 멈추면 모아 둔 랠리는 버려진다(사본을 잃을 뿐 이어지지는 않는다).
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
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, insert, select, text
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
# 한 사람의 경기가 묶음에서 차지할 수 있는 최대 비율(%)
MAX_PLAYER_PERCENT = 20
# 경기 행에 남기는 길이의 단위: 1분
FRAMES_BUCKET = 60 * 60

SIDES = ("user", "ai")
_LOCK_KEY = 450003
_shuffle = random.SystemRandom().shuffle
# `take`가 모은 랠리를 두는 `Session.info`의 키
_TAKEN = "training_copy_taken"

# (게임, 규칙 버전, 상대, 달)
Group = tuple[str, int, str, date]


@dataclass
class _Taken:
    """이번 실행에서 원본을 지운 경기의 랠리와, 묶음마다 플레이어별 경기 수. 메모리에만 둔다."""

    rallies: list[tuple[Group, dict[str, Any]]] = field(default_factory=list)
    matches: Counter[tuple[Group, uuid.UUID]] = field(default_factory=Counter)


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


def take(match: Match, delete_original: Callable[[], object]) -> None:
    """원본을 지우고 랠리를 메모리에 모은다. 커밋은 부른 쪽이 하고, 실행 끝에 `settle`을 부른다.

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
    group = (
        match.game_id,
        core.RULES_VERSION,
        opponent_id,
        date(started.year, started.month, 1),
    )
    player = match.user_id or match.guest_id
    assert player is not None
    taken: _Taken = db.info.setdefault(_TAKEN, _Taken())
    taken.rallies += [(group, rally) for rally in rallies]
    taken.matches[(group, player)] += 1


def _add_months(month: date, count: int) -> date:
    index = month.year * 12 + month.month - 1 + count
    return date(index // 12, index % 12 + 1, 1)


def _originals_gone(end: date, now: datetime) -> bool:
    """`end`(다음 기간의 첫날) 전에 시작한 경기의 원본이 모두 기한을 넘겼는지."""
    return now >= datetime(end.year, end.month, 1, tzinfo=UTC) + ORIGINAL_RETENTION


def _publishable(players: Iterable[Counter[str]]) -> bool:
    """경기 수, 플레이어 수, 한 사람의 비중. `players`는 달마다 플레이어 해시별 경기 수다."""
    counts: Counter[str] = Counter()
    for month in players:
        counts.update(month)
    total = counts.total()
    return (
        total >= MIN_MATCHES
        and len(counts) >= MIN_PLAYERS
        and max(counts.values()) * 100 <= total * MAX_PLAYER_PERCENT
    )


def _periods(months: dict[Group, Counter[str]], now: datetime) -> dict[Group, str | None]:
    """끝난 묶음마다 내보낼 기간 이름, 버릴 묶음은 None. 더 기다릴 묶음은 넣지 않는다."""
    decided: dict[Group, str | None] = {}
    quarters: dict[tuple, list[Group]] = defaultdict(list)
    for group, counts in months.items():
        month = group[3]
        if _originals_gone(_add_months(month, 1), now) and _publishable([counts]):
            decided[group] = f"{month:%Y-%m}"
        else:
            quarters[(*group[:3], _quarter(month))].append(group)
    for (*_, quarter), groups in quarters.items():
        if _originals_gone(_add_months(quarter, 3), now):
            enough = _publishable(months[group] for group in groups)
            name = f"{quarter:%Y}-Q{quarter.month // 3 + 1}"
            decided.update(dict.fromkeys(groups, name if enough else None))
    return decided


def _named(group: Group) -> dict[str, Any]:
    return dict(zip(("game_id", "rules_version", "opponent_id", "month"), group, strict=True))


def _take_all(db: Session, model: type) -> list[dict[str, Any]]:
    """테이블의 모든 행을 지우면서 읽는다."""
    columns = [c for c in model.__table__.columns if c.name != "sample_id"]
    return [dict(row) for row in db.execute(delete(model).returning(*columns)).mappings()]


def _group_of(row: dict[str, Any]) -> Group:
    return row.pop("game_id"), row.pop("rules_version"), row.pop("opponent_id"), row.pop("month")


def _salt(db: Session, group: Group) -> bytes:
    """분기 묶음의 솔트. 없으면 새로 만든다."""
    key = {**_named(group), "quarter": _quarter(group[3])}
    del key["month"]
    row = db.get(TrainingPendingSalt, key)
    if row is None:
        row = TrainingPendingSalt(**key, salt=secrets.token_bytes(32))
        db.add(row)
        db.flush()
    return row.salt


def settle(db: Session, *, now: datetime) -> SettleResult:
    """모아 둔 랠리를 대기 행과 섞어 다시 쓰고, 끝난 묶음은 내보내거나 버린다. 스스로 커밋한다.

    실패하면 예외를 그대로 올린다. 부른 작업도 실패로 끝나야 한다(이번에 모은 랠리는 잃는다).
    """
    # 경기 행을 바꾼 트랜잭션과 나눈다.
    db.commit()
    taken: _Taken = db.info.pop(_TAKEN, None) or _Taken()
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK_KEY})

    months: dict[Group, Counter[str]] = defaultdict(Counter)
    for row in _take_all(db, TrainingPendingPlayer):
        months[_group_of(row)][row["player_hash"]] += row["match_count"]
    for (group, player), count in taken.matches.items():
        digest = hmac.new(_salt(db, group), str(player).encode(), hashlib.sha256).hexdigest()
        months[group][digest] += count
    decided = _periods(months, now)

    rallies = [(_group_of(row), row) for row in _take_all(db, TrainingPendingRally)]
    rallies += taken.rallies
    _shuffle(rallies)
    publish: list[dict[str, Any]] = []
    keep: list[dict[str, Any]] = []
    for group, rally in rallies:
        row = {"sample_id": uuid.uuid4(), **_named(group), **rally}
        if group not in decided:
            keep.append(row)
        elif (period := decided[group]) is not None:
            del row["month"]
            publish.append({**row, "period": period})
    players = [
        {**_named(group), "player_hash": digest, "match_count": count}
        for group, counts in months.items()
        if group not in decided
        for digest, count in counts.items()
    ]
    _shuffle(players)
    for model, rows in (
        (TrainingRally, publish),
        (TrainingPendingRally, keep),
        (TrainingPendingPlayer, players),
    ):
        if rows:
            db.execute(insert(model), rows)
    for salt in db.scalars(select(TrainingPendingSalt)):
        if _originals_gone(_add_months(salt.quarter, 3), now):
            db.delete(salt)
    db.commit()
    result = SettleResult(len(publish), len(rallies) - len(publish) - len(keep), len(keep))
    logger.info(
        "training copy settled published=%d discarded=%d waiting=%d",
        result.published,
        result.discarded,
        result.waiting,
    )
    return result
