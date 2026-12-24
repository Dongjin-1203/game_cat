"""학습용 익명 사본: 랠리 재현, 식별 값 0건, 원본 삭제와의 순서, 묶음 기준, 재연결 시험(합성 데이터만)."""

from __future__ import annotations

import itertools
import random
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache

import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session
from volley_core import bot
from volley_core import constants as core
from volley_core.core import init, is_terminal, step
from volley_core.replay import make_replay
from volley_core.verify import ReplaySummary, simulate

from game_cat_api import storage, training_copy
from game_cat_api.config import get_settings
from game_cat_api.models import (
    Guest,
    Match,
    TrainingPendingPlayer,
    TrainingPendingRally,
    TrainingPendingSalt,
    TrainingRally,
    User,
)
from tests.support import add_opponent

OCTOBER = datetime(2026, 10, 5, 3, tzinfo=UTC)
# 10월 경기의 원본이 모두 60일을 넘긴 시각과 4분기 원본이 모두 넘긴 시각
OCTOBER_DONE = datetime(2026, 12, 31, tzinfo=UTC)
QUARTER_DONE = datetime(2027, 3, 2, tzinfo=UTC)
RALLY_COLUMNS = {
    "sample_id",
    "game_id",
    "rules_version",
    "opponent_id",
    "server",
    "serve_vx",
    "inputs",
    "winner",
    "fault",
}


@dataclass(frozen=True)
class Game:
    seed: int
    inputs: bytes
    summary: ReplaySummary


@lru_cache(maxsize=128)
def play(number: int) -> Game:
    """합성 경기 하나. 규칙 봇끼리 두되 왼쪽은 경기마다 다른 비율로 아무 키나 누른다."""
    rng = random.Random(number)
    seed, noise = rng.randrange(2**31), rng.uniform(0.01, 0.06)
    state, frames, held, left = init(seed), bytearray(), 0, 0
    while not is_terminal(state):
        if left <= 0 and rng.random() < noise:
            held, left = rng.randrange(16), rng.randrange(4, 24)
        p1 = held if left > 0 else bot.bot_input(state, 0, bot.BOT_WEAK)
        p2 = bot.bot_input(state, 1, bot.BOT_WEAK)
        left -= 1
        frames.append(p1 | p2 << 4)
        step(state, p1, p2)
    return Game(seed, bytes(frames), simulate(seed, bytes(frames)))


@pytest.fixture
def opponent(db):
    return add_opponent(db)


@pytest.fixture(autouse=True)
def replay_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "replay_dir", str(tmp_path / "replays"))
    return tmp_path / "replays"


def add_guests(db, count: int) -> list[Guest]:
    guests = [
        Guest(guest_id=uuid.uuid4(), token_hash=uuid.uuid4().hex, created_at=OCTOBER)
        for _ in range(count)
    ]
    db.add_all(guests)
    db.commit()
    return guests


def add_match(
    db, opponent, game: Game, *, owner: dict, started_at=OCTOBER, inputs: bytes | None = None
) -> Match:
    """검증을 통과해 저장된 경기 행과 원본 파일. 칸은 결과 저장(routers/matches.py)이 쓰는 것과 같다."""
    summary = game.summary if inputs is None else simulate(game.seed, inputs)
    inputs = game.inputs if inputs is None else inputs
    points = [r for r in summary.rallies if r.end_tick is not None]
    match = Match(
        match_id=uuid.uuid4(),
        game_id="volleyball",
        deployment_id=opponent.deployment_id,
        **owner,
        status="completed" if summary.completed else "forfeit",
        seed=game.seed,
        rules_version=core.RULES_VERSION,
        started_at=started_at,
        submit_deadline=started_at + timedelta(hours=24),
        submitted_at=started_at + timedelta(minutes=5),
        result="win" if summary.winner == 0 else "loss",
        user_score=summary.score[0],
        ai_score=summary.score[1],
        rally_results="".join("1" if r.winner == 0 else "0" for r in points),
        point_frames=[r.end_tick for r in points],
        frames=summary.total_ticks,
        survived_ticks=summary.total_ticks,
        user_side="left",
        replay_version=2,
        request_sha256="0" * 64,
        result_response={"duration_ms": summary.total_ticks},
    )
    match.replay_key = storage.replay_key(match.game_id, started_at, match.match_id)
    document = make_replay(game.seed, inputs)
    storage.save(match.replay_key, {**document, "opponent": {"opponent_id": opponent.opponent_id}})
    db.add(match)
    db.commit()
    return match


