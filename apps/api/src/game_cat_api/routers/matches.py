"""AI 상대 목록, 경기 시작·결과 저장 (H-01, G-01, G-02, R-01). 규칙은 back-model.md 4절."""

from __future__ import annotations

import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Request, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from game_cat_api import elo as elo_math
from game_cat_api import ratelimit, storage
from game_cat_api.ai_check import (
    AiChecker,
    AiCheckInput,
    CheckBusy,
    CheckUnavailable,
    get_ai_checker,
)
from game_cat_api.config import get_settings
from game_cat_api.db import DbSession
from game_cat_api.docs import ANON, GUEST, SESSION, SET_GUEST_COOKIE, errors
from game_cat_api.docs import security as sec
from game_cat_api.errors import ApiError, not_found, replay_rejected, unauthorized, validation_error
from game_cat_api.models import AiModel, Game, Guest, Match, User
from game_cat_api.replay_check import (
    ReplayMismatch,
    ReplaySimulator,
    SimulationInput,
    get_simulator,
)
from game_cat_api.schemas import (
    GAME_ID_PATTERN,
    MAX_REPLAY_FRAMES,
    EloChange,
    MatchResult,
    MatchResultRequest,
    MatchStartRequest,
    MatchStartResponse,
    Opponent,
    OpponentList,
    OpponentModel,
)
from game_cat_api.security import (
    client_ip,
    create_guest,
    load_guest,
    load_session,
    rate_limited,
    require_origin,
    set_guest_cookie,
    utcnow,
)
from game_cat_api.services import (
    FINISHED,
    current_opponents,
    expire_overdue,
    get_game,
    match_record,
    opponent_ref,
    recompute_rating,
    ticks_to_ms,
)

logger = logging.getLogger("game_cat_api")

router = APIRouter()

GameIdPath = Annotated[str, Path(pattern=GAME_ID_PATTERN, description="게임 ID")]
MatchIdPath = Annotated[uuid.UUID, Path(description="경기 ID")]

SUBMIT_WINDOW = timedelta(hours=24)
DIFFICULTY_ORDER = {"easy": 0, "normal": 1, "hard": 2, "champion": 3}
SUPPORTED_REPLAY_VERSIONS = {2}
# 서버 시각 검사 여유(초)
CLOCK_SLACK_SECONDS = 2
OPPONENT_ID_CHARS = set("abcdefghijklmnopqrstuvwxyz0123456789-")


@router.get(
    "/games/{game_id}/opponents",
    tags=["opponents"],
    operation_id="listOpponents",
    summary="지금 배포된 AI 상대 목록 (H-01 상대 카드, G-01)",
    response_model=OpponentList,
    responses={200: {"description": "상대 목록"}, **errors(404, 422, 500)},
    openapi_extra=sec(),
)
def list_opponents(game_id: GameIdPath, db: DbSession) -> OpponentList:
    game = get_game(db, game_id)
    models = sorted(
        current_opponents(db, game),
        key=lambda m: (DIFFICULTY_ORDER.get(m.difficulty, 99), m.deployed_at, m.opponent_id),
    )
    return OpponentList(
        items=[
            Opponent(
                opponent_id=m.opponent_id,
                name=m.name,
                difficulty=m.difficulty,  # type: ignore[arg-type]
                algorithm=m.algorithm,  # type: ignore[arg-type]
                tagline=m.tagline,
                character_key=m.character_key,
                elo=None if m.elo is None else elo_math.display(m.elo),
                deployed_at=m.deployed_at,
                model=OpponentModel.model_validate(m.model),
            )
            for m in models
        ]
    )


