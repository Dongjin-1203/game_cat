"""상대 목록, 경기 시작, 결과 저장(합성 리플레이, 가짜 시뮬레이터)."""

from __future__ import annotations

import base64
import uuid
from datetime import timedelta

import pytest
from volley_core.constants import RULES_VERSION

from game_cat_api.models import Match, UserGameRating
from game_cat_api.replay_check import SimulatorUnavailable
from tests.support import (
    BASE,
    MISMATCH,
    add_opponent,
    backdate,
    finished,
    login,
    replay_body,
    start,
    submit,
    unfinished,
)


def test_opponents_sorted_by_difficulty_and_incompatible_hidden(client, db):
    add_opponent(db, "volley-hard", difficulty="hard", elo=1258)
    add_opponent(db, "volley-easy", name="아기 고양이", difficulty="easy", elo=None)
    add_opponent(db, "volley-old", difficulty="normal", rules_version=1)
    add_opponent(db, "volley-wide", difficulty="normal", obs_size=18)

    response = client.get(f"{BASE}/games/volleyball/opponents")

    assert response.status_code == 200
    items = response.json()["items"]
    assert [o["opponent_id"] for o in items] == ["volley-easy", "volley-hard"]
    assert items[0]["elo"] is None and items[1]["elo"] == 1258
    assert "deployment_id" not in items[0]
    assert items[1]["model"]["obs_size"] == 20


def test_unknown_or_malformed_game(client):
    missing = client.get(f"{BASE}/games/tennis/opponents")
    malformed = client.get(f"{BASE}/games/Volley_Ball/opponents")
    assert missing.status_code == 404 and missing.json()["code"] == "NOT_FOUND"
    assert malformed.status_code == 422
    assert malformed.json()["fields"] == {"game_id": "INVALID_FORMAT"}


def test_guest_start_issues_cookie_once(client, db):
    add_opponent(db)
    first = client.post(f"{BASE}/games/volleyball/matches", json={"opponent_id": "volley-hard"})
    assert first.status_code == 201
    cookie = first.headers["set-cookie"]
    assert "__Host-gc_guest=" in cookie and "Max-Age=31536000" in cookie
    body = first.json()
    assert body["user_side"] == "left"
    assert body["opponent"] == {
        "opponent_id": "volley-hard",
        "name": "베테랑 고양이",
        "difficulty": "hard",
        "algorithm": "dqn",
    }
    second = client.post(f"{BASE}/games/volleyball/matches", json={"opponent_id": "volley-hard"})
    assert "set-cookie" not in second.headers
    assert second.json()["match_id"] != body["match_id"]
    row = db.get(Match, uuid.UUID(body["match_id"]))
    assert row.status == "started" and row.guest_id is not None and row.user_id is None
    assert row.submit_deadline - row.started_at == timedelta(hours=24)


def test_member_start_and_expired_session(client, db):
    add_opponent(db)
    login(client)
    started = start(client)
    assert db.get(Match, uuid.UUID(started["match_id"])).user_id is not None

    client.cookies.clear()
    response = client.post(
        f"{BASE}/games/volleyball/matches",
        json={"opponent_id": "volley-hard"},
        headers={"Cookie": "__Host-gc_session=expired-or-unknown"},
    )
    assert response.status_code == 401


def test_start_validation(client, db):
    add_opponent(db)
    unknown = client.post(f"{BASE}/games/volleyball/matches", json={"opponent_id": "volley-x"})
    invalid = client.post(f"{BASE}/games/volleyball/matches", json={"opponent_id": "Volley X"})
    assert unknown.json()["fields"] == {"opponent_id": "UNKNOWN"}
    assert invalid.json()["fields"] == {"opponent_id": "INVALID_FORMAT"}


def test_member_completed_win_updates_elo_and_best(client, db, simulator, ai_checker):
    add_opponent(db)
    login(client)
    started = start(client)

    response = submit(client, db, started)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "completed" and body["result"] == "win"
    assert body["duration_ms"] == 180_200
    assert body["record"] == {"won": True, "survived_ms": 180_200, "user_score": 15, "ai_score": 12}
    assert body["is_best_survival"] is True
    assert body["elo"]["before"] == 1000
    assert body["elo"]["delta"] == body["elo"]["after"] - 1000
    assert body["elo"]["delta"] > 0
    rating = db.get(
        UserGameRating, (db.get(Match, uuid.UUID(started["match_id"])).user_id, "volleyball")
    )
    assert rating.rated_match_count == 1 and rating.best_survived_ticks == 10_812
    # 시뮬레이터와 AI 대조는 서버가 기록한 시드와 상대 실행값을 받는다
    assert simulator.calls[-1].seed == started["seed"]
    [check] = ai_checker.calls
    assert (check.game_id, check.opponent_id) == ("volleyball", "volley-hard")
    assert check.seed == started["seed"] and check.model["reaction_delay"] == 4