def remove_file(match: Match) -> None:
    storage._path(match.replay_key).unlink()


def take(db, match: Match) -> None:
    """정리 작업이 하는 순서: 사본 함수에 원본 삭제를 넘기고, 키를 비우고, 커밋한다."""
    training_copy.take(match, lambda: remove_file(match))
    match.replay_key = None
    db.commit()


def count(db, model) -> int:
    return db.scalar(select(func.count()).select_from(model))


def add_pending(db, matches: int, players: int, month: date, opponent_id="volley-hard") -> None:
    """경기마다 랠리 하나인 대기 묶음. 플레이어 해시는 달이 달라도 같은 사람이면 같다."""
    group = {"game_id": "volleyball", "rules_version": 3, "opponent_id": opponent_id}
    for i in range(matches):
        db.add(
            TrainingPendingRally(
                sample_id=uuid.uuid4(),
                **group,
                month=month,
                server="user",
                serve_vx=i,
                inputs=b"\x00",
                winner="ai",
                fault=False,
            )
        )
    for i, n in Counter(i % players for i in range(matches)).items():
        db.add(TrainingPendingPlayer(**group, month=month, player_hash=f"p{i}", match_count=n))
    db.commit()


# --- 랠리 꺼내기 ----------------------------------------------------------------------------


def test_each_rally_replays_alone_without_seed_score_or_order():
    game = play(1)
    rallies = training_copy.split_rallies(game.seed, game.inputs)
    assert len(rallies) == len(game.summary.rallies)
    for rally, original in zip(rallies, game.summary.rallies, strict=True):
        state = init(0)
        state.phase, state.timer = core.PHASE_PLAYING, 0
        state.server = training_copy.SIDES.index(rally["server"])
        state.ball.x, state.ball.vx = core.START_X[state.server], rally["serve_vx"]
        events = [step(state, b & 0xF, b >> 4) for b in rally["inputs"]]
        assert [bool(e & core.EV_SCORE) for e in events] == [False] * (len(events) - 1) + [True]
        assert training_copy.SIDES[state.server] == rally["winner"]
        assert rally["winner"] == training_copy.SIDES[original.winner]
        assert rally["fault"] == bool(events[-1] & core.EV_FAULT) == original.fault


def test_rally_without_a_point_is_dropped():
    game = play(1)
    second = game.summary.rallies[1]
    cut = game.inputs[: second.end_tick - 1]
    assert len(simulate(game.seed, cut).rallies) == 2
    assert len(training_copy.split_rallies(game.seed, cut)) == 1


# --- 원본 삭제와 함께 만들기 -----------------------------------------------------------------


def test_only_the_approved_columns_exist(engine):
    tables = inspect(engine)
    names = {
        t: {c["name"] for c in tables.get_columns(t)}
        for t in (
            "training_rallies",
            "training_pending_rallies",
            "training_pending_players",
            "training_pending_salts",
        )
    }
    assert names["training_rallies"] == RALLY_COLUMNS | {"period"}
    assert names["training_pending_rallies"] == RALLY_COLUMNS | {"month"}
    assert names["training_pending_players"] == {
        "game_id",
        "rules_version",
        "opponent_id",
        "month",
        "player_hash",
        "match_count",
    }
    assert names["training_pending_salts"] == {
        "game_id",
        "rules_version",
        "opponent_id",
        "quarter",
        "salt",
    }
    for table in names:
        assert tables.get_foreign_keys(table) == []


