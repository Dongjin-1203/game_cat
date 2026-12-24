"""60일 보관: 원본 리플레이 삭제, 옮기지 않은 게스트 삭제, 경계·재실행·상한(합성 데이터)."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta, timezone
from functools import partial

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from game_cat_api import jobs, storage
from game_cat_api.config import get_settings
from game_cat_api.jobs import run_daily
from game_cat_api.models import AiModel, Guest, Match, RateLimit, User, UserGameRating
from game_cat_api.retention import purge_expired, replay_expired
from game_cat_api.security import utcnow
from tests.support import BASE, add_opponent, login, start, submit

NOW = datetime(2027, 3, 1, 0, 0, tzinfo=UTC)
DAYS_60 = timedelta(days=60)
TICK = timedelta(microseconds=1)


@pytest.fixture(autouse=True)
def replay_root(tmp_path, monkeypatch):
    root = tmp_path / "replays"
    monkeypatch.setattr(get_settings(), "replay_dir", str(root))
    return root


@pytest.fixture
def model(db) -> AiModel:
    return add_opponent(db)


def add_user(db: Session) -> User:
    user = User(user_id=uuid.uuid4(), google_sub=str(uuid.uuid4()), terms_accepted_at=NOW)
    db.add(user)
    db.commit()
    return user


def add_guest(db: Session, created_at: datetime, linked: User | None = None) -> Guest:
    guest = Guest(
        guest_id=uuid.uuid4(),
        token_hash=uuid.uuid4().hex,
        created_at=created_at,
        linked_user_id=linked.user_id if linked else None,
        linked_at=created_at if linked else None,
    )
    db.add(guest)
    db.commit()
    return guest


def add_match(
    db: Session,
    model: AiModel,
    started_at: datetime,
    *,
    user: User | None = None,
    guest: Guest | None = None,
    record_key: bool = True,
) -> tuple[uuid.UUID, str]:
    """끝난 경기와 리플레이 파일. `record_key=False`면 저장 뒤 커밋이 실패한 경우처럼 파일만 있다."""
    match_id = uuid.uuid4()
    key = storage.replay_key("volleyball", started_at, match_id)
    storage.save(key, {"synthetic": True})
    db.add(
        Match(
            match_id=match_id,
            game_id="volleyball",
            deployment_id=model.deployment_id,
            user_id=user.user_id if user else None,
            guest_id=guest.guest_id if guest else None,
            status="completed",
            seed=1,
            rules_version=3,
            started_at=started_at,
            submit_deadline=started_at + timedelta(hours=24),
            result="win",
            user_score=15,
            ai_score=3,
            survived_ticks=9_000,
            user_side="left",
            user_elo_before=1000.0,
            user_elo_after=1016.0,
            replay_key=key if record_key else None,
        )
    )
    db.commit()
    return match_id, key


def count(db: Session, table) -> int:
    return db.scalar(select(func.count()).select_from(table))


def test_boundary_is_exactly_sixty_days(db, model):
    user = add_user(db)
    exact, exact_key = add_match(db, model, NOW - DAYS_60, user=user)
    younger, younger_key = add_match(db, model, NOW - DAYS_60 + TICK, user=user)

    result = purge_expired(db, now=NOW)

    assert (result.replays, result.failed, result.remaining) == (1, 0, 0)
    assert storage.load(exact_key) is None and storage.load(younger_key) is not None
    db.expire_all()
    gone, kept = db.get(Match, exact), db.get(Match, younger)
    assert gone.replay_key is None and gone.replay_deleted_at == NOW
    assert kept.replay_key == younger_key and kept.replay_deleted_at is None


def test_boundary_does_not_depend_on_time_zone(db, model, engine):
    """같은 순간이면 서울 시각으로 적어도, DB 접속의 시간대가 달라도 결과가 같다."""
    seoul = timezone(timedelta(hours=9))
    assert replay_expired((NOW - DAYS_60).astimezone(seoul), NOW)
    assert not replay_expired((NOW - DAYS_60 + TICK).astimezone(seoul), NOW)
    user = add_user(db)
    add_match(db, model, (NOW - DAYS_60).astimezone(seoul), user=user)
    add_match(db, model, (NOW - DAYS_60 + TICK).astimezone(seoul), user=user)
    with Session(engine, expire_on_commit=False) as other:
        other.connection().exec_driver_sql("SET TIME ZONE 'Asia/Seoul'")
        assert purge_expired(other, now=NOW.astimezone(seoul)).replays == 1


def test_member_record_and_elo_stay(db, model):
    user = add_user(db)
    match_id, _ = add_match(db, model, NOW - timedelta(days=400), user=user)
    db.add(UserGameRating(user_id=user.user_id, game_id="volleyball", elo=1016.0))
    db.commit()

    purge_expired(db, now=NOW)

    db.expire_all()
    match = db.get(Match, match_id)
    assert (match.result, match.user_score, match.ai_score) == ("win", 15, 3)
    assert (match.survived_ticks, match.user_elo_after) == (9_000, 1016.0)
    assert db.scalar(select(UserGameRating.elo)) == 1016.0


def test_file_without_recorded_key_is_deleted(db, model):
    user = add_user(db)
    _, old = add_match(db, model, NOW - DAYS_60, user=user, record_key=False)
    _, young = add_match(db, model, NOW - DAYS_60 + TICK, user=user, record_key=False)
    assert purge_expired(db, now=NOW).replays == 1
    assert storage.load(old) is None and storage.load(young) is not None


def test_running_twice_changes_nothing(db, model):
    match_id, _ = add_match(db, model, NOW - DAYS_60, user=add_user(db))
    first = run_daily(db, now=NOW)
    second = run_daily(db, now=NOW + timedelta(hours=1))
    assert first["replays"] == 1
    assert not any(second.values())
    db.expire_all()
    assert db.get(Match, match_id).replay_deleted_at == NOW


def test_missing_file_counts_as_deleted(db, model):
    """파일을 지운 뒤 커밋 전에 멈춘 경우: 다음 실행이 DB를 마저 비운다."""
    match_id, key = add_match(db, model, NOW - DAYS_60, user=add_user(db))
    assert storage.delete(key) is True
    assert storage.delete(key) is False
    result = purge_expired(db, now=NOW)
    assert (result.replays, result.failed) == (1, 0)
    db.expire_all()
    assert db.get(Match, match_id).replay_key is None


def test_cap_stops_and_next_run_continues_from_oldest(db, model):
    user = add_user(db)
    keys = [add_match(db, model, NOW - DAYS_60 - timedelta(days=d), user=user)[1] for d in range(5)]
    first = purge_expired(db, now=NOW, batch=2, cap=3)
    assert (first.replays, first.remaining) == (3, 2)
    assert [storage.load(k) is None for k in keys] == [False, False, True, True, True]
    second = purge_expired(db, now=NOW, batch=2, cap=3)
    assert (second.replays, second.remaining) == (2, 0)


def test_commits_every_batch(db, model, monkeypatch):
    user = add_user(db)
    for _ in range(5):
        add_match(db, model, NOW - DAYS_60, user=user)
    commits = []
    real = db.commit
    monkeypatch.setattr(db, "commit", lambda: (commits.append(1), real()))
    purge_expired(db, now=NOW, batch=2)
    assert len(commits) == 3


def test_failed_file_keeps_row_and_others_continue(db, model, monkeypatch):
    user = add_user(db)
    bad_id, bad_key = add_match(db, model, NOW - timedelta(days=90), user=user)
    add_match(db, model, NOW - DAYS_60, user=user)
    real = storage.delete

    def flaky(key: str) -> bool:
        if key == bad_key:
            raise storage.StorageError("synthetic")
        return real(key)

    monkeypatch.setattr(storage, "delete", flaky)
    result = purge_expired(db, now=NOW, batch=1)
    assert (result.replays, result.failed, result.remaining) == (1, 1, 1)
    db.expire_all()
    assert db.get(Match, bad_id).replay_key == bad_key

    monkeypatch.setattr(storage, "delete", real)
    assert purge_expired(db, now=NOW).replays == 1


def test_wrong_replay_dir_does_not_clear_keys(db, model, tmp_path, monkeypatch):
    match_id, key = add_match(db, model, NOW - DAYS_60, user=add_user(db))
    monkeypatch.setattr(get_settings(), "replay_dir", str(tmp_path / "typo"))
    result = purge_expired(db, now=NOW)
    assert (result.replays, result.failed) == (0, 1)
    db.expire_all()
    assert db.get(Match, match_id).replay_key == key


def test_command_exits_nonzero_when_a_file_failed(db, engine, model, tmp_path, monkeypatch):
    add_match(db, model, utcnow() - timedelta(days=61), user=add_user(db))
    monkeypatch.setattr(jobs, "get_sessionmaker", lambda: lambda: Session(engine))
    root = get_settings().replay_dir
    monkeypatch.setattr(get_settings(), "replay_dir", str(tmp_path / "typo"))
    with pytest.raises(SystemExit) as stopped:
        jobs.main()
    assert stopped.value.code == 1
    monkeypatch.setattr(get_settings(), "replay_dir", root)
    jobs.main()


def test_rate_limit_rows_are_deleted_when_the_longest_window_ends(db):
    hour = timedelta(hours=1)
    for name, started in (("ended", NOW - hour), ("open", NOW - hour + TICK)):
        db.add(RateLimit(bucket=f"guest:ip:{name}", window_start=started, count=1))
    db.commit()
    assert run_daily(db, now=NOW)["rate_limits"] == 1
    assert db.scalars(select(RateLimit.bucket)).all() == ["guest:ip:open"]


def test_guest_is_deleted_sixty_days_after_last_match(db, model):
    old = add_guest(db, NOW - timedelta(days=100))
    _, first = add_match(db, model, NOW - timedelta(days=100), guest=old)
    _, last = add_match(db, model, NOW - DAYS_60, guest=old)
    active = add_guest(db, NOW - timedelta(days=100))
    kept_id, replay = add_match(db, model, NOW - timedelta(days=100), guest=active)
    add_match(db, model, NOW - DAYS_60 + TICK, guest=active)
    active_id = active.guest_id

    result = purge_expired(db, now=NOW)

    assert (result.guests, result.guest_matches, result.remaining) == (1, 2, 0)
    assert storage.load(first) is None and storage.load(last) is None
    db.expire_all()
    assert db.scalars(select(Guest.guest_id)).all() == [active_id]
    # 아직 쓰는 게스트의 오래된 경기는 기록만 남고 리플레이는 지워진다.
    assert db.get(Match, kept_id).result == "win" and storage.load(replay) is None


def test_guest_without_matches_uses_created_at(db):
    add_guest(db, NOW - DAYS_60)
    kept = add_guest(db, NOW - DAYS_60 + TICK).guest_id
    assert purge_expired(db, now=NOW).guests == 1
    assert db.scalars(select(Guest.guest_id)).all() == [kept]


def test_linked_guest_and_moved_matches_stay(db, model):
    user = add_user(db)
    guest = add_guest(db, NOW - timedelta(days=100), linked=user)
    match_id, key = add_match(db, model, NOW - timedelta(days=100), user=user, guest=guest)
    result = purge_expired(db, now=NOW)
    assert (result.replays, result.guests, result.guest_matches) == (1, 0, 0)
    assert storage.load(key) is None
    db.expire_all()
    assert db.get(Match, match_id).guest_id is not None and count(db, Guest) == 1


def test_unfinished_match_kept_after_file_failure_is_purged(client, db, monkeypatch):
    """옮길 때 파일을 지우지 못하면 주인 표시가 없는 행만 남고, 60일에 파일과 함께 지워진다."""
    add_opponent(db)
    left = start(client)
    db.expire_all()
    left_at = db.get(Match, uuid.UUID(left["match_id"])).started_at
    key = storage.replay_key("volleyball", left_at, uuid.UUID(left["match_id"]))
    storage.save(key, {"synthetic": True})
    login(client)
    real = storage.delete

    def fail(key: str) -> bool:
        raise storage.StorageError("synthetic")

    monkeypatch.setattr(storage, "delete", fail)
    assert client.post(f"{BASE}/me/guest-claims").status_code == 200
    monkeypatch.setattr(storage, "delete", real)
    db.expire_all()
    row = db.get(Match, uuid.UUID(left["match_id"]))
    assert row.guest_id is None and row.user_id is None and count(db, Guest) == 0
    db.commit()

    assert run_daily(db, now=left_at + DAYS_60 - TICK)["guest_matches"] == 0
    summary = run_daily(db, now=left_at + DAYS_60)
    assert (summary["guest_matches"], summary["remaining"]) == (1, 0)
    assert storage.load(key) is None and count(db, Match) == 0


def test_claim_deletes_unfinished_match_without_replay_folder(client, db, replay_root):
    """리플레이를 한 번도 저장하지 않아 폴더가 없는 서버에서도 끝나지 않은 경기를 바로 지운다."""
    add_opponent(db)
    start(client)
    login(client)
    assert not replay_root.exists()

    assert client.post(f"{BASE}/me/guest-claims").status_code == 200

    db.expire_all()
    assert count(db, Match) == 0 and count(db, Guest) == 0


def test_left_behind_match_counts_toward_cap_and_failure(db, model, monkeypatch):
    guest = add_guest(db, NOW - timedelta(days=100), linked=add_user(db))
    for _ in range(2):
        add_match(db, model, NOW - DAYS_60, guest=guest)
    first = purge_expired(db, now=NOW, cap=3)
    assert (first.replays, first.guest_matches, first.remaining) == (2, 1, 1)
    assert purge_expired(db, now=NOW, cap=3).guest_matches == 1

    add_match(db, model, NOW - DAYS_60, guest=guest)

    def fail(key: str) -> bool:
        raise storage.StorageError("synthetic")

    monkeypatch.setattr(storage, "delete", fail)
    result = purge_expired(db, now=NOW)
    assert (result.failed, result.guest_matches) == (1, 0)
    assert result.remaining > 0 and count(db, Match) == 1


def test_command_warns_and_exits_nonzero_when_rows_remain(db, engine, monkeypatch, caplog):
    for _ in range(3):
        add_guest(db, utcnow() - timedelta(days=61))
    monkeypatch.setattr(jobs, "get_sessionmaker", lambda: lambda: Session(engine))
    monkeypatch.setattr(jobs, "purge_expired", partial(purge_expired, cap=2))
    with caplog.at_level(logging.WARNING, logger="game_cat_api"):
        with pytest.raises(SystemExit) as stopped:
            jobs.main()
        assert stopped.value.code == 1
        assert "remaining=1" in caplog.text
        caplog.clear()
        jobs.main()  # 다음 실행이 나머지를 지우면 정상 종료
        assert caplog.text == ""


def test_guest_cap_and_failed_file(db, model, monkeypatch):
    guest = add_guest(db, NOW - timedelta(days=100))
    for _ in range(3):
        add_match(db, model, NOW - timedelta(days=70), guest=guest)
    # 리플레이 3건을 지운 뒤 남은 상한 2건만 경기 행에 쓴다.
    first = purge_expired(db, now=NOW, batch=2, cap=5)
    assert (first.replays, first.guest_matches, first.guests, first.remaining) == (3, 2, 0, 1)
    second = purge_expired(db, now=NOW, batch=2, cap=5)
    assert (second.guest_matches, second.guests, second.remaining) == (1, 1, 0)

    broken = add_guest(db, NOW - timedelta(days=100))
    add_match(db, model, NOW - timedelta(days=70), guest=broken)

    def fail(key: str) -> bool:
        raise storage.StorageError("synthetic")

    monkeypatch.setattr(storage, "delete", fail)
    result = purge_expired(db, now=NOW)
    assert (result.failed, result.guests, result.guest_matches) == (1, 0, 0)
    assert count(db, Guest) == 1 and count(db, Match) == 1


def test_guest_locked_by_another_request_is_left_for_next_run(db, engine, model):
    guest = add_guest(db, NOW - DAYS_60)
    with Session(engine) as other:
        other.scalar(select(Guest).where(Guest.guest_id == guest.guest_id).with_for_update())
        result = purge_expired(db, now=NOW)
        assert (result.guests, result.remaining) == (0, 1)
    assert purge_expired(db, now=NOW).guests == 1


def test_api_hides_expired_replay_before_the_job_runs(client, db):
    add_opponent(db)
    login(client)
    started = start(client)
    assert submit(client, db, started).status_code == 200
    items = f"{BASE}/games/volleyball/me/matches"
    replay = f"{items}/{started['match_id']}/replay"
    db.expire_all()
    match = db.get(Match, uuid.UUID(started["match_id"]))

    match.started_at = utcnow() - DAYS_60 + timedelta(minutes=5)
    db.commit()
    assert client.get(items).json()["items"][0]["replay_available"] is True
    assert client.get(replay).status_code == 200

    match.started_at = utcnow() - DAYS_60
    db.commit()
    item = client.get(items).json()["items"][0]
    assert item["replay_available"] is False and item["record"]["won"] is True
    assert client.get(replay).status_code == 404


def test_deleted_guest_cookie_starts_as_new_guest(client, db):
    add_opponent(db)
    start(client)
    old = db.scalar(select(Guest.guest_id))
    assert run_daily(db, now=utcnow() + timedelta(days=61))["guests"] == 1
    assert client.get(f"{BASE}/guests/me").json() == {"match_count": 0}
    start(client)
    db.expire_all()
    assert db.scalar(select(Guest.guest_id)) != old
