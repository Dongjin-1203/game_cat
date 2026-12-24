"""기록 삭제와 계정 삭제(합성 데이터). 지워지는 것과 남는 것, 다른 회원 데이터가 그대로인지를 고정한다."""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from game_cat_api import deletion, storage
from game_cat_api.config import Settings, get_settings
from game_cat_api.models import (
    AiModel,
    Game,
    Guest,
    LoginSession,
    Match,
    User,
    UserGameRating,
)
from game_cat_api.security import utcnow
from tests.support import (
    API_DIR,
    BASE,
    TABLES,
    add_opponent,
    login,
    replay_body,
    set_nickname,
    start,
    submit,
)

ME = f"{BASE}/me"
RECORDS = f"{BASE}/games/volleyball/me/matches"
PATHS = pytest.mark.parametrize("path", [ME, RECORDS])
OTHER_GAME = "synthetic-game"


@pytest.fixture
def other_game(db):
    """두 번째 게임. 끝나면 지워 다른 테스트에 남기지 않는다."""
    db.add(Game(game_id=OTHER_GAME, name="합성 게임", rules_version=1))
    db.commit()
    yield OTHER_GAME
    db.rollback()
    db.execute(text("TRUNCATE matches, user_game_ratings, ai_models CASCADE"))
    db.execute(text("DELETE FROM games WHERE game_id = :g"), {"g": OTHER_GAME})
    db.commit()


def remove(client, path: str, **kwargs):
    kwargs.setdefault("json", {"confirm": True})
    return client.request("DELETE", path, **kwargs)


def replay_root() -> Path:
    return Path(get_settings().replay_dir)


def files() -> set[str]:
    root = replay_root()
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def snapshot(db: Session) -> dict[str, list[str]]:
    """모든 테이블의 모든 행. 남의 데이터가 한 칸도 바뀌지 않았는지 본다."""
    db.rollback()
    return {
        table: sorted(db.scalars(text(f"SELECT t::text FROM {table} t")).all())
        for table in (*TABLES, "games")
    }


def rows_of(db: Session, user_id: uuid.UUID) -> dict[str, int]:
    """그 회원의 ID가 들어 있는 행 수(테이블 전체를 글자로 찾아 빠뜨린 칸도 잡는다)."""
    return {
        table: sum(str(user_id) in row for row in rows)
        for table, rows in snapshot(db).items()
        if any(str(user_id) in row for row in rows)
    }


def user_id_of(db: Session, sub: str) -> uuid.UUID:
    db.rollback()
    return db.scalars(select(User.user_id).where(User.google_sub == sub)).one()


def play(client, db, count: int = 1) -> list[dict]:
    started = []
    for _ in range(count):
        match = start(client)
        response = submit(client, db, match)
        assert response.status_code == 200, response.text
        started.append(match)
    return started


def copy_match_to(db: Session, match_id: str, game_id: str) -> Match:
    """같은 회원의 다른 게임 경기 하나(전적, 리플레이 파일 포함)."""
    source = db.get(Match, uuid.UUID(match_id))
    assert source is not None and source.user_id is not None
    model = AiModel(
        deployment_id=uuid.uuid4(),
        game_id=game_id,
        opponent_id="synthetic-opponent",
        name="합성 상대",
        tagline="합성",
        character_key="synthetic",
        difficulty="easy",
        algorithm="dqn",
        elo=900.0,
        model={},
        deployed_at=source.started_at,
    )
    db.add(model)
    db.flush()
    match = Match(
        match_id=uuid.uuid4(),
        game_id=game_id,
        deployment_id=model.deployment_id,
        user_id=source.user_id,
        status="completed",
        result="win",
        seed=1,
        rules_version=1,
        started_at=source.started_at,
        submit_deadline=source.submit_deadline,
        user_side="left",
    )
    match.replay_key = storage.replay_key(game_id, match.started_at, match.match_id)
    storage.save(match.replay_key, {"synthetic": True})
    db.add_all([match, UserGameRating(user_id=source.user_id, game_id=game_id, elo=1010.0)])
    db.commit()
    return match


# --- 지워지는 것과 남는 것 ------------------------------------------------------------------