@router.post(
    "/games/{game_id}/matches",
    tags=["matches"],
    operation_id="startMatch",
    summary='경기 시작 (G-01, G-02 "처음부터 다시")',
    status_code=201,
    response_model=MatchStartResponse,
    responses={
        201: {
            "description": "경기 시작. 게스트 쿠키가 없었으면 새 게스트 쿠키를 준다.",
            "headers": SET_GUEST_COOKIE,
        },
        **errors(401, 404, 422, 429, 500),
    },
    openapi_extra=sec(SESSION, GUEST, ANON),
)
def start_match(
    game_id: GameIdPath,
    body: MatchStartRequest,
    request: Request,
    response: Response,
    db: DbSession,
) -> MatchStartResponse:
    require_origin(request)
    settings = get_settings()
    game = get_game(db, game_id)

    auth = load_session(request, db)
    user: User | None = None
    guest: Guest | None = None
    new_guest_token: str | None = None
    ip = client_ip(request)
    if auth.present:
        # 세션 쿠키가 왔는데 만료·무효면 게스트로 넘기지 않는다(회원 경기로 시작하려던 요청).
        if auth.user is None:
            raise unauthorized()
        user = auth.user
        ratelimit.hit(
            db, f"match:user:{user.user_id}", settings.rate_match_subject, settings.rate_hour_window
        )
    else:
        # 호출 제한 행은 따로 바로 커밋되므로 게스트 행을 먼저 잠근다. 기록 이전과 겹치면 한쪽이 기다려
        # 지워진 게스트의 ID가 든 호출 제한 행이 남지 않는다. 이전이 먼저면 새 게스트로 시작한다.
        guest = load_guest(request, db, keep=True)
        ratelimit.hit(db, f"guest:ip:{ip}", settings.rate_guest_ip, settings.rate_hour_window)
        if guest is None or guest.linked_user_id is not None:
            ratelimit.hit(
                db, f"new-guest:ip:{ip}", settings.rate_new_guest_ip, settings.rate_hour_window
            )
            guest, new_guest_token = create_guest(db)
        else:
            ratelimit.hit(
                db,
                f"match:guest:{guest.guest_id}",
                settings.rate_match_subject,
                settings.rate_hour_window,
            )

    if not body.opponent_id or not set(body.opponent_id) <= OPPONENT_ID_CHARS:
        raise validation_error("opponent_id", "INVALID_FORMAT", "opponent_id has an invalid format")
    model = next(
        (m for m in current_opponents(db, game) if m.opponent_id == body.opponent_id), None
    )
    if model is None:
        raise validation_error("opponent_id", "UNKNOWN", "opponent is not deployed")

    now = utcnow()
    match = Match(
        match_id=uuid.uuid4(),
        game_id=game.game_id,
        deployment_id=model.deployment_id,
        user_id=user.user_id if user else None,
        guest_id=guest.guest_id if guest else None,
        status="started",
        seed=secrets.randbelow(2**31),
        rules_version=game.rules_version,
        started_at=now,
        submit_deadline=now + SUBMIT_WINDOW,
        user_side="left",
        ai_elo_at_match=model.elo,
    )
    db.add(match)
    db.commit()
    if new_guest_token is not None:
        set_guest_cookie(response, new_guest_token)
    return MatchStartResponse(
        game_id=game.game_id,
        match_id=match.match_id,
        seed=match.seed,
        started_at=match.started_at,
        user_side="left",
        opponent=opponent_ref(model),
    )


async def _raw_body(request: Request) -> bytes:
    return await request.body()


def _owner_check(request: Request, db: Session, match: Match) -> str:
    """경기 행의 주인 종류로 판정한다. 돌려주는 값은 호출 제한 주체 이름."""
    if match.user_id is not None:
        auth = load_session(request, db)
        if auth.user is None:
            raise unauthorized()
        if auth.user.user_id != match.user_id:
            raise ApiError(409, "MATCH_OWNER_MISMATCH", "match was started by another owner")
        return f"user:{match.user_id}"
    guest = load_guest(request, db)
    # 계정에 연결된(기록을 옮긴) 게스트 쿠키는 어느 계정이든 게스트 경기의 주인으로 보지 않는다(#145).
    if guest is None or guest.linked_user_id is not None or guest.guest_id != match.guest_id:
        raise ApiError(409, "MATCH_OWNER_MISMATCH", "match was started by another owner")
    return f"guest:{match.guest_id}"


def _already_recorded() -> ApiError:
    return ApiError(409, "MATCH_ALREADY_RECORDED", "match result is already recorded")