def test_take_removes_original_and_leaves_no_identifying_value(db, opponent, monkeypatch, caplog):
    monkeypatch.setattr(training_copy, "MIN_MATCHES", 2)
    monkeypatch.setattr(training_copy, "MIN_PLAYERS", 2)
    monkeypatch.setattr(training_copy, "MAX_PLAYER_PERCENT", 50)
    caplog.set_level("INFO", logger="game_cat_api")
    user = User(
        user_id=uuid.uuid4(),
        google_sub="synthetic-sub-45",
        email_hmac="synthetic-hmac-45",
        nickname="합성고양이",
        nickname_key="합성고양이",
        terms_accepted_at=OCTOBER,
    )
    db.add(user)
    [guest] = add_guests(db, 1)
    matches = [
        add_match(db, opponent, play(1), owner={"user_id": user.user_id}),
        add_match(db, opponent, play(2), owner={"guest_id": guest.guest_id}),
    ]
    files = [storage._path(m.replay_key) for m in matches]
    kept = [(m.user_score, m.ai_score, m.result, m.survived_ticks) for m in matches]
    secret = [
        str(v)
        for m in matches
        for v in (m.match_id, m.match_id.hex, m.seed, m.deployment_id, m.started_at.isoformat())
    ]
    secret += [str(user.user_id), str(guest.guest_id), guest.token_hash]
    secret += [user.google_sub, user.email_hmac, user.nickname]

    for match in matches:
        take(db, match)
    assert not any(f.exists() for f in files)
    # 달이 끝나기 전에 한 번 돌려 대기 행으로 둔다.
    training_copy.settle(db, now=OCTOBER)
    pending = db.execute(text("SELECT t::text FROM training_pending_rallies t")).scalars().all()
    players = db.execute(text("SELECT t::text FROM training_pending_players t")).scalars().all()
    result = training_copy.settle(db, now=OCTOBER_DONE)
    copies = db.execute(text("SELECT t::text FROM training_rallies t")).scalars().all()

    expected = sum(len(play(n).summary.rallies) for n in (1, 2))
    assert len(pending) == len(copies) == result.published == expected
    assert len(players) == 2
    leaked = [v for v in secret for row in (*pending, *players, *copies, caplog.text) if v in row]
    assert leaked == []
    assert set(db.scalars(select(TrainingRally.period))) == {"2026-10"}
    assert count(db, TrainingPendingRally) == count(db, TrainingPendingPlayer) == 0

    # 경기 행: 전적·Elo에 쓰는 값은 그대로, 랠리와 맞춰 볼 수 있는 값은 비거나 1분 단위다.
    for match, values in zip(matches, kept, strict=True):
        db.refresh(match)
        assert (match.user_score, match.ai_score, match.result, match.survived_ticks) == values
        assert match.seed is match.point_frames is match.rally_results is None
        assert match.result_response is match.request_sha256 is None
        assert match.frames % 3600 == 0


def test_unfinished_match_length_is_blurred(db, opponent):
    [guest] = add_guests(db, 1)
    match = add_match(
        db, opponent, play(1), owner={"guest_id": guest.guest_id}, inputs=play(1).inputs[:2000]
    )
    take(db, match)
    assert (match.frames, match.survived_ticks) == (3600, 3600)


def test_failed_delete_changes_nothing_and_retry_makes_one_copy(db, opponent):
    [guest] = add_guests(db, 1)
    match = add_match(db, opponent, play(1), owner={"guest_id": guest.guest_id})

    def fail():
        raise storage.StorageError("synthetic")

    with pytest.raises(storage.StorageError):
        training_copy.take(match, fail)
    db.commit()
    db.refresh(match)
    assert match.seed == play(1).seed and match.point_frames
    assert count(db, TrainingPendingRally) == 0

    take(db, match)
    # 다시 불러도 원본이 없으므로 더 생기지 않는다.
    training_copy.take(match, lambda: None)
    training_copy.settle(db, now=OCTOBER)
    assert count(db, TrainingPendingRally) == len(play(1).summary.rallies)
    assert db.scalars(select(TrainingPendingPlayer.match_count)).all() == [1]
    # settle을 다시 불러도 같은 랠리를 두 번 넣지 않는다.
    assert training_copy.settle(db, now=OCTOBER).waiting == len(play(1).summary.rallies)


