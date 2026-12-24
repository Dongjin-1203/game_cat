"""게스트 기록 수와 기록 이전 (L-01, S-02). 규칙은 back-model.md 5절 게스트 기록 이전."""

from __future__ import annotations

import logging
from collections import Counter

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from game_cat_api import elo as elo_math
from game_cat_api import storage
from game_cat_api.db import DbSession
from game_cat_api.docs import ANON, CLEAR_GUEST_COOKIE, GUEST, SESSION, errors
from game_cat_api.docs import security as sec
from game_cat_api.errors import error_body
from game_cat_api.models import Guest, Match, RateLimit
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

logger = logging.getLogger("game_cat_api")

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


def _discard_unfinished(db: Session, match: Match) -> None:
    """옮길 때 끝나지 않은 경기를 지운다. 회원에게 옮기면 나중에 포기 패배가 되기 때문이다."""
    match.guest_id = None
    try:
        # 파일을 쓴 뒤 커밋이 실패한 경기는 replay_key가 비어 있어도 파일이 있을 수 있다.
        # 키도 저장 폴더도 없으면 저장한 적이 없는 것이라 지울 파일이 없다.
        if match.replay_key is not None or storage.root_exists():
            storage.delete(
                match.replay_key
                or storage.replay_key(match.game_id, match.started_at, match.match_id)
            )
    except storage.StorageError as exc:
        # 이전은 끝낸다. 주인 표시가 없는 행만 남기면 정리 작업이 60일에 파일과 함께 지운다.
        logger.error("unfinished guest match kept for daily purge reason=%s", exc)
        return
    db.delete(match)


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
        # 다른 요청이 방금 옮겼거나 정리 작업이 지웠다(retention.py). 옮길 기록이 없다.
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
    # 끝나지 않은 경기까지 함께 잠근다. 기다리는 사이 결과가 저장됐으면 저장된 값으로 다시 읽어 옮긴다.
    matches = db.scalars(
        select(Match)
        .where(Match.guest_id == locked.guest_id, Match.user_id.is_(None))
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    per_game: Counter[str] = Counter()
    for match in matches:
        if match.status not in FINISHED:
            _discard_unfinished(db, match)
            continue
        match.user_id = user.user_id
        match.guest_id = None
        match.migrated_from_guest = True
        per_game[match.game_id] += 1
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
    # 게스트 정보는 옮기는 그 자리에서 지운다(오너 결정 2026-12-24). 다른 세션의 claim_guest_id는
    # 외래 키가 비운다. 호출 제한 행은 다른 연결이 쓰므로 필요한 잠금을 모두 얻은 뒤 마지막에 지운다.
    guest_id = locked.guest_id
    db.execute(delete(Guest).where(Guest.guest_id == guest_id))
    db.execute(delete(RateLimit).where(RateLimit.bucket.endswith(f":guest:{guest_id}")))
    db.commit()
    body = GuestClaimResponse(migrated_count=sum(per_game.values()), games=games)
    response = JSONResponse(body.model_dump(mode="json"))
    clear_guest_cookie(response)
    return response
