"""게스트 기록 수·기록 이전, 전적 지표·경기 목록, 정리 작업(합성 데이터)."""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select

from game_cat_api.jobs import run_daily
from game_cat_api.models import Guest, LoginSession, Match, User, UserGameRating
from game_cat_api.security import utcnow
from tests.support import BASE, add_opponent, backdate, finished, login, start, submit, unfinished


def test_guest_summary_without_cookie_is_zero(client):
    response = client.get(f"{BASE}/guests/me")
    assert response.status_code == 200 and response.json() == {"match_count": 0}


def test_guest_claim_moves_finished_matches_and_recomputes_elo(client, db, simulator):
    add_opponent(db)
    first = start(client)
    submit(client, db, first)
    simulator.result = finished(4, 15, 9_000)
    second = start(client)
    submit(client, db, second, frames=9_000)
    start(client)  # 아직 끝나지 않은 경기는 옮기지 않는다
    overdue = start(client)
    backdate(db, overdue["match_id"], seconds=25 * 3600)  # 서버가 끝내는 24시간 기한
    assert client.get(f"{BASE}/guests/me").json() == {"match_count": 3}

    login(client)
    response = client.post(f"{BASE}/me/guest-claims")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["migrated_count"] == 3
    game = body["games"][0]
    assert game["game_id"] == "volleyball" and game["migrated_count"] == 3
    assert game["rated_match_count"] == 3
    assert game["best_survived_ms"] == 180_200
    assert "__Host-gc_guest=" in response.headers["set-cookie"]
    assert "Max-Age=0" in response.headers["set-cookie"]
    # 한 번만: 다시 불러도 0
    assert client.post(f"{BASE}/me/guest-claims").json() == {"migrated_count": 0, "games": []}
    stats = client.get(f"{BASE}/games/volleyball/me/stats").json()
    assert stats["wins"] == 1 and stats["losses"] == 2 and stats["forfeits"] == 1
    items = client.get(f"{BASE}/games/volleyball/me/matches").json()["items"]
    assert all(item["migrated_from_guest"] for item in items)


def test_guest_claim_after_ten_minutes_keeps_cookie(client, db, simulator):
    add_opponent(db)
    submit(client, db, start(client))
    login(client)
    db.expire_all()
    session = db.scalar(select(LoginSession))
    session.created_at -= timedelta(minutes=11)
    db.commit()

    response = client.post(f"{BASE}/me/guest-claims")

    assert response.status_code == 409
    assert response.json()["code"] == "GUEST_MIGRATION_EXPIRED"
    assert "set-cookie" not in response.headers


def test_guest_linked_to_other_account_clears_cookie(client, db):
    add_opponent(db)
    submit(client, db, start(client))
    login(client, "member-1")
    login(client, "member-2")  # 같은 브라우저(게스트 쿠키)로 다른 계정 로그인
    db.expire_all()
    # 로그인 뒤 다른 계정(member-1)이 먼저 이 게스트를 옮긴 상태를 만든다.
    first_user = db.scalar(select(User).where(User.google_sub == "member-1"))
    guest = db.scalar(select(Guest))
    guest.linked_user_id = first_user.user_id
    guest.linked_at = utcnow()
    db.commit()

    response = client.post(f"{BASE}/me/guest-claims")

    assert response.status_code == 409
    assert response.json()["code"] == "GUEST_ALREADY_LINKED"
    assert "Max-Age=0" in response.headers["set-cookie"]


def test_claim_without_guest_cookie_is_empty(client):
    login(client)
    response = client.post(f"{BASE}/me/guest-claims")
    assert response.json() == {"migrated_count": 0, "games": []}
    assert "set-cookie" not in response.headers


