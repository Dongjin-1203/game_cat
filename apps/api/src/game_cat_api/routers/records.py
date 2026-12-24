"""내 전적 지표·경기 목록·리플레이, 기록 삭제 (S-01, V-01, 계정 화면). 규칙은 back-model.md 5·7절."""

from __future__ import annotations

import base64
import binascii
import json
import logging
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response
from pydantic.json_schema import SkipJsonSchema
from sqlalchemy import and_, or_, select

from game_cat_api import elo as elo_math
from game_cat_api import ratelimit, storage
from game_cat_api.config import get_settings
from game_cat_api.db import DbSession
from game_cat_api.deletion import delete_game_records
from game_cat_api.docs import SESSION, errors, required_body
from game_cat_api.docs import security as sec
from game_cat_api.errors import not_found, validation_error
from game_cat_api.models import AiModel, Match, UserGameRating
from game_cat_api.retention import replay_expired
from game_cat_api.routers.me import require_confirm
from game_cat_api.schemas import (
    GAME_ID_PATTERN,
    DeleteConfirmRequest,
    MatchResultFilter,
    MyMatchItem,
    MyMatchList,
    MyStats,
    Replay,
    ReplayView,
)
from game_cat_api.security import require_origin, require_user, utcnow
from game_cat_api.services import (
    FINISHED,
    elo_delta,
    get_game,
    match_record,
    opponent_ref,
    ticks_to_ms,
)

logger = logging.getLogger("game_cat_api")

router = APIRouter(tags=["records"])

GameIdPath = Annotated[str, Path(pattern=GAME_ID_PATTERN, description="게임 ID")]
MatchIdPath = Annotated[uuid.UUID, Path(description="경기 ID")]
Limit = Annotated[int, Query(ge=1, le=100, description="한 페이지 개수")]
# 선택 쿼리이고 null 값은 없다(빠지면 첫 페이지)
Cursor = Annotated[str | SkipJsonSchema[None], Query(description="앞 응답의 next_cursor")]
RECENT = 10


def _rate(wins: int, total: int) -> float | None:
    return None if total == 0 else round(wins / total, 3)


@router.get(
    "/games/{game_id}/me/stats",
    operation_id="getMyStats",
    summary="내 전적 지표 (S-01 지표 카드, H-01 회원 영역)",
    response_model=MyStats,
    responses={200: {"description": "전적 지표"}, **errors(401, 404, 422, 500)},
    openapi_extra=sec(SESSION),
)
def get_my_stats(game_id: GameIdPath, request: Request, db: DbSession) -> MyStats:
    _, user = require_user(request, db)
    game = get_game(db, game_id)
    rating = db.get(UserGameRating, (user.user_id, game.game_id))
    matches = db.scalars(
        select(Match)
        .where(
            Match.user_id == user.user_id,
            Match.game_id == game.game_id,
            Match.status.in_(FINISHED),
        )
        .order_by(Match.started_at, Match.match_id)
    ).all()
    wins_seq = [m.result == "win" for m in matches]
    best_streak = streak = 0
    for won in wins_seq:
        streak = streak + 1 if won else 0
        best_streak = max(best_streak, streak)
    current = 0
    for won in reversed(wins_seq):
        if not won:
            break
        current += 1
    recent = wins_seq[-RECENT:]
    rated = [m for m in matches if m.user_elo_after is not None]
    return MyStats(
        game_id=game.game_id,
        elo=elo_math.display(rating.elo) if rating else 1000,
        elo_delta_last=elo_delta(rated[-1]) if rated else None,
        rated_match_count=rating.rated_match_count if rating else 0,
        wins=sum(wins_seq),
        losses=len(wins_seq) - sum(wins_seq),
        forfeits=sum(1 for m in matches if m.status == "forfeit"),
        win_rate=_rate(sum(wins_seq), len(wins_seq)),
        recent10_win_rate=_rate(sum(recent), len(recent)),
        current_streak=current,
        best_streak=best_streak,
        best_survived_ms=ticks_to_ms(rating.best_survived_ticks) if rating else None,
    )