def test_delete_records_removes_only_this_game_and_keeps_account(client, db, other_game):
    add_opponent(db)
    login(client, "member-1")
    set_nickname(client, "합성냥01")
    played = play(client, db, 5)
    start(client)  # 결과를 안 보낸 경기
    other = copy_match_to(db, played[0]["match_id"], other_game)
    board = f"{BASE}/games/volleyball/leaderboard"
    assert any(row["kind"] == "user" for row in client.get(board).json()["items"])

    response = remove(client, RECORDS)

    assert response.status_code == 204 and response.content == b""
    assert "set-cookie" not in response.headers
    db.expire_all()
    assert db.scalars(select(Match.match_id)).all() == [other.match_id]
    assert db.scalars(select(UserGameRating.game_id)).all() == [other_game]
    assert files() == {other.replay_key}
    # 계정과 로그인은 그대로, 전적은 처음 상태, 리더보드에서는 빠진다.
    assert client.get(ME).json()["nickname"] == "합성냥01"
    stats = client.get(f"{BASE}/games/volleyball/me/stats").json()
    assert (stats["elo"], stats["wins"], stats["rated_match_count"]) == (1000, 0, 0)
    assert stats["best_survived_ms"] is None
    assert client.get(RECORDS).json() == {"items": [], "next_cursor": None}
    assert all(row["kind"] == "ai" for row in client.get(board).json()["items"])
    assert client.get(f"{board}/me").json()["rank"] is None


def test_delete_records_with_nothing_to_delete_is_204(client, db):
    login(client)
    assert remove(client, RECORDS).status_code == 204
    assert remove(client, RECORDS).status_code == 204


def test_delete_account_removes_every_trace_in_all_games(client, db, make_client, other_game):
    add_opponent(db)
    login(client, "member-1")
    set_nickname(client, "합성냥01")
    played = play(client, db, 2)
    start(client)
    copy_match_to(db, played[0]["match_id"], other_game)
    second_browser = make_client()
    login(second_browser, "member-1")
    user_id = user_id_of(db, "member-1")
    assert rows_of(db, user_id).keys() >= {"users", "sessions", "matches", "rate_limits"}

    response = remove(client, ME)

    assert response.status_code == 204 and response.content == b""
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("__Host-gc_session=") and "Max-Age=0" in cookie
    assert rows_of(db, user_id) == {}
    assert files() == set()
    for table in ("users", "sessions", "matches", "user_game_ratings"):
        assert snapshot(db)[table] == [], table
    # 다른 브라우저의 세션도 끝난다.
    assert second_browser.get(ME).status_code == 401
    assert client.get(ME).status_code == 401


def test_same_google_account_comes_back_as_new_member(client, db):
    login(client, "member-1")
    set_nickname(client, "합성냥01")
    old = user_id_of(db, "member-1")
    assert remove(client, ME).status_code == 204

    body = login(client, "member-1")

    assert body["is_new_user"] is True and body["user"]["nickname"] is None
    assert body["user"]["user_id"] != str(old)
    set_nickname(client, "합성냥01")  # 닉네임도 풀려 있다


@PATHS
def test_other_members_and_guests_are_untouched(client, db, make_client, path):
    """남의 회원 데이터, 연결 안 된 게스트 기록, AI 상대, 사본 파일은 한 칸도 바뀌지 않는다."""
    add_opponent(db)
    other, guest = make_client(), make_client()
    login(other, "member-2")
    set_nickname(other, "합성냥02")
    play(other, db, 2)
    start(other)
    play(guest, db)
    # 익명 학습 사본 자리(replays/ 밖). 원본과 잇는 값이 없으므로 삭제가 찾거나 지우지 않는다.
    copy = replay_root() / "training" / "synthetic-copy.json.gz"
    copy.parent.mkdir(parents=True)
    copy.write_bytes(b"synthetic")
    before, files_before = snapshot(db), files()

    login(client, "member-1")
    play(client, db, 2)
    start(client)
    user_id = user_id_of(db, "member-1")
    assert remove(client, path).status_code == 204

    after = snapshot(db)
    for table, rows in before.items():
        if table == "rate_limits":
            continue  # 로그인 IP 계수는 요청 때마다 늘어난다
        mine = [row for row in after[table] if str(user_id) in row]
        assert sorted(set(after[table]) - set(mine)) == rows, table
    assert files() == files_before
    assert len(other.get(RECORDS).json()["items"]) == 2
    assert guest.get(f"{BASE}/guests/me").json() == {"match_count": 1}


