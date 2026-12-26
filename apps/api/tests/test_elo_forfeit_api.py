"""포기 경기가 저장 경로에서 남은 랠리 규칙으로 Elo에 반영되는지 손 계산 값으로 고정한다(#146).

상대 Elo를 1000(유저 시작 Elo와 같음)으로 두면 E = 0.5라서 첫 판(K=8)의 ΔR = 8 × (w − n/2)다.
- 스스로 포기 7:5 → 7:15로 센다: 8 × (7 − 11) = −32 → 968 (포기 아닌 7:5면 +8 → 1008)
- 30분 상한 11:13 → 11:15로 센다: 8 × (11 − 13) = −16 → 984
- 24시간 기한 초과 → 0:15로 센다: 8 × (0 − 7.5) = −60 → 940
세 경우 모두 Elo 반영 경기 수는 1이고, 저장 점수는 실제 점수다(ai-plan.md 2-5).
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from game_cat_api.models import Match, UserGameRating
from tests.support import (
    BASE,
    add_opponent,
    backdate,
    login,
    replay_body,
    start,
    submit,
    unfinished,
)


def _rating(db) -> UserGameRating:
    db.expire_all()
    rating = db.scalar(select(UserGameRating))
    assert rating is not None
    return rating


@pytest.mark.parametrize(
    ("score", "frames", "end_reason", "after"),
    [
        ((7, 5), 5_700, "forfeit", 968.0),
        ((11, 13), 108_000, "completed", 984.0),
    ],
    ids=["user-forfeit", "time-limit-forfeit"],
)
def test_forfeit_elo_hand_calculated(client, db, simulator, score, frames, end_reason, after):
    add_opponent(db, elo=1000.0)
    login(client)
    started = start(client)
    simulator.result = unfinished(*score, frames)

    body = submit(client, db, started, frames=frames, end_reason=end_reason).json()

    assert body["status"] == "forfeit"
    assert (body["record"]["user_score"], body["record"]["ai_score"]) == score
    assert (body["elo"]["before"], body["elo"]["after"]) == (1000, round(after))
    rating = _rating(db)
    assert rating.elo == pytest.approx(after) and rating.rated_match_count == 1


def test_deadline_forfeit_elo_hand_calculated(client, db):
    add_opponent(db, elo=1000.0)
    login(client)
    started = start(client)
    backdate(db, started["match_id"], seconds=25 * 3600)

    response = client.post(
        f"{BASE}/games/volleyball/matches/{started['match_id']}/result", json=replay_body(started)
    )

    assert response.status_code == 409
    db.expire_all()
    row = db.get(Match, uuid.UUID(started["match_id"]))
    assert (row.status, row.user_score, row.ai_score) == ("forfeit", 0, 0)
    assert row.user_elo_before == 1000 and row.user_elo_after == pytest.approx(940.0)
    rating = _rating(db)
    assert rating.elo == pytest.approx(940.0) and rating.rated_match_count == 1