def _lock_match(db: Session, match_id: uuid.UUID, game_id: str) -> Match:
    """경기 행을 잠그고 DB의 지금 값으로 읽는다."""
    match = db.scalar(
        select(Match)
        .where(Match.match_id == match_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if match is None or match.game_id != game_id:
        raise not_found()
    return match


def _recorded_result(db: Session, match: Match, digest: str) -> dict[str, Any] | None:
    """이미 끝난 경기면 처음 결과(같은 본문)를 주거나 409. 기한이 지났으면 포기로 끝내고 409."""
    if match.status in FINISHED:
        # 멱등: 바이트 단위로 같은 본문이면 처음 결과 그대로.
        if match.request_sha256 == digest and match.result_response is not None:
            return match.result_response
        raise _already_recorded()
    now = utcnow()
    if match.submit_deadline <= now:
        touched = expire_overdue(db, now=now, user_id=match.user_id, game_id=match.game_id)
        if match.user_id is None:
            expire_overdue(db, now=now, guest_id=match.guest_id)
        for user_id, touched_game in touched:
            recompute_rating(db, user_id, touched_game)
        db.commit()
        raise _already_recorded()
    return None


def _count_ai_check(match: Match, limit: int, now: datetime) -> None:
    """SEC-33-13: 경기마다 AI 대조 계산을 `limit`번까지만 한다. 잠근 행에서 세고 올린다.

    마지막 틱만 바꾼 리플레이를 다시 보내도 매번 전체 계산을 하게 되므로, 계산을 다시 쓰는 대신
    경기 수명(기한 24시간) 동안의 횟수를 막는다. 정상 경기는 한 번이면 저장되고, 저장된 뒤의
    같은 본문 재전송은 계산 전에 처음 결과로 돌려준다.
    """
    if match.ai_check_count >= limit:
        logger.info("ai check limit match_id=%s", match.match_id)
        # 기한이 지나면 어차피 저장할 수 없다. 남은 기한을 알려 준다.
        raise rate_limited(int((match.submit_deadline - now).total_seconds()))
    match.ai_check_count += 1


def _refund_ai_check(db: Session, match_id: uuid.UUID) -> None:
    """계산하지 못한 대조(차례가 오지 않음, 서버 문제)는 횟수에서 뺀다. 다시 보낼 수 있어야 한다."""
    db.rollback()
    db.execute(
        update(Match)
        .where(Match.match_id == match_id, Match.ai_check_count > 0)
        .values(ai_check_count=Match.ai_check_count - 1)
    )
    db.commit()


def _check_ai_inputs(
    checker: AiChecker, db: Session, match_id: uuid.UUID, data: AiCheckInput
) -> None:
    """AI 입력이 다르면 422 MISMATCH, 차례가 안 오면 429, 서버가 대조하지 못하면 500."""
    try:
        checker.check(data)
    except ReplayMismatch as exc:
        # 몇 번째 틱에서 어긋났는지는 서버 로그에만 남긴다.
        logger.info("replay rejected match_id=%s reason=ai_input detail=%s", match_id, exc)
        raise replay_rejected() from None
    except CheckBusy as exc:
        logger.warning("ai check busy match_id=%s", match_id)
        _refund_ai_check(db, match_id)
        raise rate_limited(exc.retry_after) from None
    except CheckUnavailable as exc:
        logger.error("ai check unavailable match_id=%s reason=%s", match_id, exc)
        _refund_ai_check(db, match_id)
        raise ApiError(500, "INTERNAL_ERROR", "internal error") from None


@router.post(
    "/games/{game_id}/matches/{match_id}/result",
    tags=["matches"],
    operation_id="submitMatchResult",
    summary="경기 결과 저장 (G-01 경기 끝, G-02 포기, R-01)",
    response_model=MatchResult,
    responses={
        200: {"description": "저장 완료(멱등 재전송이면 처음 결과)"},
        **errors(401, 404, 409, 422, 429, 500),
    },
    openapi_extra=sec(SESSION, GUEST, ANON),
)
def submit_match_result(
    game_id: GameIdPath,
    match_id: MatchIdPath,
    body: MatchResultRequest,
    request: Request,
    raw: Annotated[bytes, Depends(_raw_body)],
    db: DbSession,
    simulator: Annotated[ReplaySimulator, Depends(get_simulator)],
    ai_checker: Annotated[AiChecker, Depends(get_ai_checker)],
):
    require_origin(request)
    settings = get_settings()
    game = get_game(db, game_id)
    match = _lock_match(db, match_id, game.game_id)
    subject = _owner_check(request, db, match)
    ratelimit.hit(db, f"result:{subject}", settings.rate_result_subject, settings.rate_hour_window)
    if match.user_id is None:
        ratelimit.hit(
            db, f"guest:ip:{client_ip(request)}", settings.rate_guest_ip, settings.rate_hour_window
        )

    digest = hashlib.sha256(raw).hexdigest()
    recorded = _recorded_result(db, match, digest)
    if recorded is not None:
        return recorded
    now = utcnow()

    if body.rules_version != game.rules_version:
        raise ApiError(409, "RULES_OUTDATED", "rules_version does not match the server")
    replay = body.replay
    if db.get(Game, replay.game_id) is None:
        raise validation_error("replay.game_id", "UNKNOWN", "replay game is not registered")
    if replay.version not in SUPPORTED_REPLAY_VERSIONS:
        raise replay_rejected("UNSUPPORTED_VERSION")
    inputs = replay.input_bytes()
    if (
        replay.game_id != match.game_id
        or replay.rules_version != match.rules_version
        or replay.seed != match.seed
    ):
        logger.info("replay rejected match_id=%s reason=start_record", match.match_id)
        raise replay_rejected()
    time_limit = len(inputs) == MAX_REPLAY_FRAMES
    if match.user_id is None and body.end_reason == "forfeit" and not time_limit:
        raise validation_error("end_reason", "NOT_ALLOWED", "guests cannot submit a forfeit")

    model = db.get(AiModel, match.deployment_id)
    assert model is not None
    try:
        sim = simulator.simulate(
            SimulationInput(
                game_id=match.game_id,
                rules_version=match.rules_version,
                seed=match.seed,
                inputs=inputs,
            )
        )
    except ReplayMismatch:
        logger.info("replay rejected match_id=%s reason=simulation", match.match_id)
        raise replay_rejected() from None

    if time_limit and not sim.finished:
        status, result = "forfeit", "loss"
    elif body.end_reason == "completed" and sim.finished:
        status = "completed"
        result = "win" if sim.user_score > sim.ai_score else "loss"
    elif body.end_reason == "forfeit" and not sim.finished:
        status, result = "forfeit", "loss"
    else:
        logger.info("replay rejected match_id=%s reason=end_state", match.match_id)
        raise replay_rejected()
    # 서버 시각 검사: 실제 시간보다 빨리 만든 리플레이를 막는다.
    elapsed = (now - match.started_at).total_seconds()
    if elapsed < sim.total_ticks / 60 - CLOCK_SLACK_SECONDS:
        logger.info("replay rejected match_id=%s reason=clock", match.match_id)
        raise replay_rejected()

    # AI 입력 대조는 오래 걸릴 수 있어 마지막에 한다. 그동안 행 잠금과 DB 연결을 돌려준다.
    check_input = AiCheckInput(
        game_id=match.game_id,
        opponent_id=model.opponent_id,
        seed=match.seed,
        inputs=inputs,
        model=dict(model.model),
    )
    _count_ai_check(match, settings.rate_ai_check_match, now)
    db.commit()
    _check_ai_inputs(ai_checker, db, match_id, check_input)
    # 기다리는 사이 같은 경기가 저장됐거나 기한이 지났거나 주인이 바뀌었을 수 있어 다시 잠그고 확인한다.
    match = _lock_match(db, match_id, game.game_id)
    _owner_check(request, db, match)
    recorded = _recorded_result(db, match, digest)
    if recorded is not None:
        return recorded

    match.status = status
    match.result = result
    match.submitted_at = now
    match.user_score = sim.user_score
    match.ai_score = sim.ai_score
    match.rally_results = "".join("1" if w else "0" for w in sim.rally_winners)
    match.point_frames = list(sim.point_frames)
    match.frames = sim.total_ticks
    match.survived_ticks = sim.survived_ticks
    match.replay_version = replay.version

    is_best = False
    elo_change: EloChange | None = None
    if match.user_id is not None:
        expire_overdue(db, now=now, user_id=match.user_id, game_id=match.game_id)
        previous_best = db.scalars(
            select(Match.survived_ticks).where(
                Match.user_id == match.user_id,
                Match.game_id == match.game_id,
                Match.status == "completed",
                Match.match_id != match.match_id,
                Match.survived_ticks.is_not(None),
            )
        ).all()
        is_best = status == "completed" and (
            not previous_best or sim.survived_ticks > max(previous_best)
        )
        db.flush()
        recompute_rating(db, match.user_id, match.game_id)
        if match.user_elo_before is not None and match.user_elo_after is not None:
            before = elo_math.display(match.user_elo_before)
            after = elo_math.display(match.user_elo_after)
            elo_change = EloChange(before=before, after=after, delta=after - before)
    match.is_best_survival = is_best

    response = MatchResult(
        game_id=match.game_id,
        match_id=match.match_id,
        status=status,  # type: ignore[arg-type]
        result=result,  # type: ignore[arg-type]
        started_at=match.started_at,
        duration_ms=ticks_to_ms(sim.total_ticks) or 0,
        user_side="left",
        record=match_record(match),
        is_best_survival=is_best,
        elo=elo_change,
    )
    match.request_sha256 = digest
    match.result_response = response.model_dump(mode="json")

    key = storage.replay_key(match.game_id, match.started_at, match.match_id)
    document = {
        **replay.model_dump(mode="json"),
        "user_side": "left",
        "opponent": {
            "opponent_id": model.opponent_id,
            "deployment_id": str(model.deployment_id),
            "difficulty": model.difficulty,
            "algorithm": model.algorithm,
            "elo": match.ai_elo_at_match,
            "frame_skip": model.model.get("frame_skip"),
            "reaction_delay": model.model.get("reaction_delay"),
            "temperature": model.model.get("temperature"),
        },
        "end_reason": status,
        "user_score": sim.user_score,
        "ai_score": sim.ai_score,
        "total_ticks": sim.total_ticks,
        "survived_ticks": sim.survived_ticks,
    }
    # 저장 실패면 storage.StorageError가 500으로 이어지고, 트랜잭션은 되돌려져 경기는 started로 남는다.
    storage.save(key, document)
    match.replay_key = key
    db.commit()
    return response