@pytest.mark.parametrize("problem", ["corrupt", "missing", "old_rules", "no_owner"])
def test_copy_problem_never_blocks_the_delete(db, opponent, problem):
    [guest] = add_guests(db, 1)
    owner = {} if problem == "no_owner" else {"guest_id": guest.guest_id}
    match = add_match(db, opponent, play(1), owner=owner)
    path = storage._path(match.replay_key)
    if problem == "corrupt":
        path.write_bytes(b"not gzip")
    elif problem == "missing":
        path.unlink()
    elif problem == "old_rules":
        document = storage.load(match.replay_key)
        storage.save(match.replay_key, {**document, "rules_version": core.RULES_VERSION - 1})
    deleted = []
    training_copy.take(match, lambda: deleted.append(True))
    training_copy.settle(db, now=OCTOBER)
    assert deleted == [True]
    assert match.seed is None
    assert count(db, TrainingPendingRally) == count(db, TrainingPendingPlayer) == 0


# --- 묶음 내보내기 ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("matches", "players", "published"), [(50, 10, 50), (49, 10, 0), (50, 9, 0)]
)
def test_minimum_bundle(db, matches, players, published):
    add_pending(db, matches, players, date(2026, 10, 1))
    result = training_copy.settle(db, now=OCTOBER_DONE)
    assert (result.published, result.waiting) == (published, matches - published)
    assert count(db, TrainingRally) == published


@pytest.mark.parametrize(("top", "published"), [(10, 50), (11, 0)])
def test_one_player_cannot_exceed_a_fifth_of_a_bundle(db, top, published):
    """50판 중 10판(20%)까지는 내보내고 11판이면 기다린다. 나머지 사람은 고르게 나눈다."""
    add_pending(db, 50, 10, date(2026, 10, 1))
    rows = db.scalars(
        select(TrainingPendingPlayer).order_by(TrainingPendingPlayer.player_hash)
    ).all()
    for i, row in enumerate(rows):
        others = 50 - top
        row.match_count = top if i == 0 else others // 9 + (i <= others % 9)
    db.commit()
    assert sum(r.match_count for r in rows) == 50
    result = training_copy.settle(db, now=OCTOBER_DONE)
    assert (result.published, result.waiting) == (published, 50 - published)


@pytest.mark.parametrize(("november", "published"), [(4, 60), (5, 0)])
def test_one_players_share_is_checked_again_for_the_quarter(db, november, published):
    """10월에 p0이 40판 중 8판. 11월 20판 중 4판이면 합쳐 20%라 나가고, 5판이면 넘어서 버린다."""
    add_pending(db, 40, 10, date(2026, 10, 1))
    add_pending(db, 20, 10, date(2026, 11, 1))
    for month, first, total in ((10, 8, 40), (11, november, 20)):
        query = select(TrainingPendingPlayer).filter_by(month=date(2026, month, 1))
        for row in db.scalars(query):
            i, others = int(row.player_hash[1:]), total - first
            row.match_count = first if i == 0 else others // 9 + (i <= others % 9)
    db.commit()
    result = training_copy.settle(db, now=QUARTER_DONE)
    assert (result.published, result.discarded, result.waiting) == (published, 60 - published, 0)


def test_month_waits_until_every_original_is_gone(db):
    add_pending(db, 50, 10, date(2026, 10, 1))
    # 10월 31일 23:59에 시작한 경기의 원본은 12월 30일까지 남는다.
    before = datetime(2026, 12, 30, 23, 59, tzinfo=UTC)
    assert training_copy.settle(db, now=before).published == 0
    assert training_copy.settle(db, now=before + timedelta(minutes=1)).published == 50


