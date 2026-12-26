"""게스트·세션 쿠키 규칙과 늦게 도착한 로그아웃 응답(#129, S110-01, #137 S134-01). 합성 계정·경기만 쓴다.

기준은 openapi.yaml의 `SetGuestCookie`·`ClearGuestCookie`·`ClearSessionCookie` 헤더와
`startMatch`·`logout`·`claimGuestMatches` 설명, 그리고 security.py 머리말의 쿠키 속성이다.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select

from game_cat_api.models import Guest, LoginSession, Match, User
from game_cat_api.security import GUEST_COOKIE, SESSION_COOKIE, hash_token, utcnow
from tests.support import BASE, add_opponent, login, start, submit

# `__Host-` 쿠키는 Path=/, Secure가 있어야 하고 Domain이 없어야 한다. 화면 스크립트는 읽지 못한다(HttpOnly).
COMMON = {"path": "/", "httponly": True, "secure": True, "samesite": "lax"}
GUEST_ISSUED = {**COMMON, "max-age": "31536000"}
CLEARED = {**COMMON, "max-age": "0"}


def _set_cookies(response: httpx.Response) -> dict[str, tuple[str, dict[str, str | bool]]]:
    """Set-Cookie 헤더를 이름별 (값, 속성)으로 나눈다. 속성 이름은 소문자, 값이 없는 속성은 True."""
    parsed: dict[str, tuple[str, dict[str, str | bool]]] = {}
    for header in response.headers.get_list("set-cookie"):
        pair, *attrs = (part.strip() for part in header.split(";"))
        name, _, value = pair.partition("=")
        options: dict[str, str | bool] = {}
        for attr in attrs:
            key, sep, attr_value = attr.partition("=")
            options[key.lower()] = attr_value.lower() if sep else True
        assert name not in parsed, f"{name} 쿠키가 한 응답에 두 번 있다"
        parsed[name] = (value.strip('"'), options)
    return parsed


def _start_raw(client, **kwargs) -> httpx.Response:
    return client.post(
        f"{BASE}/games/volleyball/matches", json={"opponent_id": "volley-hard"}, **kwargs
    )


# --- 게스트 쿠키: 발급 ---------------------------------------------------------------------


def test_guest_cookie_is_issued_with_host_prefix_attributes(client, db):
    add_opponent(db)
    response = _start_raw(client)

    assert response.status_code == 201
    cookies = _set_cookies(response)
    assert set(cookies) == {GUEST_COOKIE}
    token, options = cookies[GUEST_COOKIE]
    assert options == GUEST_ISSUED
    assert len(token) >= 32
    # 원문은 쿠키에만 있고 DB에는 해시만 있다.
    guest = db.scalar(select(Guest))
    assert guest.token_hash == hash_token(token) and guest.token_hash != token


def test_guest_cookie_is_not_issued_when_not_starting_a_guest_match(client, db, make_client):
    add_opponent(db)
    # 회원 경기 시작
    login(client)
    member = _start_raw(client)
    assert member.status_code == 201 and GUEST_COOKIE not in _set_cookies(member)
    # 게스트 경기 수 조회는 쿠키가 없어도 만들지 않는다.
    reader = make_client()
    summary = reader.get(f"{BASE}/guests/me")
    assert summary.json() == {"match_count": 0} and "set-cookie" not in summary.headers
    # 만료·무효 세션 쿠키로 시작하면 401이고 게스트로 넘기지 않는다.
    expired = make_client()
    rejected = _start_raw(expired, headers={"Cookie": f"{SESSION_COOKIE}=unknown-session"})
    assert rejected.status_code == 401 and "set-cookie" not in rejected.headers
    assert db.scalar(select(func.count()).select_from(Guest)) == 0


def test_unknown_guest_cookie_gets_a_new_guest(client, db):
    add_opponent(db)
    response = _start_raw(client, headers={"Cookie": f"{GUEST_COOKIE}=not-a-real-guest"})

    assert response.status_code == 201
    token, options = _set_cookies(response)[GUEST_COOKIE]
    assert token != "not-a-real-guest" and options == GUEST_ISSUED
    assert db.scalar(select(Guest)).token_hash == hash_token(token)


def test_guest_cookie_linked_to_other_account_gets_a_new_guest(client, db, make_client):
    """S134-01: 다른 계정에 연결된(기록을 옮긴) 게스트 쿠키로 시작하면 그 게스트를 쓰지 않고 새로 발급한다."""
    add_opponent(db)
    start(client)
    old_token = client.cookies[GUEST_COOKIE]
    # 아직 연결 전이면 같은 게스트를 그대로 쓰고 쿠키를 다시 주지 않는다.
    reused = _start_raw(client)
    assert reused.status_code == 201 and "set-cookie" not in reused.headers

    # 다른 브라우저의 회원이 이 게스트 기록을 옮긴 상태로 만든다(쿠키 사본이 이 브라우저에 남음).
    login(make_client(), "other-member")
    db.expire_all()
    old_guest = db.scalar(select(Guest))
    other = db.scalar(select(User).where(User.google_sub == "other-member"))
    old_guest.linked_user_id = other.user_id
    old_guest.linked_at = utcnow()
    db.commit()

    response = _start_raw(client)

    assert response.status_code == 201
    token, options = _set_cookies(response)[GUEST_COOKIE]
    assert token != old_token and options == GUEST_ISSUED
    db.expire_all()
    new_guest = db.scalar(select(Guest).where(Guest.token_hash == hash_token(token)))
    assert new_guest is not None and new_guest.guest_id != old_guest.guest_id
    assert new_guest.linked_user_id is None
    # 새 경기는 새 게스트 것이고, 연결된 게스트의 경기는 늘지 않는다.
    row = db.get(Match, uuid.UUID(response.json()["match_id"]))
    assert row.guest_id == new_guest.guest_id and row.user_id is None
    old_matches = (
        select(func.count()).select_from(Match).where(Match.guest_id == old_guest.guest_id)
    )
    assert db.scalar(old_matches) == 2
    # 브라우저는 새 쿠키로 바꿔 든다.
    assert client.cookies[GUEST_COOKIE] == token


@pytest.mark.parametrize("linked_to", ["other-member", "same-member"])
def test_guest_cookie_linked_to_an_account_cannot_submit_result(
    client, db, make_client, simulator, linked_to
):
    """#145: 계정에 연결된(기록을 옮긴) 게스트 쿠키로는 어느 계정이든 게스트 경기 결과를 저장하지 못한다.

    지금 흐름에서는 닿지 않는 경로다(옮길 때 경기의 guest_id를 비우고 끝나지 않은 경기는 지운다).
    방어 심층으로 고정하려고 연결 상태를 DB에 직접 만든다.
    """
    add_opponent(db)
    started = start(client)
    guest_token = client.cookies[GUEST_COOKIE]
    if linked_to == "same-member":
        login(client, linked_to)  # 이 브라우저의 회원 세션 쿠키가 같이 가도 결과는 같다.
    else:
        login(make_client(), linked_to)
    db.expire_all()
    guest = db.scalar(select(Guest))
    member = db.scalar(select(User).where(User.google_sub == linked_to))
    guest.linked_user_id = member.user_id
    guest.linked_at = utcnow()
    db.commit()

    rejected = submit(client, db, started)

    assert rejected.status_code == 409
    assert rejected.json() == {
        "code": "MATCH_OWNER_MISMATCH",
        "message": "match was started by another owner",
    }
    # 쿠키 삭제나 새 쿠키를 주지 않고, 경기 행도 그대로다.
    assert "set-cookie" not in rejected.headers
    assert client.cookies[GUEST_COOKIE] == guest_token
    db.expire_all()
    row = db.get(Match, uuid.UUID(started["match_id"]))
    assert row.submitted_at is None and row.result is None
    assert row.guest_id == guest.guest_id and row.user_id is None

    # 연결만 풀면 같은 쿠키·같은 경기가 저장된다. 거부 이유가 연결 상태뿐임을 확인한다.
    guest = db.get(Guest, guest.guest_id)
    guest.linked_user_id = None
    guest.linked_at = None
    db.commit()
    assert submit(client, db, started).status_code == 200


# --- 게스트 쿠키: 유지 ---------------------------------------------------------------------


def test_login_and_logout_never_touch_the_guest_cookie(client, db, simulator):
    add_opponent(db)
    submit(client, db, start(client))
    guest_token = client.cookies[GUEST_COOKIE]

    logged_in = client.post(f"{BASE}/auth/google", json={"id_token": "ok:cookie-member"})
    assert set(_set_cookies(logged_in)) == {SESSION_COOKIE}
    logged_out = client.post(f"{BASE}/auth/logout")
    assert set(_set_cookies(logged_out)) == {SESSION_COOKIE}

    assert client.cookies[GUEST_COOKIE] == guest_token
    assert client.get(f"{BASE}/guests/me").json() == {"match_count": 1}


def test_logged_in_browser_saves_its_own_guest_match_as_guest(client, db, make_client):
    """S110-01: 게스트 경기의 주인은 게스트 쿠키로만 가린다. 회원 세션 쿠키가 같이 와도 보지 않는다."""
    add_opponent(db)
    guest_match = start(client)
    login(client, "same-member")  # 기록 이전 전. 이 브라우저에는 세션·게스트 쿠키가 둘 다 있다.

    # 같은 회원의 다른 브라우저(세션 쿠키만)는 이 게스트 경기의 주인이 아니다.
    other_browser = make_client()
    login(other_browser, "same-member")
    assert submit(other_browser, db, guest_match).json()["code"] == "MATCH_OWNER_MISMATCH"

    saved = submit(client, db, guest_match)
    assert saved.status_code == 200
    db.expire_all()
    row = db.get(Match, uuid.UUID(guest_match["match_id"]))
    assert row.user_id is None and row.guest_id is not None


# --- 게스트 쿠키: 삭제 ---------------------------------------------------------------------


def test_claim_clears_guest_cookie_with_matching_attributes(client, db, simulator):
    add_opponent(db)
    submit(client, db, start(client))
    login(client)

    response = client.post(f"{BASE}/me/guest-claims")

    assert response.json()["migrated_count"] == 1
    # 이름·Path·Secure가 발급 때와 같아야 브라우저가 지운다.
    assert _set_cookies(response) == {GUEST_COOKIE: ("", CLEARED)}
    assert GUEST_COOKIE not in client.cookies


# --- 로그아웃: 상태와 상관없이 같은 응답 ----------------------------------------------------


def _expired_session(client, db) -> str:
    login(client, "expired-member")
    db.expire_all()
    row = db.scalar(select(LoginSession))
    row.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    return client.cookies[SESSION_COOKIE]


def _already_logged_out(client, db) -> str:
    login(client, "logged-out-member")
    token = client.cookies[SESSION_COOKIE]
    assert client.post(f"{BASE}/auth/logout").status_code == 204
    return token


@pytest.mark.parametrize(
    "state",
    [
        pytest.param(lambda client, db: None, id="no-cookie"),
        pytest.param(lambda client, db: "unknown-session", id="unknown-session"),
        pytest.param(_expired_session, id="expired-session"),
        pytest.param(_already_logged_out, id="already-logged-out"),
    ],
)
def test_late_logout_gets_the_same_204_in_every_state(client, db, make_client, state):
    token = state(client, db)
    browser = make_client()
    headers = {"Cookie": f"{SESSION_COOKIE}={token}"} if token else {}

    response = browser.post(f"{BASE}/auth/logout", headers=headers)

    assert response.status_code == 204 and response.content == b""
    assert _set_cookies(response) == {SESSION_COOKIE: ("", CLEARED)}
    assert db.scalar(select(func.count()).select_from(LoginSession)) == 0


def test_late_logout_removes_only_its_own_session(client, db, make_client):
    """#129 2번: 로그아웃(세션 A)이 늦게 처리되는 사이 같은 브라우저가 B로 다시 로그인한 경우."""
    login(client, "member-a")
    token_a = client.cookies[SESSION_COOKIE]
    login(client, "member-b")
    token_b = client.cookies[SESSION_COOKIE]

    # 로그아웃 요청은 B 로그인 전에 A 쿠키를 싣고 떠났고, 서버에는 B 로그인 뒤에 닿았다.
    in_flight = make_client()
    late = in_flight.post(f"{BASE}/auth/logout", headers={"Cookie": f"{SESSION_COOKIE}={token_a}"})
    assert late.status_code == 204

    # 서버: A 세션만 지우고 B 세션은 남는다.
    db.expire_all()
    assert db.get(LoginSession, hash_token(token_a)) is None
    assert db.get(LoginSession, hash_token(token_b)) is not None
    b_only = make_client()
    me = b_only.get(f"{BASE}/me", headers={"Cookie": f"{SESSION_COOKIE}={token_b}"})
    assert me.status_code == 200

    # 브라우저: 삭제 Set-Cookie는 값을 가리지 않고 이름·Path로 지우므로, 이 응답을 B 다음에 받으면
    # B 쿠키가 지워진다. 그래서 웹은 로그인 요청을 보내기 전에 진행 중인 로그아웃을 기다린다(session.ts).
    client.cookies.extract_cookies(late)
    assert SESSION_COOKIE not in client.cookies