def encode_cursor(values: list) -> str:
    raw = json.dumps(values, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_cursor(cursor: str) -> list:
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        value = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (binascii.Error, ValueError, UnicodeError):
        raise validation_error("cursor", "INVALID_FORMAT", "cursor is invalid") from None
    if not isinstance(value, list):
        raise validation_error("cursor", "INVALID_FORMAT", "cursor is invalid")
    return value


def _match_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    value = decode_cursor(cursor)
    try:
        started_at, match_id = value
        return datetime.fromisoformat(started_at), uuid.UUID(match_id)
    except (TypeError, ValueError):
        raise validation_error("cursor", "INVALID_FORMAT", "cursor is invalid") from None


@router.get(
    "/games/{game_id}/me/matches",
    operation_id="listMyMatches",
    summary="내 경기 목록 (S-01)",
    response_model=MyMatchList,
    responses={200: {"description": "경기 목록"}, **errors(401, 404, 422, 500)},
    openapi_extra=sec(SESSION),
)
def list_my_matches(
    game_id: GameIdPath,
    request: Request,
    db: DbSession,
    result: Annotated[MatchResultFilter, Query(description="결과 필터")] = "all",
    limit: Limit = 50,
    cursor: Cursor = None,
) -> MyMatchList:
    _, user = require_user(request, db)
    game = get_game(db, game_id)
    query = select(Match).where(
        Match.user_id == user.user_id,
        Match.game_id == game.game_id,
        Match.status.in_(FINISHED),
    )
    if result != "all":
        query = query.where(Match.result == result)
    if cursor:
        started_at, last_id = _match_cursor(cursor)
        query = query.where(
            or_(
                Match.started_at < started_at,
                and_(Match.started_at == started_at, Match.match_id < last_id),
            )
        )
    rows = db.scalars(
        query.order_by(Match.started_at.desc(), Match.match_id.desc()).limit(limit + 1)
    ).all()
    page = rows[:limit]
    models = {
        m.deployment_id: m
        for m in db.scalars(
            select(AiModel).where(AiModel.deployment_id.in_({r.deployment_id for r in page}))
        )
    }
    now = utcnow()
    items = [
        MyMatchItem(
            match_id=m.match_id,
            started_at=m.started_at,
            opponent=opponent_ref(models[m.deployment_id]),
            status=m.status,  # type: ignore[arg-type]
            result=m.result,  # type: ignore[arg-type]
            record=match_record(m),
            elo_delta=elo_delta(m),
            migrated_from_guest=m.migrated_from_guest,
            replay_available=m.replay_key is not None and not replay_expired(m.started_at, now),
        )
        for m in page
    ]
    next_cursor = None
    if len(rows) > limit:
        last = page[-1]
        next_cursor = encode_cursor([last.started_at.isoformat(), str(last.match_id)])
    return MyMatchList(items=items, next_cursor=next_cursor)


@router.delete(
    "/games/{game_id}/me/matches",
    operation_id="deleteMyMatches",
    summary="이 게임의 내 기록 삭제 (계정 화면)",
    status_code=204,
    response_class=Response,
    responses={
        204: {"description": "기록 삭제 완료(본문 없음)"},
        **errors(401, 404, 409, 422, 429, 500),
    },
    openapi_extra=required_body(sec(SESSION)),
)
def delete_my_matches(
    game_id: GameIdPath,
    request: Request,
    db: DbSession,
    body: DeleteConfirmRequest = None,  # type: ignore[assignment]
) -> Response:
    require_origin(request)
    _, user = require_user(request, db)
    require_confirm(body, user)
    game = get_game(db, game_id)
    settings = get_settings()
    ratelimit.hit(
        db, f"delete:user:{user.user_id}", settings.rate_delete_user, settings.rate_hour_window
    )
    deleted = delete_game_records(db, user.user_id, game.game_id)
    logger.info("records deleted matches=%d replays=%d", deleted.matches, deleted.replays)
    return Response(status_code=204)


@router.get(
    "/games/{game_id}/me/matches/{match_id}/replay",
    operation_id="getMyMatchReplay",
    summary="내 경기 리플레이 (V-01)",
    response_model=ReplayView,
    responses={200: {"description": "리플레이"}, **errors(401, 404, 422, 500)},
    openapi_extra=sec(SESSION),
)
def get_my_match_replay(
    game_id: GameIdPath, match_id: MatchIdPath, request: Request, db: DbSession
) -> ReplayView:
    _, user = require_user(request, db)
    game = get_game(db, game_id)
    match = db.get(Match, match_id)
    # 남의 경기, 없는 경기, 경로의 게임과 다른 경기, 지워졌거나 60일이 지난 리플레이는 모두 404.
    if (
        match is None
        or match.user_id != user.user_id
        or match.game_id != game.game_id
        or match.status not in FINISHED
        or match.replay_key is None
        or replay_expired(match.started_at, utcnow())
    ):
        raise not_found()
    document = storage.load(match.replay_key)
    if document is None:
        raise not_found()
    model = db.get(AiModel, match.deployment_id)
    assert model is not None
    return ReplayView(
        game_id=match.game_id,
        match_id=match.match_id,
        started_at=match.started_at,
        opponent=opponent_ref(model),
        status=match.status,  # type: ignore[arg-type]
        result=match.result,  # type: ignore[arg-type]
        user_side=match.user_side,  # type: ignore[arg-type]
        record=match_record(match),
        frames=match.frames or 0,
        point_frames=list(match.point_frames or []),
        replay=Replay.model_validate(
            {k: document[k] for k in ("game_id", "version", "rules_version", "seed", "inputs")}
        ),
    )
