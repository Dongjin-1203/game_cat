"""게스트 기록 수·기록 이전, 전적 지표·경기 목록, 정리 작업(합성 데이터)."""

from __future__ import annotations

import contextlib
import threading
import uuid
from collections.abc import Iterator
from datetime import timedelta

from sqlalchemy import Engine, event, select, text

from game_cat_api import storage
from game_cat_api.jobs import run_daily
from game_cat_api.models import Guest, LoginSession, Match, User, UserGameRating
from game_cat_api.security import GUEST_COOKIE, utcnow
from tests.support import (
    BASE,
    TABLES,
    add_opponent,
    backdate,
    finished,
    login,
    replay_body,
    start,
    submit,
    unfinished,
)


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


def _everything(db) -> str:
    """모든 표의 모든 값. 게스트를 가리키는 값이 어디에도 남지 않았는지 본다."""
    db.commit()
    return "\n".join(
        str(row) for t in TABLES for row in db.execute(text(f"SELECT to_jsonb(t) FROM {t} t"))
    )


def test_claim_deletes_guest_info_and_keeps_records(client, db, make_client):
    add_opponent(db)
    other = make_client()
    submit(other, db, start(other))
    other_guest = db.scalar(select(Guest.guest_id))
    moved = start(client)
    assert submit(client, db, moved).status_code == 200
    unfinished = uuid.UUID(start(client)["match_id"])
    db.expire_all()
    guest = db.scalar(select(Guest).where(Guest.guest_id != other_guest))
    guest_id, token_hash = str(guest.guest_id), guest.token_hash
    row = db.get(Match, unfinished)
    # 저장 뒤 커밋이 실패해 파일만 남은 경우
    key = storage.replay_key(row.game_id, row.started_at, row.match_id)
    storage.save(key, {"synthetic": True})
    login(client)
    login(client)  # 같은 게스트를 적어 둔 세션이 하나 더 있다
    before = _everything(db)
    assert before.count(guest_id) >= 5 and token_hash in before

    body = client.post(f"{BASE}/me/guest-claims").json()

    assert body["migrated_count"] == 1
    after = _everything(db)
    assert guest_id not in after and token_hash not in after
    db.expire_all()
    assert db.scalars(select(Guest.guest_id)).all() == [other_guest]
    assert db.get(Match, unfinished) is None and storage.load(key) is None
    items = client.get(f"{BASE}/games/volleyball/me/matches").json()["items"]
    assert [i["match_id"] for i in items] == [moved["match_id"]]
    assert items[0]["migrated_from_guest"] is True and items[0]["replay_available"] is True
    replay = f"{BASE}/games/volleyball/me/matches/{moved['match_id']}/replay"
    assert client.get(replay).status_code == 200
    assert other.get(f"{BASE}/guests/me").json() == {"match_count": 1}


def test_old_guest_cookie_cannot_reach_anything_after_claim(client, db, make_client):
    add_opponent(db)
    moved = start(client)
    submit(client, db, moved)
    unfinished = start(client)
    old_token = client.cookies.get(GUEST_COOKIE)
    old_id = db.scalar(select(Guest.guest_id))
    login(client)
    assert client.post(f"{BASE}/me/guest-claims").json()["migrated_count"] == 1

    thief = make_client()
    header = {"Cookie": f"{GUEST_COOKIE}={old_token}"}
    assert thief.get(f"{BASE}/guests/me", headers=header).json() == {"match_count": 0}
    url = f"{BASE}/games/volleyball/matches"
    late = thief.post(
        f"{url}/{unfinished['match_id']}/result", json=replay_body(unfinished), headers=header
    )
    assert late.status_code == 404
    again = thief.post(f"{url}/{moved['match_id']}/result", json=replay_body(moved), headers=header)
    assert again.status_code == 401  # 이제 회원 경기라 세션이 필요하다
    # 옛 쿠키로 다른 계정에 로그인해도 옮길 것이 없고 첫 회원의 기록은 그대로다.
    thief.cookies.set(GUEST_COOKIE, old_token, domain="testserver.local", path="/")
    login(thief, "member-2")
    claim = thief.post(f"{BASE}/me/guest-claims")
    assert claim.status_code == 200 and claim.json() == {"migrated_count": 0, "games": []}
    assert thief.get(f"{BASE}/games/volleyball/me/matches").json()["items"] == []
    assert len(client.get(f"{BASE}/games/volleyball/me/matches").json()["items"]) == 1
    # 옛 쿠키로 새 경기를 시작하면 새 게스트다.
    fresh = make_client()
    response = fresh.post(url, json={"opponent_id": "volley-hard"}, headers=header)
    assert response.status_code == 201 and GUEST_COOKIE in response.headers["set-cookie"]
    db.expire_all()
    assert db.scalars(select(Guest.guest_id)).one() != old_id