def test_stats_without_matches(client):
    login(client)
    assert client.get(f"{BASE}/games/volleyball/me/stats").json() == {
        "game_id": "volleyball",
        "elo": 1000,
        "elo_delta_last": None,
        "rated_match_count": 0,
        "wins": 0,
        "losses": 0,
        "forfeits": 0,
        "win_rate": None,
        "recent10_win_rate": None,
        "current_streak": 0,
        "best_streak": 0,
        "best_survived_ms": None,
    }


def _play(client, db, simulator, results):
    for won in results:
        simulator.result = finished(15, 10, 9_000) if won else finished(10, 15, 9_000)
        submit(client, db, start(client), frames=9_000)


def test_stats_streaks_and_rates(client, db, simulator):
    add_opponent(db)
    login(client)
    _play(client, db, simulator, [True, True, False, True])
    # 시작 시각 순서가 유지되게 모든 경기를 같은 길이로 둔다(submit이 길이만큼 시작 시각을 당긴다).
    simulator.result = unfinished(3, 2, 9_000)
    submit(client, db, start(client), frames=9_000, end_reason="forfeit")
    _play(client, db, simulator, [True, True])

    stats = client.get(f"{BASE}/games/volleyball/me/stats").json()

    assert stats["wins"] == 5 and stats["losses"] == 2 and stats["forfeits"] == 1
    assert stats["win_rate"] == round(5 / 7, 3)
    assert stats["current_streak"] == 2 and stats["best_streak"] == 2
    assert stats["rated_match_count"] == 7
    assert stats["best_survived_ms"] == 150_000
    assert isinstance(stats["elo_delta_last"], int)


def test_match_list_paging_and_filters(client, db, simulator):
    add_opponent(db)
    login(client)
    _play(client, db, simulator, [True, False, True])
    url = f"{BASE}/games/volleyball/me/matches"

    page1 = client.get(url, params={"limit": 2}).json()
    page2 = client.get(url, params={"limit": 2, "cursor": page1["next_cursor"]}).json()
    wins = client.get(url, params={"result": "win"}).json()["items"]

    assert len(page1["items"]) == 2 and page1["next_cursor"]
    assert len(page2["items"]) == 1 and page2["next_cursor"] is None
    ids = [i["match_id"] for i in page1["items"] + page2["items"]]
    assert len(set(ids)) == 3
    assert [i["started_at"] for i in page1["items"]] == sorted(
        [i["started_at"] for i in page1["items"]], reverse=True
    )
    assert {i["result"] for i in wins} == {"win"} and len(wins) == 2
    item = page1["items"][0]
    assert item["replay_available"] is True and item["migrated_from_guest"] is False


def test_list_query_errors(client):
    login(client)
    url = f"{BASE}/games/volleyball/me/matches"
    assert client.get(url, params={"limit": 101}).json()["fields"] == {"limit": "TOO_LARGE"}
    assert client.get(url, params={"limit": 0}).json()["fields"] == {"limit": "INVALID_FORMAT"}
    assert client.get(url, params={"limit": "x"}).json()["fields"] == {"limit": "INVALID_FORMAT"}
    assert client.get(url, params={"result": "draw"}).json()["fields"] == {
        "result": "INVALID_FORMAT"
    }
    assert client.get(url, params={"cursor": "%%%"}).json()["fields"] == {
        "cursor": "INVALID_FORMAT"
    }
    assert client.get(f"{BASE}/games/tennis/me/stats").status_code == 404


def test_daily_job_expires_overdue_and_old_sessions(client, db):
    add_opponent(db, elo=1258)
    login(client)
    started = start(client)
    backdate(db, started["match_id"], seconds=25 * 3600)
    db.expire_all()
    session = db.scalar(select(LoginSession))
    session.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()

    summary = run_daily(db)

    assert summary["ratings"] == 1 and summary["sessions"] == 1
    db.expire_all()
    match = db.get(Match, uuid.UUID(started["match_id"]))
    assert match.status == "forfeit" and match.result == "loss"
    rating = db.scalar(select(UserGameRating))
    assert rating.rated_match_count == 1 and rating.elo < 1000