@PATHS
def test_claimed_guest_records_are_deleted(client, db, path):
    """옮긴 게스트 기록과, 옮길 때 끝나지 않아 게스트 쪽에 남은 경기도 함께 지운다."""
    add_opponent(db)
    play(client, db)
    unfinished_match = start(client)
    guest_id = str(db.scalars(select(Guest.guest_id)).one())
    assert any(guest_id in row for row in snapshot(db)["rate_limits"])
    login(client, "member-1")
    assert client.post(f"{BASE}/me/guest-claims").json()["migrated_count"] == 1
    db.expire_all()
    left = db.get(Match, uuid.UUID(unfinished_match["match_id"]))
    assert left.user_id is None and left.guest_id is not None

    assert remove(client, path).status_code == 204

    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Match)) == 0
    assert files() == set()
    # 계정 삭제는 회원에 연결된 게스트 행도 지운다. 기록 삭제는 계정과 함께 남긴다.
    assert db.scalar(select(func.count()).select_from(Guest)) == (0 if path == ME else 1)
    if path == ME:
        # 게스트 ID가 든 호출 제한 행까지 어디에도 남지 않는다.
        left_rows = [row for rows in snapshot(db).values() for row in rows if guest_id in row]
        assert left_rows == []


def test_unclaimed_guest_of_same_browser_stays(client, db):
    """로그인만 하고 옮기지 않은 게스트 기록은 회원 데이터가 아니다."""
    add_opponent(db)
    play(client, db)
    login(client, "member-1")

    assert remove(client, ME).status_code == 204

    assert client.get(f"{BASE}/guests/me").json() == {"match_count": 1}
    assert len(files()) == 1


@PATHS
def test_result_sent_after_deletion_is_404(client, db, path):
    add_opponent(db)
    login(client)
    match = start(client)
    assert remove(client, path).status_code == 204

    response = client.post(
        f"{BASE}/games/volleyball/matches/{match['match_id']}/result", json=replay_body(match)
    )

    assert response.status_code == 404 and response.json()["code"] == "NOT_FOUND"
    assert files() == set()


@PATHS
def test_replay_without_key_is_deleted_by_match_id(client, db, path):
    """파일을 쓴 뒤 커밋에 실패하면 replay_key가 빈 채 파일만 남는다. 그 파일도 지운다."""
    add_opponent(db)
    login(client)
    match = db.get(Match, uuid.UUID(start(client)["match_id"]))
    key = storage.replay_key(match.game_id, match.started_at, match.match_id)
    storage.save(key, {"synthetic": True})
    assert match.replay_key is None and files() == {key}

    assert remove(client, path).status_code == 204

    assert files() == set()


@PATHS
def test_already_deleted_replay_file_is_ok(client, db, path):
    """보관 기간이 지나 파일이 먼저 지워진 경기."""
    add_opponent(db)
    login(client)
    play(client, db)
    db.expire_all()
    match = db.scalars(select(Match)).one()
    storage.delete(match.replay_key)
    match.replay_key = None
    db.commit()

    assert remove(client, path).status_code == 204

    assert db.scalar(select(func.count()).select_from(Match)) == 0


# --- 인증, 재확인, 호출 제한 ------------------------------------------------------------------


@PATHS
@pytest.mark.parametrize(
    "kwargs",
    [
        {"json": {"confirm": False}},
        {"json": {"confirm": None}},
        {"json": {"confirm": "true"}},
        {"json": {"confirm": 1}},
        {"json": {}},
        {"json": []},
        {"json": None},
        {"content": b"confirm=true", "headers": {"Content-Type": "text/plain"}},
    ],
    ids=["false", "null", "string", "number", "empty", "array", "no-body", "not-json"],
)
def test_confirm_true_is_required(client, db, path, kwargs):
    add_opponent(db)
    login(client)
    play(client, db)
    before = files()

    response = remove(client, path, **kwargs)

    assert response.status_code == 422, response.text
    assert response.json()["code"] == "VALIDATION_ERROR"
    assert response.json()["fields"] == {"confirm": "REQUIRED"}
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Match)) == 1
    assert files() == before


@PATHS
def test_unknown_body_field_is_rejected(client, path):
    login(client)
    response = remove(client, path, json={"confirm": True, "user_id": "synthetic"})
    assert response.status_code == 422
    assert response.json()["fields"] == {"user_id": "INVALID_FORMAT"}