def test_small_months_merge_into_the_quarter(db):
    add_pending(db, 30, 10, date(2026, 10, 1))
    add_pending(db, 20, 5, date(2026, 12, 1))
    # 상대가 다르면 합치지 않는다.
    add_pending(db, 49, 10, date(2026, 11, 1), opponent_id="volley-easy")
    waiting = training_copy.settle(db, now=QUARTER_DONE - timedelta(days=2))
    assert (waiting.published, waiting.discarded, waiting.waiting) == (0, 0, 99)
    result = training_copy.settle(db, now=QUARTER_DONE)
    assert (result.published, result.discarded, result.waiting) == (50, 49, 0)
    rows = db.execute(select(TrainingRally.period, TrainingRally.opponent_id).distinct()).all()
    assert rows == [("2026-Q4", "volley-hard")]
    assert count(db, TrainingPendingRally) == count(db, TrainingPendingPlayer) == 0


def test_same_people_in_two_months_count_once(db):
    add_pending(db, 30, 9, date(2026, 10, 1))
    add_pending(db, 30, 9, date(2026, 11, 1))
    result = training_copy.settle(db, now=QUARTER_DONE)
    assert (result.published, result.discarded) == (0, 60)


def test_salt_is_random_per_bundle_and_deleted_with_it(db, opponent, caplog):
    caplog.set_level("DEBUG", logger="game_cat_api")
    [guest] = add_guests(db, 1)
    owner = {"guest_id": guest.guest_id}
    january = datetime(2027, 1, 5, tzinfo=UTC)
    # 같은 사람: 10월 두 판과 11월 한 판은 같은 분기, 1월 한 판은 다음 분기
    for started in (OCTOBER, OCTOBER, datetime(2026, 11, 5, tzinfo=UTC), january):
        take(db, add_match(db, opponent, play(1), owner=owner, started_at=started))
        training_copy.settle(db, now=OCTOBER)
    rows = db.scalars(select(TrainingPendingPlayer).order_by(TrainingPendingPlayer.month)).all()
    assert [r.match_count for r in rows] == [2, 1, 1]
    october, november, next_quarter = (r.player_hash for r in rows)
    assert october == november != next_quarter
    salts = db.scalars(select(TrainingPendingSalt).order_by(TrainingPendingSalt.quarter)).all()
    assert [len(s.salt) for s in salts] == [32, 32]
    assert salts[0].salt != salts[1].salt
    values = [s.salt.hex() for s in salts] + [october, next_quarter]

    training_copy.settle(db, now=QUARTER_DONE)
    assert db.scalars(select(TrainingPendingSalt.quarter)).all() == [date(2027, 1, 1)]
    assert db.scalars(select(TrainingPendingPlayer.month)).all() == [date(2027, 1, 1)]
    training_copy.settle(db, now=datetime(2027, 5, 31, tzinfo=UTC))
    assert count(db, TrainingPendingSalt) == count(db, TrainingPendingPlayer) == 0
    assert not any(v in caplog.text for v in values)


@pytest.mark.parametrize("quarter_start", [date(2026, m, 1) for m in (1, 4, 7, 10)])
def test_pending_rallies_wait_at_most_three_months(db, opponent, quarter_start):
    """분기 첫날 경기가 가장 오래 기다린다. 기준에 못 미치면 석 달 안에 모두 버린다."""
    [guest] = add_guests(db, 1)
    started = datetime(quarter_start.year, quarter_start.month, 1, tzinfo=UTC)
    take(
        db,
        add_match(db, opponent, play(1), owner={"guest_id": guest.guest_id}, started_at=started),
    )
    staged_at = started + training_copy.ORIGINAL_RETENTION
    limit = staged_at + timedelta(days=92)
    assert training_copy.settle(db, now=staged_at).waiting > 0
    assert training_copy.settle(db, now=limit).discarded > 0
    for model in (TrainingPendingRally, TrainingPendingPlayer, TrainingPendingSalt, TrainingRally):
        assert count(db, model) == 0


def hidden(db, table: str):
    """숨은 칸까지 저장 순서대로 읽는다."""
    return db.execute(text(f"SELECT xmin::text, t.* FROM {table} t ORDER BY ctid")).all()


