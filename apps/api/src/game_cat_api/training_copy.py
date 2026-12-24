"""학습용 익명 사본(back-model.md 7절). 경기 전체가 아니라 랠리 단위로, 원본을 지울 때만 만든다.

**지금은 꺼져 있다**(`TRAINING_COPY_ENABLED`, 기본 false). 끝까지 한 50판 묶음에서도 서브 속도로 시드를
되찾을 수 있기 때문이다(#73 F01, 높음, 열림). 서브 속도를 서버 난수로 바꾸거나 묶음 기준을 올리고
Security 재검수를 통과한 뒤에만 켠다. 꺼져 있으면 랠리를 꺼내지도 쓰지도 않는다. 원본 삭제와 경기 행의 값 비우기는 그대로 한다.

매일 정리 작업이 두 함수를 부른다.
1. `take(match, delete_original)`: 원본에서 랠리를 꺼내 메모리에 두고 원본을 지운다. 경기 행에 남은 값
   가운데 랠리와 맞춰 볼 수 있는 것을 비우거나 뭉갠다.
2. `settle(db)`: 경기 행을 먼저 커밋하고, 이번 실행에서 모은 랠리를 묶음마다 `training_rallies`에
   넣거나 버린다. 같은 세션으로 불러야 한다.

묶음은 이번 실행에서 원본을 지운 (게임, 규칙 버전, 상대, 달)이다. 경기 50판과 플레이어 10명을 채우고,
한 사람의 경기가 20%를 넘지 않아야 넣는다. 원본은 경기 시작 60일에 지우므로 기준에 못 미친 조각을
다음 실행까지 두면 60일을 넘긴다. 그래서 기다리게 하지 않고 바로 버린다(오너 2026-12-24).

지켜야 할 것:
- 점수를 보는 AI의 입력은 점수를, 점수는 경기를 드러낸다. 등록 때 "점수를 보지 않음"을 확인한 배포
  (`SCORE_BLIND_KEY`)의 경기만 사본으로 만든다. 표시가 없으면 만들지 않는다.
- 끝까지 한 경기(`completed`)만 묶음 기준으로 세고 사본으로 만든다. 포기와 30분 상한 경기는 랠리가
  한두 개일 수 있어, 섞이면 묶음의 랠리 수가 적어지고 서브 속도만으로 시드를 되찾을 수 있다.
- 원본과 사본을 잇는 값(경기 번호, 시드, 점수, 랠리 순서, 만든 시각)을 테이블에도 로그에도 남기지 않는다.
- PostgreSQL은 행마다 쓴 트랜잭션 번호(xmin)와 저장 위치(ctid)를 숨은 칸에 둔다. 경기 행과 랠리를 한
  트랜잭션에서 쓰면 이어진다. 그래서 랠리는 `settle`만, 섞어서, 다른 트랜잭션으로 쓴다.
  `settle` 전에 멈추면 모아 둔 랠리는 버려진다(사본을 잃을 뿐 이어지지는 않는다).
- 사본을 만들지 못해도 원본 삭제는 막지 않는다(60일 보관이 먼저다).
"""

from __future__ import annotations

import base64
import logging
import random
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC
from typing import Any

from sqlalchemy import insert
from sqlalchemy.orm import Session, object_session
from volley_core import constants as core
from volley_core.core import init, is_terminal, step
from volley_core.replay import GAME_ID as VOLLEY_GAME_ID

from game_cat_api import storage
from game_cat_api.ai_check import SCORE_BLIND_KEY
from game_cat_api.config import get_settings
from game_cat_api.models import AiModel, Match, TrainingRally

logger = logging.getLogger("game_cat_api")

MIN_MATCHES = 50
MIN_PLAYERS = 10
# 한 사람의 경기가 묶음에서 차지할 수 있는 최대 비율(%)
MAX_PLAYER_PERCENT = 20
# 경기 행에 남기는 길이의 단위: 1분
FRAMES_BUCKET = 60 * 60