def test_issue_101_win_against_weaker_ai_can_lower_elo(client, db, simulator):
    """#101: 아기 고양이(936)에게 15:13으로 이기면 결과는 승리, Elo는 1000 → 988 (−12)."""
    add_opponent(db, "volley-easy", name="아기 고양이", difficulty="easy", elo=936)
    login(client)
    started = start(client, "volley-easy")
    simulator.result = finished(15, 13, 10_812)

    body = submit(client, db, started).json()

    assert body["status"] == "completed" and body["result"] == "win"
    assert body["record"]["user_score"] == 15 and body["record"]["ai_score"] == 13
    assert body["elo"] == {"before": 1000, "after": 988, "delta": -12}


def test_same_body_is_idempotent_and_other_body_conflicts(client, db, simulator):
    add_opponent(db)
    login(client)
    started = start(client)
    first = submit(client, db, started)
    simulator.result = finished(2, 15, 9_000)
    url = f"{BASE}/games/volleyball/matches/{started['match_id']}/result"

    again = client.post(url, json=replay_body(started))
    other = client.post(url, json=replay_body(started, frames=9_000))

    assert again.status_code == 200 and again.json() == first.json()
    assert other.status_code == 409 and other.json()["code"] == "MATCH_ALREADY_RECORDED"


def test_member_forfeit_counts_remaining_rallies(client, db, simulator):
    add_opponent(db, elo=1258)
    login(client)
    started = start(client)
    simulator.result = unfinished(7, 5, 5_700)

    body = submit(client, db, started, frames=5_700, end_reason="forfeit").json()

    assert body["status"] == "forfeit" and body["result"] == "loss"
    assert body["record"]["user_score"] == 7 and body["record"]["ai_score"] == 5
    assert body["record"]["survived_ms"] == 95_000
    assert body["is_best_survival"] is False
    # 7:15로 계산(K=8): 1000 + 8 × (7 − 22 × E)
    assert body["elo"]["after"] == round(1000 + 8 * (7 - 22 / (1 + 10 ** ((1258 - 1000) / 400))))


def test_time_limit_becomes_forfeit_for_guest(client, db, simulator):
    add_opponent(db)
    started = start(client)
    simulator.result = unfinished(12, 14, 108_000)

    body = submit(client, db, started, frames=108_000).json()

    assert body["status"] == "forfeit" and body["result"] == "loss"
    assert body["record"]["survived_ms"] == 1_800_000
    assert body["elo"] is None and body["is_best_survival"] is False


def test_guest_cannot_forfeit_before_time_limit(client, db, simulator):
    add_opponent(db)
    started = start(client)
    simulator.result = unfinished(3, 4, 3_000)
    response = submit(client, db, started, frames=3_000, end_reason="forfeit")
    assert response.status_code == 422
    assert response.json()["fields"] == {"end_reason": "NOT_ALLOWED"}


def test_owner_rules(client, db, make_client):
    add_opponent(db)
    login(client, "owner")
    member_match = start(client)
    guest_browser = make_client()
    guest_match = start(guest_browser)

    stranger = make_client()
    login(stranger, "stranger")
    anonymous = make_client()

    def post(c, started):
        backdate(db, started["match_id"], seconds=200)
        return c.post(
            f"{BASE}/games/volleyball/matches/{started['match_id']}/result",
            json=replay_body(started),
        )

    assert post(stranger, member_match).json()["code"] == "MATCH_OWNER_MISMATCH"
    assert post(anonymous, member_match).status_code == 401
    assert post(stranger, guest_match).json()["code"] == "MATCH_OWNER_MISMATCH"
    assert post(guest_browser, guest_match).status_code == 200


def test_result_checks(client, db, simulator):
    add_opponent(db)
    login(client)
    started = start(client)
    url = f"{BASE}/games/volleyball/matches/{started['match_id']}/result"
    backdate(db, started["match_id"], seconds=500)

    def post(body):
        return client.post(url, json=body)

    outdated = post({**replay_body(started), "rules_version": RULES_VERSION + 1})
    assert outdated.status_code == 409 and outdated.json()["code"] == "RULES_OUTDATED"
    assert post(replay_body(started, version=1)).json()["fields"] == {
        "replay": "UNSUPPORTED_VERSION"
    }
    for bad in (
        replay_body(started, seed=started["seed"] + 1),
        replay_body(started, rules_version=1),
    ):
        rejected = post(bad)
        assert rejected.status_code == 422
        assert rejected.json() == {
            "code": "REPLAY_REJECTED",
            "message": "replay was rejected",
            "fields": {"replay": "MISMATCH"},
        }
    assert post(replay_body(started, game_id="tennis")).json()["fields"] == {
        "replay.game_id": "UNKNOWN"
    }
    assert post(replay_body(started, inputs="@@not-base64@@")).json()["fields"] == {
        "replay.inputs": "INVALID_FORMAT"
    }
    too_long = base64.b64encode(bytes(108_001)).decode()
    assert post(replay_body(started, inputs=too_long)).json()["fields"] == {
        "replay.inputs": "TOO_LONG"
    }
    assert post({**replay_body(started), "end_reason": "quit"}).json()["fields"] == {
        "end_reason": "INVALID_FORMAT"
    }
    simulator.result = MISMATCH
    assert post(replay_body(started)).json()["fields"] == {"replay": "MISMATCH"}
    # 15점으로 끝났는데 forfeit으로 올리면 불일치
    simulator.result = finished(15, 3, 6_000)
    assert post(replay_body(started, end_reason="forfeit")).json()["code"] == "REPLAY_REJECTED"
    assert db.get(Match, uuid.UUID(started["match_id"])).status == "started"