def take_three(db, opponent) -> int:
    owners = add_guests(db, 3)
    for n, guest in enumerate(owners, start=1):
        take(db, add_match(db, opponent, play(n), owner={"guest_id": guest.guest_id}))
    return sum(len(play(n).summary.rallies) for n in (1, 2, 3))


def test_stopping_before_settle_leaves_nothing_to_link(db, engine, opponent):
    """`take`가 커밋된 뒤 작업이 죽은 경우. 대기 테이블에 아무것도 없고, 다음 실행도 정상이다."""
    take_three(db, opponent)
    with Session(engine) as other:
        for model in (TrainingPendingRally, TrainingPendingPlayer, TrainingPendingSalt):
            assert count(other, model) == 0
        # 죽은 실행이 모은 랠리는 사라지고 원본과 비운 값도 돌아오지 않는다.
        assert training_copy.settle(other, now=OCTOBER) == training_copy.SettleResult()
        assert all(m.seed is None for m in other.scalars(select(Match)))


def test_failed_settle_is_raised_and_keeps_waiting_rows(db, opponent, monkeypatch):
    rallies = take_three(db, opponent)
    training_copy.settle(db, now=OCTOBER)
    [guest] = add_guests(db, 1)
    take(db, add_match(db, opponent, play(4), owner={"guest_id": guest.guest_id}))

    def fail(*args):
        raise RuntimeError("synthetic")

    with monkeypatch.context() as patch, pytest.raises(RuntimeError):
        patch.setattr(training_copy, "_periods", fail)
        training_copy.settle(db, now=OCTOBER)
    db.rollback()
    assert count(db, TrainingPendingRally) == rallies
    assert count(db, TrainingPendingPlayer) == 3


def test_hidden_transaction_number_and_order_do_not_point_to_the_match(db, opponent):
    """PostgreSQL의 숨은 칸(xmin)과 저장 순서(ctid). 새로 들어온 행도 기존 대기 행과 구별되지 않는다."""
    rallies = take_three(db, opponent)
    training_copy.settle(db, now=OCTOBER)
    first = hidden(db, "training_pending_rallies")
    assert len(first) == rallies

    # 다음 날 한 경기가 더 들어온다. 부른 쪽이 커밋하지 않아도 트랜잭션은 나뉜다.
    [guest] = add_guests(db, 1)
    last = add_match(db, opponent, play(4), owner={"guest_id": guest.guest_id})
    training_copy.take(last, lambda: remove_file(last))
    training_copy.settle(db, now=OCTOBER)
    match_xmin = set(db.execute(text("SELECT xmin::text FROM matches")).scalars())
    second = hidden(db, "training_pending_rallies")
    players = hidden(db, "training_pending_players")
    assert len({r.xmin for r in second} | {r.xmin for r in players}) == 1
    assert not {r.xmin for r in second} & match_xmin
    assert not {r.sample_id for r in second} & {r.sample_id for r in first}

    new = Counter(r["inputs"] for r in training_copy.split_rallies(play(4).seed, play(4).inputs))
    places = [i for i, r in enumerate(second) if bytes(r.inputs) in new]
    assert len(second) == rallies + new.total()
    assert places != list(range(rallies, len(second)))
    old = [bytes(r.inputs) for r in second if bytes(r.inputs) not in new]
    assert old != [bytes(r.inputs) for r in first if bytes(r.inputs) not in new]


# --- 재연결 시험 -----------------------------------------------------------------------------


def _pick_with_length(rng, pools: list[list[int]], wants: list[int], length, target: int):
    """승자별 개수와 길이 합이 맞는 랠리 조합을 바꿔 끼우며 찾는다. 찾으면 조합, 아니면 None."""
    picks = [rng.sample(pool, want) for pool, want in zip(pools, wants, strict=True)]
    total = sum(length[i] for pick in picks for i in pick)
    sides = [s for s in (0, 1) if picks[s] and len(pools[s]) > len(picks[s])]
    for _ in range(20_000):
        if total == target:
            return [i for pick in picks for i in pick]
        side = rng.choice(sides)
        slot, new = rng.randrange(len(picks[side])), rng.choice(pools[side])
        if new in picks[side]:
            continue
        changed = total - length[picks[side][slot]] + length[new]
        if abs(changed - target) <= abs(total - target) or rng.random() < 0.02:
            picks[side][slot], total = new, changed
    return None


