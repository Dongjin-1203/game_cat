"""게스트 기록 수와 기록 이전 (L-01, S-02). 규칙은 back-model.md 5절 게스트 기록 이전."""

from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import func, select

from game_cat_api import elo as elo_math
from game_cat_api.db import DbSession
from game_cat_api.docs import ANON, CLEAR_GUEST_COOKIE, GUEST, SESSION, errors
from game_cat_api.docs import security as sec
from game_cat_api.errors import error_body
from game_cat_api.models import Guest, Match
from game_cat_api.schemas import GuestClaimGame, GuestClaimResponse, GuestSummary
from game_cat_api.security import (
    CLAIM_WINDOW,
    clear_guest_cookie,
    load_guest,
    require_origin,
    require_user,
    utcnow,
)
from game_cat_api.services import FINISHED, expire_overdue, recompute_rating, ticks_to_ms

router = APIRouter(tags=["guests"])


@router.get(
    "/guests/me",
    operation_id="getGuestSummary",
    summary="이 브라우저의 게스트 경기 수 (L-01, S-02)",
    response_model=GuestSummary,
    responses={200: {"description": "게스트 경기 수"}, **errors(500)},
    openapi_extra=sec(ANON, GUEST),
)
def get_guest_summary(request: Request, db: DbSession) -> GuestSummary:
    guest = load_guest(request, db)
    if guest is None:
        return GuestSummary(match_count=0)
    expire_overdue(db, guest_id=guest.guest_id)
    db.commit()
    count = db.scalar(
        select(func.count())
        .select_from(Match)
        .where(
            Match.guest_id == guest.guest_id,
            Match.user_id.is_(None),
            Match.status.in_(FINISHED),
        )
    )
    return GuestSummary(match_count=count or 0)


def _empty() -> GuestClaimResponse:
    return GuestClaimResponse(migrated_count=0, games=[])


@router.post(
    "/me/guest-claims",
    operation_id="claimGuestMatches",
    summary="게스트 기록을 계정으로 옮기기 (L-01, 로그인 직후에만)",
    response_model=GuestClaimResponse,
    responses={
        200: {
            "description": "이전 완료(옮긴 수가 0이어도). 옮겼으면 게스트 쿠키를 지운다.",
            "headers": CLEAR_GUEST_COOKIE,
        },
        **errors(401, 409, 500, headers={409: CLEAR_GUEST_COOKIE}),
    },
    openapi_extra=sec(SESSION | GUEST, SESSION),
)
def claim_guest_matches(request: Request, db: DbSession):
    require_origin(request)
    session, user = require_user(request, db)
    guest = load_guest(request, db)
    # 로그인 때 붙어 있던 게스트(claim_guest_id)와 지금 쿠키가 같을 때만 옮긴다.
    if session.claim_guest_id is None or guest is None or guest.guest_id != session.claim_guest_id:
        return _empty()
    if utcnow() - session.created_at > CLAIM_WINDOW:
        # 쿠키는 지우지 않는다. 그 기록은 게스트 기록으로 남고 다음 로그인 때 다시 시도된다.
        return JSONResponse(
            error_body(
                "GUEST_MIGRATION_EXPIRED",
                "guest migration is only allowed within 10 minutes after login",
            ),
            status_code=409,
        )

    locked = db.scalar(select(Guest).where(Guest.guest_id == guest.guest_id).with_for_update())
    if locked is None:
        # 60일이 지난 게스트를 정리 작업이 방금 지웠다(retention.py). 옮길 기록이 없다.
        return _empty()
    if locked.linked_user_id is not None and locked.linked_user_id != user.user_id:
        response = JSONResponse(
            error_body("GUEST_ALREADY_LINKED", "guest records are linked to another account"),
            status_code=409,
        )
        clear_guest_cookie(response)
        return response
    if locked.linked_user_id == user.user_id:
        session.claim_guest_id = None
        db.commit()
        return _empty()

    expire_overdue(db, guest_id=locked.guest_id)
    matches = db.scalars(
        select(Match)
        .where(
            Match.guest_id == locked.guest_id,
            Match.user_id.is_(None),
            Match.status.in_(FINISHED),
        )
        .with_for_update()
    ).all()
    now = utcnow()
    per_game: Counter[str] = Counter()
    for match in matches:
        match.user_id = user.user_id
        per_game[match.game_id] += 1
    locked.linked_user_id = user.user_id
    locked.linked_at = now
    session.claim_guest_id = None
    db.flush()

    games = []
    for game_id in sorted(per_game):
        rating = recompute_rating(db, user.user_id, game_id)
        games.append(
            GuestClaimGame(
                game_id=game_id,
                migrated_count=per_game[game_id],
                elo=elo_math.display(rating.elo),
                rated_match_count=rating.rated_match_count,
                best_survived_ms=ticks_to_ms(rating.best_survived_ticks),
            )
        )
    db.commit()
    body = GuestClaimResponse(migrated_count=sum(per_game.values()), games=games)
    response = JSONResponse(body.model_dump(mode="json"))
    clear_guest_cookie(response)
    return response