@PATHS
def test_session_and_origin_are_required(client, db, make_client, path):
    add_opponent(db)
    login(client)
    play(client, db)
    anonymous = make_client()
    start(anonymous)  # 게스트 쿠키만 있는 브라우저

    rejected = [
        remove(anonymous, path),
        remove(client, path, headers={"Origin": "https://other.example.test"}),
    ]
    origin = client.headers.pop("Origin")
    rejected.append(remove(client, path))
    client.headers["Origin"] = origin

    for response in rejected:
        assert response.status_code == 401
        assert response.json()["code"] == "UNAUTHORIZED"
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Match)) == 2


def test_expired_session_cannot_delete(client, db):
    login(client)
    session = db.scalars(select(LoginSession)).one()
    session.expires_at = session.created_at
    db.commit()
    assert remove(client, ME).status_code == 401
    assert db.scalar(select(func.count()).select_from(User)) == 1


def test_unknown_game_is_404(client, db):
    login(client)
    assert remove(client, f"{BASE}/games/no-such-game/me/matches").status_code == 404
    bad = remove(client, f"{BASE}/games/BAD_ID/me/matches")
    assert bad.status_code == 422 and bad.json()["fields"] == {"game_id": "INVALID_FORMAT"}


def test_rate_limit_is_five_per_hour_per_member(client, db, make_client, monkeypatch):
    # 창 경계에 걸려 계수가 갈라지지 않게 시각을 고정한다.
    fixed = utcnow()
    monkeypatch.setattr("game_cat_api.ratelimit.utcnow", lambda: fixed)
    login(client, "member-1")
    for _ in range(5):
        assert remove(client, RECORDS).status_code == 204

    for path in (RECORDS, ME):  # 두 삭제를 합쳐서 센다
        limited = remove(client, path)
        assert limited.status_code == 429 and limited.json()["code"] == "RATE_LIMITED"
        assert int(limited.headers["Retry-After"]) >= 1
    assert client.get(ME).status_code == 200

    other = make_client()
    login(other, "member-2")
    assert remove(other, RECORDS).status_code == 204


# --- 실패와 동시 요청 ------------------------------------------------------------------------


@PATHS
def test_storage_failure_keeps_rows_and_can_be_retried(client, db, path, monkeypatch):
    add_opponent(db)
    login(client)
    play(client, db, 2)
    real_delete, calls = storage.delete, []

    def fail_second(key):
        calls.append(key)
        if len(calls) == 2:
            raise storage.StorageError("synthetic")
        return real_delete(key)

    monkeypatch.setattr(storage, "delete", fail_second)
    response = remove(client, path)

    assert response.status_code == 500 and response.json()["code"] == "INTERNAL_ERROR"
    db.expire_all()
    # 행이 남아 있어야 남은 파일을 다시 찾아 지울 수 있다.
    assert db.scalar(select(func.count()).select_from(Match)) == 2
    assert client.get(ME).status_code == 200

    monkeypatch.setattr(storage, "delete", real_delete)
    assert remove(client, path).status_code == 204
    assert files() == set()


@PATHS
@pytest.mark.parametrize("broken", ["missing", "not-a-folder", "no-access"])
def test_unusable_replay_folder_keeps_rows(client, db, path, broken, tmp_path, monkeypatch):
    """저장 폴더 설정이나 연결이 잘못되면 "이미 없는 파일"로 보지 않고 멈춘다(GC-PR65-F01)."""
    add_opponent(db)
    login(client)
    play(client, db, 2)
    start(client)
    settings, good, saved = get_settings(), get_settings().replay_dir, files()
    before = snapshot(db)
    wrong = tmp_path / "wrong"
    if broken == "not-a-folder":
        wrong.write_bytes(b"synthetic")
    elif broken == "no-access":

        def denied(self):
            raise PermissionError("synthetic")

        monkeypatch.setattr(Path, "is_dir", denied)
    monkeypatch.setattr(settings, "replay_dir", str(wrong))

    response = remove(client, path)

    assert response.status_code == 500 and response.json()["code"] == "INTERNAL_ERROR"
    after = snapshot(db)
    for table in ("matches", "user_game_ratings", "users", "sessions"):
        assert after[table] == before[table], table
    # 설정을 고치면 같은 요청으로 끝까지 지워진다.
    monkeypatch.undo()
    settings.replay_dir = good
    assert files() == saved and len(saved) == 2
    assert remove(client, path).status_code == 204
    assert files() == set()


