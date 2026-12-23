"""리더보드 순서·필터·페이지와 내 순위 카드(합성 회원을 DB에 직접 넣는다)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from game_cat_api.models import Match, User, UserGameRating
from tests.support import BASE, add_opponent, login

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def member(db, nickname, elo, *, matches=6, best=None, last=T0, wins=0, opponent=None, sub=None):
    user = User(
        user_id=uuid.uuid4(),
        google_sub=sub or f"sub-{nickname}",
        nickname=nickname,
        nickname_key=nickname.lower() if nickname else None,
        terms_accepted_at=T0,
    )
    db.add(user)
    db.flush()
    db.add(
        UserGameRating(
            user_id=user.user_id,
            game_id="volleyball",
            elo=elo,
            rated_match_count=matches,
            best_survived_ticks=best,
            last_rated_at=last,
        )
    )
    if opponent is not None:
        for i in range(matches):
            db.add(
                Match(
                    match_id=uuid.uuid4(),
                    game_id="volleyball",
                    deployment_id=opponent.deployment_id,
                    user_id=user.user_id,
                    status="completed",
                    seed=i,
                    rules_version=2,
                    started_at=T0 + timedelta(minutes=i),
                    submit_deadline=T0 + timedelta(days=1),
                    result="win" if i < wins else "loss",
                    user_score=15 if i < wins else 3,
                    ai_score=3 if i < wins else 15,
                    user_side="left",
                    ai_elo_at_match=opponent.elo,
                )
            )
    db.commit()
    return user


def rows(client, **params):
    response = client.get(f"{BASE}/games/volleyball/leaderboard", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_order_and_ties(client, db):
    hard = add_opponent(db, "volley-hard", elo=1258.0)
    add_opponent(db, "volley-champion", name="챔피언 고양이", difficulty="champion", elo=1746.0)
    member(db, "냥A", 1320.0, best=15_000, opponent=hard, wins=4)
    member(db, "냥B", 1258.0, best=100, opponent=hard)  # AI와 Elo가 같으면 유저가 먼저
    member(db, "냥C", 1100.0, best=None, last=T0)
    member(db, "냥D", 1100.0, best=None, last=T0 - timedelta(days=1))  # 먼저 기록한 순
    member(db, "냥E", 1100.0, best=200)  # 최고 버틴 시간이 길면 먼저
    member(db, "냥F", 1500.0, matches=4)  # 5경기 미만은 빠진다
    member(db, None, 1600.0, sub="no-nick")  # 닉네임 전은 빠진다

    items = rows(client)["items"]

    names = [
        i["user"]["nickname"] if i["kind"] == "user" else i["ai"]["opponent_id"] for i in items
    ]
    assert names == ["volley-champion", "냥A", "냥B", "volley-hard", "냥E", "냥D", "냥C"]
    assert [i["rank"] for i in items] == list(range(1, 8))
    top_user = items[1]
    assert top_user["user"] == {
        "nickname": "냥A",
        "rated_match_count": 6,
        "win_rate": round(4 / 6, 3),
        "best_survived_ms": 250_000,
        "has_won_vs_ai": True,
    }
    assert "user" not in items[0] and items[0]["ai"]["user_win_rate"] is None
    assert items[3]["ai"]["user_win_rate"] == round(4 / 12, 3)


def test_filters_keep_global_rank_and_paging(client, db):
    add_opponent(db, "volley-hard", elo=1258.0)
    member(db, "냥A", 1320.0)
    member(db, "냥B", 1100.0)

    users = rows(client, filter="user")["items"]
    ais = rows(client, filter="ai")["items"]
    assert [i["rank"] for i in users] == [1, 3]
    assert [i["rank"] for i in ais] == [2]

    page1 = rows(client, limit=2)
    page2 = rows(client, limit=2, cursor=page1["next_cursor"])
    assert [i["rank"] for i in page1["items"]] == [1, 2] and page1["next_cursor"]
    assert [i["rank"] for i in page2["items"]] == [3] and page2["next_cursor"] is None

    bad = client.get(f"{BASE}/games/volleyball/leaderboard", params={"cursor": "e30"})
    assert bad.json()["fields"] == {"cursor": "INVALID_FORMAT"}
    assert client.get(f"{BASE}/games/volleyball/leaderboard", params={"filter": "bots"}).json()[
        "fields"
    ] == {"filter": "INVALID_FORMAT"}
    assert rows(client, filter="all")["items"][0]["is_me"] is False


def test_empty_board(client):
    assert rows(client) == {"items": [], "next_cursor": None}


def test_is_me_and_invalid_session_is_guest_view(client, db, make_client):
    login(client, "me-sub")
    db.expire_all()
    me = db.scalar(select(User).where(User.google_sub == "me-sub"))
    me.nickname, me.nickname_key = "나야나", "나야나"
    db.add(
        UserGameRating(user_id=me.user_id, game_id="volleyball", elo=1200.0, rated_match_count=5)
    )
    db.commit()

    assert rows(client)["items"][0]["is_me"] is True
    stale = make_client()
    response = stale.get(
        f"{BASE}/games/volleyball/leaderboard", headers={"Cookie": "__Host-gc_session=stale"}
    )
    assert response.status_code == 200 and response.json()["items"][0]["is_me"] is False


def _card(client):
    response = client.get(f"{BASE}/games/volleyball/leaderboard/me")
    assert response.status_code == 200, response.text
    return response.json()


def _me(db, sub, elo, matches):
    db.expire_all()
    user = db.scalar(select(User).where(User.google_sub == sub))
    user.nickname, user.nickname_key = "카드냥", "카드냥"
    db.add(
        UserGameRating(
            user_id=user.user_id, game_id="volleyball", elo=elo, rated_match_count=matches
        )
    )
    db.commit()


def test_card_below_ai_and_first_place(client, db):
    add_opponent(db, "volley-hard", elo=1258.0)
    login(client, "card")
    _me(db, "card", 1196.4, 12)

    card = _card(client)

    assert card["rank"] == 2 and card["elo"] == 1196 and card["required_matches"] == 5
    assert card["above"] == {
        "kind": "ai",
        "opponent_id": "volley-hard",
        "name": "베테랑 고양이",
        "elo": 1258,
        "elo_gap": 62,
    }
    assert card["has_won_vs_ai"] is False


def test_card_below_user_with_same_display_elo(client, db):
    member(db, "윗냥", 1320.4, best=500)
    login(client, "card")
    _me(db, "card", 1320.2, 20)

    above = _card(client)["above"]
    assert above == {"kind": "user", "opponent_id": None, "name": "윗냥", "elo": 1320, "elo_gap": 0}


def test_card_unranked_and_requires_session(client, db, make_client):
    login(client, "card")
    _me(db, "card", 1042.0, 3)
    card = _card(client)
    assert card["rank"] is None and card["above"] is None and card["rated_match_count"] == 3
    assert make_client().get(f"{BASE}/games/volleyball/leaderboard/me").status_code == 401


def test_card_first_place(client, db):
    add_opponent(db, "volley-hard", elo=1258.0)
    login(client, "card")
    _me(db, "card", 1801.0, 40)
    card = _card(client)
    assert card["rank"] == 1 and card["above"] is None