@contextlib.contextmanager
def _paused(
    engine: Engine, when: str, statement: str, bucket: str = ""
) -> Iterator[tuple[threading.Event, threading.Event]]:
    """그 SQL을 처음 실행하기 직전(before)이나 직후(after)에 요청을 멈춰 둔다. (멈춤, 놓아주기)를 준다."""
    reached, release = threading.Event(), threading.Event()

    def pause(conn, cursor, sql, params, context, executemany):
        if statement in sql and bucket in str(params) and not reached.is_set():
            reached.set()
            release.wait(timeout=10)

    name = f"{when}_cursor_execute"
    event.listen(engine, name, pause)
    try:
        yield reached, release
    finally:
        release.set()
        event.remove(engine, name, pause)


def _claim_and_start_requests(client, db, make_client):
    """기록 이전과, 같은 게스트 쿠키로 다른 탭이 보낸 경기 시작. 게스트 ID와 스레드 둘, 응답을 준다."""
    add_opponent(db)
    submit(client, db, start(client))
    guest_id = str(db.scalar(select(Guest.guest_id)))
    header = {"Cookie": f"{GUEST_COOKIE}={client.cookies.get(GUEST_COOKIE)}"}
    db.commit()
    login(client)
    tab = make_client()  # 로그인 전에 보낸 요청이라 세션 쿠키가 없다
    url, body = f"{BASE}/games/volleyball/matches", {"opponent_id": "volley-hard"}
    responses = {}

    def claim():
        responses["claim"] = client.post(f"{BASE}/me/guest-claims")

    def begin():
        responses["start"] = tab.post(url, json=body, headers=header)

    return guest_id, threading.Thread(target=claim), threading.Thread(target=begin), responses


def test_match_started_just_before_claim_commit_leaves_no_guest_id(client, db, engine, make_client):
    """이전이 커밋되기 직전에 온 경기 시작은 기다렸다가 새 게스트로 시작한다(GC-PR66-F04)."""
    guest_id, claim, begin, responses = _claim_and_start_requests(client, db, make_client)
    with _paused(engine, "after", "DELETE FROM rate_limits") as (reached, release):
        claim.start()
        assert reached.wait(timeout=10)
        begin.start()
        begin.join(timeout=0.5)
        assert begin.is_alive()
        release.set()
        claim.join(timeout=10)
        begin.join(timeout=10)

    left = guest_id in _everything(db)
    assert not left
    assert responses["claim"].json()["migrated_count"] == 1
    assert responses["start"].status_code == 201
    assert GUEST_COOKIE in responses["start"].headers["set-cookie"]


def test_claim_waits_for_match_being_started(client, db, engine, make_client):
    """경기 시작이 먼저 게스트를 확인했으면 이전이 기다렸다가 그 호출 제한 행까지 지운다(GC-PR66-F04)."""
    guest_id, claim, begin, responses = _claim_and_start_requests(client, db, make_client)
    bucket = f"match:guest:{guest_id}"
    with _paused(engine, "before", "INSERT INTO rate_limits", bucket) as (reached, release):
        begin.start()
        assert reached.wait(timeout=10)
        claim.start()
        claim.join(timeout=0.5)
        release.set()
        begin.join(timeout=10)
        claim.join(timeout=10)

    left = guest_id in _everything(db)
    assert not left
    assert responses["start"].status_code == 201
    assert responses["claim"].json()["migrated_count"] == 1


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