@PATHS
def test_server_without_any_saved_replay_can_delete(client, db, path):
    """리플레이를 저장한 적이 없으면 폴더도 없다. 끝나지 않은 경기만 있는 회원은 지울 수 있다."""
    add_opponent(db)
    login(client)
    start(client)
    assert not replay_root().exists()
    assert remove(client, path).status_code == 204
    assert db.scalar(select(func.count()).select_from(Match)) == 0


@pytest.mark.parametrize("bad", ["0", "-1"])
def test_delete_limit_below_one_refuses_to_start(bad):
    """실제 실행 명령(uvicorn)이 실패 코드로 끝나고 비밀값을 찍지 않는다(GC-PR65-F04)."""
    secret = f"synthetic-{secrets.token_hex(8)}"
    names = ("DATABASE_URL", "GOOGLE_CLIENT_ID", "EMAIL_HMAC_KEY")
    result = subprocess.run(
        [sys.executable, "-m", "uvicorn", "game_cat_api.main:app", "--port", "0"],
        cwd=API_DIR,
        env={**os.environ, **dict.fromkeys(names, secret), "RATE_DELETE_USER": bad},
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    output = result.stdout + result.stderr
    assert result.returncode != 0
    assert "rate_delete_user" in output.lower()
    assert "Application startup complete" not in output
    leaked = secret in output
    assert not leaked


def test_delete_limit_of_one_is_allowed(monkeypatch):
    monkeypatch.setenv("RATE_DELETE_USER", "1")
    assert Settings().rate_delete_user == 1


@PATHS
def test_waits_for_result_being_saved(client, db, engine, path):
    """결과 저장이 경기 행을 잠그고 있으면 끝나기를 기다렸다가, 그때 쓴 파일까지 지운다."""
    add_opponent(db)
    login(client)
    match_id = uuid.UUID(start(client)["match_id"])
    responses = []
    with Session(engine) as saving:
        row = saving.scalars(
            select(Match).where(Match.match_id == match_id).with_for_update()
        ).one()
        worker = threading.Thread(target=lambda: responses.append(remove(client, path)))
        worker.start()
        worker.join(timeout=0.5)
        assert worker.is_alive()
        row.replay_key = storage.replay_key(row.game_id, row.started_at, row.match_id)
        storage.save(row.replay_key, {"synthetic": True})
        saving.commit()
    worker.join(timeout=10)

    assert [r.status_code for r in responses] == [204]
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Match)) == 0
    assert files() == set()


@PATHS
def test_lock_never_released_is_500_and_deletes_nothing(client, db, engine, path, monkeypatch):
    monkeypatch.setattr(deletion, "LOCK_ATTEMPTS", 2)
    add_opponent(db)
    login(client)
    play(client, db)
    before = files()
    with Session(engine) as saving:
        saving.scalars(select(Match).with_for_update()).all()
        assert remove(client, path).status_code == 500
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(Match)) == 1
    assert files() == before


@PATHS
def test_log_has_counts_only(client, db, path, caplog):
    add_opponent(db)
    login(client, "member-1")
    set_nickname(client, "합성냥01")
    match = play(client, db)[0]
    user_id = user_id_of(db, "member-1")
    caplog.clear()
    with caplog.at_level("INFO", logger="game_cat_api"):
        assert remove(client, path).status_code == 204

    messages = [r.getMessage() for r in caplog.records if r.name == "game_cat_api"]
    kind = "account" if path == ME else "records"
    assert messages == [f"{kind} deleted matches=1 replays=1"]
    for secret in (str(user_id), match["match_id"], "member-1", "합성냥01"):
        assert secret not in caplog.text


def test_every_table_with_member_id_is_covered(engine):
    """회원이나 게스트를 가리키는 테이블이 새로 생기면 삭제 범위를 다시 보게 한다."""
    with engine.connect() as conn:
        tables = conn.scalars(
            text(
                "SELECT DISTINCT conrelid::regclass::text FROM pg_constraint "
                "WHERE contype = 'f' AND confrelid IN "
                "('users'::regclass, 'guests'::regclass, 'matches'::regclass)"
            )
        ).all()
    assert set(tables) == {"guests", "matches", "sessions", "user_game_ratings"}
