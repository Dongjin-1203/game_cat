"""여러 라우터가 함께 쓰는 도메인 처리: 게임·상대 조회, 기한 지난 경기 정리, Elo 다시 계산."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.orm import Session
from volley_core import NUM_ACTIONS, OBS_SIZE
from volley_core.constants import RULES_VERSION
from volley_core.replay import GAME_ID as VOLLEY_GAME_ID

from game_cat_api import elo as elo_math
from game_cat_api.errors import not_found
from game_cat_api.models import AiModel, Game, Match, UserGameRating
from game_cat_api.schemas import MatchRecord, OpponentRef
from game_cat_api.security import utcnow

FINISHED = ("completed", "forfeit")

# 게임별 코어 상수(design.md 4-1). 값은 Python 게임 코어 패키지에서 읽는다.
CORE_SHAPE: dict[str, dict[str, int]] = {
    VOLLEY_GAME_ID: {
        "rules_version": RULES_VERSION,
        "obs_size": OBS_SIZE,
        "num_actions": NUM_ACTIONS,
    }
}


def ticks_to_ms(ticks: int | None) -> int | None:
    """round(틱 × 1000 / 60). 50t/3의 소수는 0, 1/3, 2/3뿐이라 (50t + 1) // 3과 같다."""
    if ticks is None:
        return None
    return (50 * ticks + 1) // 3


def get_game(db: Session, game_id: str) -> Game:
    game = db.get(Game, game_id)
    if game is None:
        raise not_found()
    return game


def is_compatible(game: Game, model: AiModel) -> bool:
    shape = CORE_SHAPE.get(game.game_id)
    if shape is None:
        return False
    spec = model.model or {}
    return (
        spec.get("rules_version") == game.rules_version == shape["rules_version"]
        and spec.get("obs_size") == shape.get("obs_size")
        and spec.get("num_actions") == shape.get("num_actions")
    )


def current_opponents(db: Session, game: Game) -> list[AiModel]:
    rows = db.scalars(
        select(AiModel).where(AiModel.game_id == game.game_id, AiModel.retired_at.is_(None))
    ).all()
    return [m for m in rows if is_compatible(game, m)]


def opponent_ref(model: AiModel) -> OpponentRef:
    return OpponentRef(
        opponent_id=model.opponent_id,
        name=model.name,
        difficulty=model.difficulty,  # type: ignore[arg-type]
        algorithm=model.algorithm,  # type: ignore[arg-type]
    )


def match_record(match: Match) -> MatchRecord:
    return MatchRecord(
        won=match.result == "win",
        survived_ms=ticks_to_ms(match.survived_ticks),
        user_score=match.user_score or 0,
        ai_score=match.ai_score or 0,
    )


def elo_delta(match: Match) -> int | None:
    if match.user_elo_before is None or match.user_elo_after is None:
        return None
    return elo_math.display(match.user_elo_after) - elo_math.display(match.user_elo_before)


def expire_overdue(
    db: Session,
    *,
    now: datetime | None = None,
    user_id: uuid.UUID | None = None,
    guest_id: uuid.UUID | None = None,
    game_id: str | None = None,
) -> set[tuple[uuid.UUID, str]]:
    """`started`인 채 제출 기한이 지난 경기를 0 : 0 포기 패로 끝낸다(back-model.md 4절).

    돌려주는 값은 Elo를 다시 계산해야 하는 (회원, 게임) 조합이다. 호출한 쪽이 다시 계산한다.
    """
    now = now or utcnow()
    query = select(Match).where(Match.status == "started", Match.submit_deadline <= now)
    if user_id is not None:
        query = query.where(Match.user_id == user_id)
    if guest_id is not None:
        query = query.where(Match.guest_id == guest_id, Match.user_id.is_(None))
    if game_id is not None:
        query = query.where(Match.game_id == game_id)
    touched: set[tuple[uuid.UUID, str]] = set()
    for match in db.scalars(query.with_for_update(skip_locked=True)).all():
        match.status = "forfeit"
        match.result = "loss"
        match.user_score = 0
        match.ai_score = 0
        match.frames = 0
        match.survived_ticks = None
        match.is_best_survival = False
        if match.user_id is not None:
            touched.add((match.user_id, match.game_id))
    db.flush()
    return touched


def lock_rating(db: Session, user_id: uuid.UUID, game_id: str) -> UserGameRating:
    """그 회원·게임의 Elo 행을 만들고(없으면) 잠근다. 같은 회원의 결과 처리를 순서대로 하게 한다."""
    db.execute(
        text(
            "INSERT INTO user_game_ratings (user_id, game_id, elo, rated_match_count) "
            "VALUES (:user_id, :game_id, 1000, 0) ON CONFLICT DO NOTHING"
        ),
        {"user_id": user_id, "game_id": game_id},
    )
    rating = db.scalar(
        select(UserGameRating)
        .where(UserGameRating.user_id == user_id, UserGameRating.game_id == game_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert rating is not None
    return rating


def recompute_rating(db: Session, user_id: uuid.UUID, game_id: str) -> UserGameRating:
    """그 회원·게임의 결과가 정해진 경기를 started_at 순서로 1000부터 다시 계산한다(ai-plan 2-6).

    각 경기의 user_elo_before·after와 user_game_ratings의 집계 칸을 함께 바꾼다. 같은 입력이면 같은 결과다.
    """
    rating = lock_rating(db, user_id, game_id)
    matches = db.scalars(
        select(Match)
        .where(Match.user_id == user_id, Match.game_id == game_id, Match.status.in_(FINISHED))
        .order_by(Match.started_at, Match.match_id)
    ).all()
    steps, final_elo, rated = elo_math.replay_history(
        [
            elo_math.RatedMatch(
                ai_elo=m.ai_elo_at_match,
                user_score=m.user_score or 0,
                ai_score=m.ai_score or 0,
                forfeit=m.status == "forfeit",
            )
            for m in matches
        ]
    )
    last_rated_at = None
    for match, step in zip(matches, steps, strict=True):
        match.user_elo_before = step.before
        match.user_elo_after = step.after
        if step.after is not None:
            last_rated_at = match.started_at
    best = [
        m.survived_ticks
        for m in matches
        if m.status == "completed" and m.survived_ticks is not None
    ]
    rating.elo = final_elo
    rating.rated_match_count = rated
    rating.best_survived_ticks = max(best) if best else None
    rating.last_rated_at = last_rated_at
    rating.updated_at = utcnow()
    db.flush()
    return rating