def test_clock_check_rejects_too_fast_replay(client, db):
    add_opponent(db)
    started = start(client)
    response = client.post(
        f"{BASE}/games/volleyball/matches/{started['match_id']}/result", json=replay_body(started)
    )
    assert response.json()["fields"] == {"replay": "MISMATCH"}


def test_path_errors(client, db):
    add_opponent(db)
    started = start(client)
    body = replay_body(started)
    bad_uuid = client.post(f"{BASE}/games/volleyball/matches/not-a-uuid/result", json=body)
    unknown = client.post(f"{BASE}/games/volleyball/matches/{uuid.uuid4()}/result", json=body)
    assert bad_uuid.json()["fields"] == {"match_id": "INVALID_FORMAT"}
    assert unknown.status_code == 404


def test_deadline_passed_becomes_forfeit(client, db):
    add_opponent(db, elo=1258)
    login(client)
    started = start(client)
    backdate(db, started["match_id"], seconds=25 * 3600)

    response = client.post(
        f"{BASE}/games/volleyball/matches/{started['match_id']}/result", json=replay_body(started)
    )

    assert response.status_code == 409 and response.json()["code"] == "MATCH_ALREADY_RECORDED"
    db.expire_all()
    row = db.get(Match, uuid.UUID(started["match_id"]))
    assert (row.status, row.result, row.user_score, row.ai_score) == ("forfeit", "loss", 0, 0)
    assert row.survived_ticks is None and row.user_elo_after < 1000


def test_simulator_unavailable_keeps_match_started(client, db, simulator):
    add_opponent(db)
    started = start(client)
    simulator.result = SimulatorUnavailable("volleyball")
    response = submit(client, db, started)
    assert response.status_code == 500
    assert response.json() == {"code": "INTERNAL_ERROR", "message": "internal error"}
    db.expire_all()
    assert db.get(Match, uuid.UUID(started["match_id"])).status == "started"


def test_replay_view_owner_only(client, db, make_client):
    add_opponent(db)
    login(client)
    started = start(client)
    submit(client, db, started)
    url = f"{BASE}/games/volleyball/me/matches/{started['match_id']}/replay"

    own = client.get(url)
    other = make_client()
    login(other, "other")

    assert own.status_code == 200
    body = own.json()
    assert body["frames"] == 10_812 and body["result"] == "win"
    assert body["replay"]["seed"] == started["seed"]
    assert set(body["replay"]) == {"game_id", "version", "rules_version", "seed", "inputs"}
    assert other.get(url).status_code == 404
    assert (
        client.get(f"{BASE}/games/volleyball/me/matches/{uuid.uuid4()}/replay").status_code == 404
    )


@pytest.mark.parametrize(
    ("result", "frames", "end_reason", "expected"),
    [
        (finished(15, 12, 10_812), 10_812, "completed", ("completed", "win")),
        (finished(12, 15, 10_812), 10_812, "completed", ("completed", "loss")),
        (unfinished(7, 5, 5_700), 5_700, "forfeit", ("forfeit", "loss")),
        # 30분 상한에 닿은 경기는 스스로 포기하지 않아도 forfeit이다.
        (unfinished(11, 13, 108_000), 108_000, "completed", ("forfeit", "loss")),
    ],
    ids=["win", "loss", "user-forfeit", "time-limit-forfeit"],
)
def test_replay_view_status_matches_record_list(
    client, db, simulator, result, frames, end_reason, expected
):
    """포기와 일반 패배가 리플레이에서도 전적 목록과 같은 값으로 나뉜다(#74)."""
    add_opponent(db)
    login(client)
    simulator.result = result
    started = start(client)
    saved = submit(client, db, started, frames=frames, end_reason=end_reason)
    assert saved.status_code == 200, saved.text
    base = f"{BASE}/games/volleyball/me/matches"

    replay = client.get(f"{base}/{started['match_id']}/replay").json()
    [item] = client.get(base).json()["items"]

    assert (replay["status"], replay["result"]) == expected
    assert (item["status"], item["result"]) == expected
    db.expire_all()
    row = db.get(Match, uuid.UUID(started["match_id"]))
    assert (replay["status"], replay["user_side"]) == (row.status, row.user_side)
    assert replay["user_side"] == "left"
