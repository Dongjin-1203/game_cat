"""결과 저장의 AI 입력 대조(테스트 DB). 실제 코어·가중치로 끝까지 가는 경우와 오류별 응답."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from game_cat_api.ai_check import CheckBusy, CheckUnavailable, ProcessAiChecker
from game_cat_api.config import get_settings
from game_cat_api.models import AiModel, Match, UserGameRating
from game_cat_api.opponents_import import register
from game_cat_api.replay_check import CoreSimulator, ReplayMismatch
from game_cat_api.security import utcnow
from tests.ai_matches import MODELS_DIR, OPPONENT, SEED, flip_ai_input, manifest, model_frames
from tests.support import (
    BASE,
    add_opponent,
    backdate,
    finished,
    login,
    make_app_client,
    replay_body,
    start,
    submit,
)
from tests.test_core_replay_api import _submit

INTERNAL_ERROR = {"code": "INTERNAL_ERROR", "message": "internal error"}
MISMATCH_BODY = {
    "code": "REPLAY_REJECTED",
    "message": "replay was rejected",
    "fields": {"replay": "MISMATCH"},
}


@pytest.fixture(scope="module")
def real_checker():
    value = ProcessAiChecker(MODELS_DIR)
    yield value
    value.close()


@pytest.fixture
def real_client(engine, db, verifier, tmp_path, real_checker):
    """상대를 실제 manifest로 등록하고, 물리와 AI 대조를 모두 실제로 한다."""
    register(db, manifest(), MODELS_DIR)
    db.commit()
    with make_app_client(engine, CoreSimulator(), verifier, tmp_path, real_checker) as client:
        login(client)
        yield client


def row(db, started) -> Match:
    db.expire_all()
    return db.get(Match, uuid.UUID(started["match_id"]))


def assert_nothing_saved(db, started, tmp_path):
    match = row(db, started)
    assert match.status == "started" and match.result is None and match.replay_key is None
    assert match.request_sha256 is None
    assert not list(tmp_path.rglob("*.json.gz"))


# --- 실제 코어와 가중치 ---------------------------------------------------------------------


def test_real_model_match_is_saved(real_client, db):
    started = start(real_client, OPPONENT)
    response = _submit(real_client, db, started, SEED, model_frames())
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "completed"
    assert row(db, started).status == "completed"


def test_idle_ai_win_is_rejected(real_client, db, tmp_path):
    """SEC-33-03: AI가 가만히 있는 리플레이는 물리로는 이긴 경기지만 저장되지 않는다."""
    frames = model_frames(idle_ai=True)
    started = start(real_client, OPPONENT)
    response = _submit(real_client, db, started, SEED, frames)
    assert response.status_code == 422 and response.json() == MISMATCH_BODY
    assert_nothing_saved(db, started, tmp_path)


def test_changed_ai_input_in_a_forfeit_is_rejected(real_client, db, tmp_path):
    """포기 경기도 대조한다. 끝까지 가지 않아 물리 검사는 통과하는 길이로 자른다."""
    frames = model_frames()[:1000]
    started = start(real_client, OPPONENT)
    response = _submit(real_client, db, started, SEED, flip_ai_input(frames), "forfeit")
    assert response.status_code == 422 and response.json() == MISMATCH_BODY
    assert_nothing_saved(db, started, tmp_path)
    assert _submit(real_client, db, started, SEED, frames, "forfeit").status_code == 200


@pytest.mark.parametrize(
    "change", [{"url": "/models/no-such-file.bin"}, {"weights_sha256": "0" * 64}]
)
def test_missing_or_changed_weights_are_a_retryable_500(real_client, db, tmp_path, change):
    started = start(real_client, OPPONENT)
    deployment = db.get(AiModel, row(db, started).deployment_id)
    good = dict(deployment.model)
    deployment.model = {**good, **change}
    db.commit()
    frames = model_frames()

    response = _submit(real_client, db, started, SEED, frames)
    assert response.status_code == 500 and response.json() == INTERNAL_ERROR
    assert_nothing_saved(db, started, tmp_path)

    db.get(AiModel, row(db, started).deployment_id).model = good
    db.commit()
    assert _submit(real_client, db, started, SEED, frames).status_code == 200


# --- 오류별 응답과 기다리는 동안의 변화 -------------------------------------------------------


def _raising(exc: Exception):
    def during():
        raise exc

    return during


@pytest.mark.parametrize(
    ("exc", "status", "body"),
    [
        (ReplayMismatch("AI input at tick 7"), 422, MISMATCH_BODY),
        (CheckUnavailable("weights file cannot be read"), 500, INTERNAL_ERROR),
        (CheckBusy(20), 429, {"code": "RATE_LIMITED", "message": "too many requests"}),
    ],
)
def test_check_failures_save_nothing_and_can_be_sent_again(
    client, db, ai_checker, tmp_path, exc, status, body
):
    add_opponent(db)
    login(client)
    started = start(client)
    ai_checker.during = _raising(exc)
    response = submit(client, db, started)
    assert response.status_code == status and response.json() == body
    assert response.headers.get("retry-after") == ("20" if status == 429 else None)
    assert_nothing_saved(db, started, tmp_path)

    ai_checker.during = lambda: None
    assert submit(client, db, started).status_code == 200


def test_cheaper_checks_run_first(client, db, simulator, ai_checker):
    add_opponent(db)
    started = start(client)
    url = f"{BASE}/games/volleyball/matches/{started['match_id']}/result"
    # 시각 검사 실패
    assert client.post(url, json=replay_body(started)).status_code == 422
    # 종료 상태 실패, 물리 실패
    backdate(db, started["match_id"], seconds=500)
    simulator.result = ReplayMismatch("synthetic")
    assert client.post(url, json=replay_body(started)).status_code == 422
    login(client)
    member = start(client)
    simulator.result = finished(15, 3, 6_000)
    assert submit(client, db, member, end_reason="forfeit").status_code == 422
    assert ai_checker.calls == []


def test_no_lock_or_connection_is_held_while_waiting(client, db, engine, ai_checker):
    add_opponent(db)
    login(client)
    started = start(client)
    seen = {}

    def during():
        seen["connections"] = engine.pool.checkedout()
        with engine.begin() as conn:
            conn.execute(
                text("SELECT 1 FROM matches WHERE match_id = :id FOR UPDATE NOWAIT"),
                {"id": started["match_id"]},
            )
            seen["locked"] = True

    # 테스트가 쓰는 연결을 돌려준 상태에서 센다
    backdate(db, started["match_id"], seconds=200)
    db.close()
    ai_checker.during = during
    url = f"{BASE}/games/volleyball/matches/{started['match_id']}/result"
    assert client.post(url, json=replay_body(started)).status_code == 200
    assert seen == {"connections": 0, "locked": True}


def _during_once(ai_checker, action):
    def during():
        ai_checker.during = lambda: None
        action()

    ai_checker.during = during


def test_same_body_saved_meanwhile_returns_the_first_result(client, db, ai_checker):
    add_opponent(db)
    login(client)
    started = start(client)
    first = {}
    _during_once(ai_checker, lambda: first.update(submit(client, db, started).json()))
    response = submit(client, db, started)
    assert response.status_code == 200 and response.json() == first
    rating = db.get(UserGameRating, (row(db, started).user_id, "volleyball"))
    assert rating.rated_match_count == 1


def test_other_body_saved_meanwhile_conflicts(client, db, ai_checker):
    add_opponent(db)
    login(client)
    started = start(client)
    _during_once(ai_checker, lambda: submit(client, db, started, frames=10_813))
    response = submit(client, db, started)
    assert response.status_code == 409 and response.json()["code"] == "MATCH_ALREADY_RECORDED"


def test_deadline_passed_meanwhile_is_a_forfeit(client, db, ai_checker):
    add_opponent(db)
    login(client)
    started = start(client)
    _during_once(ai_checker, lambda: backdate(db, started["match_id"], seconds=25 * 3600))
    response = submit(client, db, started)
    assert response.status_code == 409 and response.json()["code"] == "MATCH_ALREADY_RECORDED"
    assert (row(db, started).status, row(db, started).result) == ("forfeit", "loss")


def test_owner_logged_out_meanwhile_is_not_saved(client, db, ai_checker, tmp_path):
    add_opponent(db)
    login(client)
    started = start(client)

    def log_out():
        db.execute(text("DELETE FROM sessions"))
        db.commit()

    _during_once(ai_checker, log_out)
    assert submit(client, db, started).status_code == 401
    assert_nothing_saved(db, started, tmp_path)


# --- 경기별 AI 대조 횟수(SEC-33-13) ---------------------------------------------------------

RATE_LIMITED_BODY = {"code": "RATE_LIMITED", "message": "too many requests"}


@pytest.fixture
def ai_check_limit():
    """경기별 AI 대조 한도를 2로 줄인다(합성 값)."""
    settings = get_settings()
    saved = settings.rate_ai_check_match
    settings.rate_ai_check_match = 2
    yield 2
    settings.rate_ai_check_match = saved


def test_repeated_mismatches_stop_before_computing(
    client, db, ai_checker, tmp_path, ai_check_limit
):
    """한도 안에서는 매번 대조하고, 넘으면 계산하지 않고 429와 남은 기한을 준다."""
    add_opponent(db)
    login(client)
    started = start(client)
    ai_checker.during = _raising(ReplayMismatch("AI input at tick 7"))
    # 마지막 틱만 바꾼 리플레이처럼 본문을 매번 다르게 보낸다.
    for frames in range(10_812, 10_812 + ai_check_limit):
        response = submit(client, db, started, frames=frames)
        assert response.status_code == 422 and response.json() == MISMATCH_BODY
    assert len(ai_checker.calls) == ai_check_limit
    assert row(db, started).ai_check_count == ai_check_limit

    ai_checker.during = lambda: None
    response = submit(client, db, started, frames=10_900)
    assert response.status_code == 429 and response.json() == RATE_LIMITED_BODY
    match = row(db, started)
    remaining = (match.submit_deadline - utcnow()).total_seconds()
    assert 0 < int(response.headers["retry-after"]) <= remaining + 1
    assert len(ai_checker.calls) == ai_check_limit
    assert match.ai_check_count == ai_check_limit
    assert_nothing_saved(db, started, tmp_path)


def test_a_new_match_starts_with_a_fresh_count(client, db, ai_checker, ai_check_limit):
    """횟수는 경기마다 따로다. 막힌 경기가 있어도 새 경기는 저장된다."""
    add_opponent(db)
    login(client)
    blocked = start(client)
    ai_checker.during = _raising(ReplayMismatch("synthetic"))
    for frames in range(10_812, 10_812 + ai_check_limit):
        assert submit(client, db, blocked, frames=frames).status_code == 422
    ai_checker.during = lambda: None
    assert submit(client, db, blocked, frames=10_900).status_code == 429

    fresh = start(client)
    response = submit(client, db, fresh)
    assert response.status_code == 200, response.text
    assert row(db, fresh).ai_check_count == 1


@pytest.mark.parametrize(
    ("exc", "status"),
    [(CheckBusy(20), 429), (CheckUnavailable("weights file cannot be read"), 500)],
)
def test_checks_the_server_could_not_run_are_not_counted(
    client, db, ai_checker, ai_check_limit, exc, status
):
    """차례가 오지 않거나 서버가 대조하지 못하면 횟수를 되돌려 다시 보낼 수 있다."""
    add_opponent(db)
    login(client)
    started = start(client)
    ai_checker.during = _raising(exc)
    for _ in range(ai_check_limit + 1):
        assert submit(client, db, started).status_code == status
    assert row(db, started).ai_check_count == 0

    ai_checker.during = lambda: None
    assert submit(client, db, started).status_code == 200
    assert row(db, started).ai_check_count == 1


def test_resending_a_saved_result_needs_no_check(client, db, ai_checker, ai_check_limit):
    """저장된 경기의 같은 본문 재전송은 한도와 관계없이 처음 결과를 준다(계산하지 않는다)."""
    add_opponent(db)
    login(client)
    started = start(client)
    ai_checker.during = _raising(ReplayMismatch("synthetic"))
    assert submit(client, db, started, frames=10_813).status_code == 422
    ai_checker.during = lambda: None
    first = submit(client, db, started)
    assert first.status_code == 200
    assert row(db, started).ai_check_count == ai_check_limit
    for _ in range(3):
        again = submit(client, db, started)
        assert again.status_code == 200 and again.json() == first.json()
    assert len(ai_checker.calls) == ai_check_limit