SIDES = ("user", "ai")
_shuffle = random.SystemRandom().shuffle
# `take`가 모은 랠리를 두는 `Session.info`의 키
_TAKEN = "training_copy_taken"

# (게임, 규칙 버전, 상대, 달 `2026-10`)
Group = tuple[str, int, str, str]


@dataclass
class _Taken:
    """이번 실행에서 원본을 지운 경기의 랠리와, 묶음마다 플레이어별 경기 수. 메모리에만 둔다."""

    rallies: list[tuple[Group, dict[str, Any]]] = field(default_factory=list)
    matches: Counter[tuple[Group, uuid.UUID]] = field(default_factory=Counter)


@dataclass(frozen=True)
class SettleResult:
    published: int = 0
    discarded: int = 0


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


def _read_original(db: Session, match: Match) -> tuple[str, list[dict[str, Any]]] | None:
    """(상대, 랠리). 사본을 만들 수 없으면 None."""
    if not get_settings().training_copy_enabled:
        return None
    if match.status != "completed":
        return None
    # 지금 배포가 아니라 이 경기를 둔 배포를 본다.
    deployment = db.get(AiModel, match.deployment_id)
    if deployment is None or deployment.model.get(SCORE_BLIND_KEY) is not True:
        return None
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


def take(match: Match, delete_original: Callable[[], object]) -> None:
    """원본을 지우고 랠리를 메모리에 모은다. 커밋은 부른 쪽이 하고, 실행 끝에 `settle`을 부른다.

    `delete_original`이 예외를 내면 아무것도 바꾸지 않고 그대로 올린다. 원본이 남은 채 사본이
    생기거나, 다시 돌렸을 때 사본이 두 벌 생기지 않는다.
    """
    db = object_session(match)
    assert db is not None
    original = _read_original(db, match)
    delete_original()
    _blur(match)
    if original is None or not original[1]:
        return
    opponent_id, rallies = original
    group = (
        match.game_id,
        core.RULES_VERSION,
        opponent_id,
        f"{match.started_at.astimezone(UTC):%Y-%m}",
    )
    player = match.user_id or match.guest_id
    assert player is not None
    taken: _Taken = db.info.setdefault(_TAKEN, _Taken())
    taken.rallies += [(group, rally) for rally in rallies]
    taken.matches[(group, player)] += 1


def _publishable(players: Counter[uuid.UUID]) -> bool:
    """경기 수, 플레이어 수, 한 사람의 비중. `players`는 플레이어별 경기 수다."""
    total = players.total()
    return (
        total >= MIN_MATCHES
        and len(players) >= MIN_PLAYERS
        and max(players.values()) * 100 <= total * MAX_PLAYER_PERCENT
    )


def settle(db: Session) -> SettleResult:
    """이번 실행에서 모은 랠리를 묶음마다 내보내거나 버린다. 남겨 두는 것은 없다. 스스로 커밋한다.

    실패하면 예외를 그대로 올린다. 부른 작업도 실패로 끝나야 한다(이번에 모은 랠리는 잃는다).
    """
    # 경기 행을 바꾼 트랜잭션과 나눈다.
    db.commit()
    taken: _Taken = db.info.pop(_TAKEN, None) or _Taken()
    if not get_settings().training_copy_enabled:
        return SettleResult(discarded=len(taken.rallies))
    players: dict[Group, Counter[uuid.UUID]] = defaultdict(Counter)
    for (group, player), count in taken.matches.items():
        players[group][player] += count
    ready = {group for group, counts in players.items() if _publishable(counts)}
    names = ("game_id", "rules_version", "opponent_id", "period")
    publish = [
        {"sample_id": uuid.uuid4(), **dict(zip(names, group, strict=True)), **rally}
        for group, rally in taken.rallies
        if group in ready
    ]
    _shuffle(publish)
    if publish:
        db.execute(insert(TrainingRally), publish)
    db.commit()
    result = SettleResult(len(publish), len(taken.rallies) - len(publish))
    logger.info(
        "training copy settled published=%d discarded=%d", result.published, result.discarded
    )
    return result