def test_relinking_attack_is_at_chance_level(db, opponent, record_property):
    """최소 묶음(50판, 10명)에서 랠리 사본을 원래 경기로 되돌려 본다.

    - 대조: 득점 시점을 아는 공격. 비우지 않았다면 얼마나 맞히는지, 공격 코드가 실제로 도는지 본다.
    - 시험: 사본을 만든 뒤 경기 행에 남은 값(점수, 정확한 버틴 시간)으로 하는 공격.

    이 시험만으로 익명이라고 볼 수 없다. AI 쪽이 점수를 보지 않는 규칙 봇이고, 실제 모델의 입력과
    서브 속도로 시드를 되찾는 공격(#73 검수 F01)은 넣지 않았다. 고칠 방법이 정해지면 함께 넣는다.
    """
    owners = itertools.cycle(add_guests(db, training_copy.MIN_PLAYERS))
    games = [play(n) for n in range(1, training_copy.MIN_MATCHES + 1)]
    matches = [add_match(db, opponent, g, owner={"guest_id": next(owners).guest_id}) for g in games]
    # 공격자가 원본 삭제 전에 본 득점 시점. 길이 = 득점 간격 - 서브 대기
    known = defaultdict(list)
    # 정답표는 시험만 안다(입력이 같은 경기). 드물게 같은 입력이 두 경기에 있으면 둘 다 정답이다.
    truth = defaultdict(set)
    for number, match in enumerate(matches):
        previous = 0
        for end, won in zip(match.point_frames, match.rally_results, strict=True):
            ticks = end - previous - core.POINT_PAUSE_FRAMES
            known[(ticks, "user" if won == "1" else "ai")].append(number)
            truth[games[number].inputs[end - ticks : end]].add(number)
            previous = end
    for match in matches:
        take(db, match)
    assert training_copy.settle(db, now=OCTOBER_DONE).waiting == 0

    copies = db.scalars(select(TrainingRally)).all()
    answer = [truth[bytes(c.inputs)] for c in copies]
    assert all(answer)
    length = [len(c.inputs) for c in copies]
    pools = [[i for i, c in enumerate(copies) if c.winner == side] for side in ("user", "ai")]

    rng = random.Random(45)
    control = sum(
        rng.choice(known[(length[i], c.winner)]) in answer[i] for i, c in enumerate(copies)
    ) / len(copies)

    db.expire_all()
    assert all(m.point_frames is None and m.seed is None for m in matches)
    hits = guesses = found = 0
    chance = 0.0
    for number, match in enumerate(matches):
        wants = [match.user_score, match.ai_score]
        target = match.survived_ticks - core.POINT_PAUSE_FRAMES * sum(wants)
        picked = _pick_with_length(rng, pools, wants, length, target)
        if picked is None:
            continue
        found += 1
        guesses += len(picked)
        hits += sum(number in answer[i] for i in picked)
        for pool, want in zip(pools, wants, strict=True):
            if pool:
                chance += want * sum(number in answer[i] for i in pool) / len(pool)
    hit_rate, chance_rate = hits / guesses, chance / guesses
    summary = (
        f"rallies={len(copies)} control={control:.3f} "
        f"attack={hit_rate:.3f} chance={chance_rate:.3f} found={found}/{len(matches)}"
    )
    record_property("relink", summary)
    print(summary)
    assert control > 0.5
    # 조건에 맞는 조합은 늘 나오지만 대부분 다른 경기의 랠리다.
    assert found >= 0.9 * len(matches)
    assert hit_rate < chance_rate + 0.03
