"""리더보드와 내 순위 카드 (LB-01, LB-M). 규칙은 back-model.md 6절.

조회 때 그 게임의 user_game_ratings와 ai_models를 합쳐 전체 순위를 매긴다(MVP 규모, 따로 저장하지 않음).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Path, Query, Request
from pydantic.json_schema import SkipJsonSchema
from sqlalchemy import select
from sqlalchemy.orm import Session

from game_cat_api import elo as elo_math
from game_cat_api.db import DbSession
from game_cat_api.docs import ANON, SESSION, errors
from game_cat_api.docs import security as sec
from game_cat_api.errors import validation_error
from game_cat_api.models import AiModel, Game, Match, User, UserGameRating
from game_cat_api.routers.records import decode_cursor, encode_cursor
from game_cat_api.schemas import (
    GAME_ID_PATTERN,
    Leaderboard,
    LeaderboardAbove,
    LeaderboardAi,
    LeaderboardAiRow,
    LeaderboardFilter,
    LeaderboardMe,
    LeaderboardUser,
    LeaderboardUserRow,
)
from game_cat_api.security import load_session, require_user
from game_cat_api.services import FINISHED, get_game, ticks_to_ms

router = APIRouter(tags=["leaderboard"])

GameIdPath = Annotated[str, Path(pattern=GAME_ID_PATTERN, description="게임 ID")]
Limit = Annotated[int, Query(ge=1, le=100, description="한 페이지 개수")]
# 선택 쿼리이고 null 값은 없다(빠지면 첫 페이지)
Cursor = Annotated[str | SkipJsonSchema[None], Query(description="앞 응답의 next_cursor")]
REQUIRED_MATCHES = 5


@dataclass
class Row:
    kind: str
    elo: float
    sort_key: tuple[Any, ...]
    rank: int = 0
    user_id: uuid.UUID | None = None
    nickname: str | None = None
    rated_match_count: int = 0
    win_rate: float | None = None
    best_survived_ticks: int | None = None
    has_won_vs_ai: bool = False
    model: AiModel | None = None
    user_win_rate: float | None = None


def _ts(value: datetime | None) -> float:
    return value.timestamp() if value is not None else float("inf")


def _rate(wins: int, total: int) -> float | None:
    return None if total == 0 else round(wins / total, 3)


def _member_results(db: Session, game: Game) -> list[tuple[uuid.UUID, uuid.UUID, str]]:
    return list(
        db.execute(
            select(Match.user_id, Match.deployment_id, Match.result).where(
                Match.game_id == game.game_id,
                Match.user_id.is_not(None),
                Match.status.in_(FINISHED),
            )
        ).all()
    )


def ranking(db: Session, game: Game) -> list[Row]:
    """전체 순위. Elo 높은 순 → 유저 먼저 → (유저) 최고 버틴 시간 긴 순 → 먼저 기록한 순, (AI) 배포 순."""
    results = _member_results(db, game)
    by_user: dict[uuid.UUID, list[str]] = defaultdict(list)
    by_deployment: dict[uuid.UUID, list[str]] = defaultdict(list)
    for user_id, deployment_id, result in results:
        by_user[user_id].append(result)
        by_deployment[deployment_id].append(result)

    rows: list[Row] = []
    users = db.execute(
        select(UserGameRating, User.nickname)
        .join(User, User.user_id == UserGameRating.user_id)
        .where(
            UserGameRating.game_id == game.game_id,
            UserGameRating.rated_match_count >= REQUIRED_MATCHES,
            User.nickname.is_not(None),
        )
    ).all()
    for rating, nickname in users:
        user_results = by_user.get(rating.user_id, [])
        wins = sum(1 for r in user_results if r == "win")
        best = rating.best_survived_ticks
        rows.append(
            Row(
                kind="user",
                elo=rating.elo,
                sort_key=(
                    -rating.elo,
                    0,
                    -(best if best is not None else -1),
                    _ts(rating.last_rated_at),
                    str(rating.user_id),
                ),
                user_id=rating.user_id,
                nickname=nickname,
                rated_match_count=rating.rated_match_count,
                win_rate=_rate(wins, len(user_results)),
                best_survived_ticks=best,
                has_won_vs_ai=wins > 0,
            )
        )
    models = db.scalars(
        select(AiModel).where(
            AiModel.game_id == game.game_id,
            AiModel.retired_at.is_(None),
            AiModel.elo.is_not(None),
        )
    ).all()
    for model in models:
        assert model.elo is not None
        model_results = by_deployment.get(model.deployment_id, [])
        rows.append(
            Row(
                kind="ai",
                elo=model.elo,
                sort_key=(
                    -model.elo,
                    1,
                    0,
                    model.deployed_at.timestamp(),
                    str(model.deployment_id),
                ),
                model=model,
                user_win_rate=_rate(
                    sum(1 for r in model_results if r == "win"), len(model_results)
                ),
            )
        )
    rows.sort(key=lambda r: r.sort_key)
    for index, row in enumerate(rows, start=1):
        row.rank = index
    return rows


def _cursor_key(cursor: str) -> tuple[Any, ...]:
    value = decode_cursor(cursor)
    types = (float, int, (int, float), float, str)
    if len(value) != 5 or not all(isinstance(v, t) for v, t in zip(value, types, strict=True)):
        raise validation_error("cursor", "INVALID_FORMAT", "cursor is invalid")
    return tuple(float(v) if i in (0, 3) else v for i, v in enumerate(value))


def _jsonable_key(key: tuple[Any, ...]) -> list[Any]:
    # inf(시각 없음)는 JSON에 없으므로 아주 큰 값으로 바꾼다.
    return [1e300 if isinstance(v, float) and v == float("inf") else v for v in key]


def _to_item(row: Row, me: uuid.UUID | None) -> LeaderboardUserRow | LeaderboardAiRow:
    elo = elo_math.display(row.elo)
    if row.kind == "user":
        assert row.nickname is not None
        return LeaderboardUserRow(
            rank=row.rank,
            kind="user",
            elo=elo,
            is_me=me is not None and row.user_id == me,
            user=LeaderboardUser(
                nickname=row.nickname,
                rated_match_count=row.rated_match_count,
                win_rate=row.win_rate,
                best_survived_ms=ticks_to_ms(row.best_survived_ticks),
                has_won_vs_ai=row.has_won_vs_ai,
            ),
        )
    model = row.model
    assert model is not None
    return LeaderboardAiRow(
        rank=row.rank,
        kind="ai",
        elo=elo,
        is_me=False,
        ai=LeaderboardAi(
            opponent_id=model.opponent_id,
            name=model.name,
            difficulty=model.difficulty,  # type: ignore[arg-type]
            algorithm=model.algorithm,  # type: ignore[arg-type]
            user_win_rate=row.user_win_rate,
            deployed_at=model.deployed_at,
        ),
    )


@router.get(
    "/games/{game_id}/leaderboard",
    operation_id="getLeaderboard",
    summary="리더보드 (LB-01, LB-M)",
    response_model=Leaderboard,
    responses={200: {"description": "리더보드 한 페이지"}, **errors(404, 422, 500)},
    openapi_extra=sec(ANON, SESSION),
)
def get_leaderboard(
    game_id: GameIdPath,
    request: Request,
    db: DbSession,
    row_filter: Annotated[
        LeaderboardFilter, Query(alias="filter", description="행 종류 필터")
    ] = "all",
    limit: Limit = 50,
    cursor: Cursor = None,
) -> Leaderboard:
    game = get_game(db, game_id)
    after = _cursor_key(cursor) if cursor else None
    # 세션이 만료·무효여도 401을 주지 않고 게스트처럼 답한다.
    auth = load_session(request, db)
    me = auth.user.user_id if auth.user else None
    rows = [r for r in ranking(db, game) if row_filter == "all" or r.kind == row_filter]
    if after is not None:
        rows = [r for r in rows if _jsonable_key(r.sort_key) > list(after)]
    page = rows[:limit]
    next_cursor = (
        encode_cursor(_jsonable_key(page[-1].sort_key)) if len(rows) > limit and page else None
    )
    return Leaderboard(items=[_to_item(r, me) for r in page], next_cursor=next_cursor)


@router.get(
    "/games/{game_id}/leaderboard/me",
    operation_id="getMyLeaderboardCard",
    summary="내 순위 카드 (LB-01)",
    response_model=LeaderboardMe,
    responses={200: {"description": "내 순위 카드"}, **errors(401, 404, 422, 500)},
    openapi_extra=sec(SESSION),
)
def get_my_leaderboard_card(game_id: GameIdPath, request: Request, db: DbSession) -> LeaderboardMe:
    _, user = require_user(request, db)
    game = get_game(db, game_id)
    rating = db.get(UserGameRating, (user.user_id, game.game_id))
    has_won = (
        db.scalar(
            select(Match.match_id)
            .where(
                Match.user_id == user.user_id,
                Match.game_id == game.game_id,
                Match.result == "win",
                Match.status.in_(FINISHED),
            )
            .limit(1)
        )
        is not None
    )
    rows = ranking(db, game)
    index = next((i for i, r in enumerate(rows) if r.user_id == user.user_id), None)
    above = None
    rank = None
    if index is not None:
        rank = rows[index].rank
        if index > 0:
            prev = rows[index - 1]
            prev_elo = elo_math.display(prev.elo)
            my_elo = elo_math.display(rows[index].elo)
            above = LeaderboardAbove(
                kind=prev.kind,  # type: ignore[arg-type]
                opponent_id=prev.model.opponent_id if prev.model else None,
                name=prev.model.name if prev.model else (prev.nickname or ""),
                elo=prev_elo,
                elo_gap=max(0, prev_elo - my_elo),
            )
    return LeaderboardMe(
        game_id=game.game_id,
        rank=rank,
        elo=elo_math.display(rating.elo) if rating else 1000,
        rated_match_count=rating.rated_match_count if rating else 0,
        required_matches=REQUIRED_MATCHES,
        has_won_vs_ai=has_won,
        above=above,
    )
