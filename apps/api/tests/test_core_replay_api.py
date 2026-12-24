"""결과 저장을 실제 Python 게임 코어로(테스트 DB). 리플레이는 코어 봇끼리 둔 합성 경기다.

P2가 배포 모델이 아니라 봇이므로 AI 입력 대조는 가짜로 통과시키고 물리 재시뮬레이션만 확인한다.
실제 AI 입력 대조는 test_ai_check_api.py가 본다.
"""

from __future__ import annotations

import base64
import uuid

import pytest
from volley_core import BOT_STRONG, BOT_WEAK
from volley_core.constants import RULES_VERSION

from game_cat_api.models import Match
from game_cat_api.replay_check import CoreSimulator
from tests.support import BASE, add_opponent, backdate, login, make_app_client, start
from tests.test_replay_check import CAPPED_SEED, FULL_SEED, bot_frames


@pytest.fixture
def core_client(engine, db, verifier, tmp_path):
    with make_app_client(engine, CoreSimulator(), verifier, tmp_path) as test_client:
        yield test_client


def _submit(client, db, started, seed, frames, end_reason="completed"):
    # 서버가 준 시드 대신 합성 리플레이의 시드를 경기 기록에 넣는다.
    db.expire_all()
    match = db.get(Match, uuid.UUID(started["match_id"]))
    match.seed = seed
    db.commit()
    backdate(db, started["match_id"], seconds=len(frames) // 60 + 5)
    body = {
        "end_reason": end_reason,
        "rules_version": RULES_VERSION,
        "replay": {
            "game_id": "volleyball",
            "version": 2,
            "rules_version": RULES_VERSION,
            "seed": seed,
            "inputs": base64.b64encode(frames).decode("ascii"),
        },
    }
    return client.post(f"{BASE}/games/volleyball/matches/{started['match_id']}/result", json=body)


def test_completed_match_is_counted_by_the_core(core_client, db):
    add_opponent(db)
    login(core_client)
    frames = bot_frames(FULL_SEED, BOT_STRONG, BOT_WEAK)

    response = _submit(core_client, db, start(core_client), FULL_SEED, frames)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "completed" and body["result"] == "win"
    assert (body["record"]["user_score"], body["record"]["ai_score"]) == (15, 1)
    assert body["duration_ms"] == body["record"]["survived_ms"] == round(len(frames) * 1000 / 60)


def test_core_rejects_input_after_the_end(core_client, db):
    add_opponent(db)
    login(core_client)
    frames = bot_frames(FULL_SEED, BOT_STRONG, BOT_WEAK) + b"\x00"

    response = _submit(core_client, db, start(core_client), FULL_SEED, frames)

    assert response.status_code == 422
    assert response.json() == {
        "code": "REPLAY_REJECTED",
        "message": response.json()["message"],
        "fields": {"replay": "MISMATCH"},
    }


def test_thirty_minute_cap_from_the_core_is_a_forfeit(core_client, db):
    add_opponent(db)
    login(core_client)
    frames = bot_frames(CAPPED_SEED, BOT_STRONG, BOT_STRONG)

    response = _submit(core_client, db, start(core_client), CAPPED_SEED, frames)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "forfeit" and body["result"] == "loss"
    assert body["record"]["survived_ms"] == 1_800_000
