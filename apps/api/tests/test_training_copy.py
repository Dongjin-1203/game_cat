"""학습용 익명 사본: 랠리 재현, 식별 값 0건, 원본 삭제와의 순서, 묶음 기준, 재연결 시험(합성 데이터만)."""

from __future__ import annotations

import itertools
import random
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import pytest
from pydantic import ValidationError
from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session
from volley_core import bot
from volley_core import constants as core
from volley_core.core import init, is_terminal, step
from volley_core.replay import make_replay
from volley_core.verify import ReplaySummary, simulate

from game_cat_api import storage, training_copy
from game_cat_api.config import Settings, get_settings
from game_cat_api.jobs import run_daily
from game_cat_api.models import (
    AiModel,
    Guest,
    Match,
    TrainingRally,
    User,
)
from game_cat_api.opponents_import import register
from tests.support import add_opponent
from tests.test_opponents_import import WEIGHTS, entry

OCTOBER = datetime(2026, 10, 5, 3, tzinfo=UTC)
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
    """등록 때 점수를 보지 않는 것이 확인된 상대."""
    return add_opponent(db, score_blind=True)


@pytest.fixture(autouse=True)
def replay_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "replay_dir", str(tmp_path / "replays"))
    return tmp_path / "replays"


@pytest.fixture(autouse=True)
def copy_enabled(monkeypatch):
    """기본값은 끔이다. 켰을 때의 보호 장치를 보려고 이 파일에서는 켠다."""
    monkeypatch.setattr(get_settings(), "training_copy_enabled", True)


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


def collect(counts: list[int], period="2026-10", opponent_id="volley-hard") -> training_copy._Taken:
    """이번 실행에서 모은 것. 플레이어마다 `counts`판이고 경기마다 랠리 하나다."""
    group = ("volleyball", 3, opponent_id, period)
    rally = {"server": "user", "inputs": b"\x00", "winner": "ai", "fault": False}
    return training_copy._Taken(
        [(group, {**rally, "serve_vx": i}) for i in range(sum(counts))],
        Counter({(group, uuid.uuid4()): n for n in counts}),
    )


def settle(db, *parts: training_copy._Taken) -> training_copy.SettleResult:
    """한 번 실행: 모은 것을 세션에 두고 settle을 부른다."""
    taken = training_copy._Taken()
    for part in parts:
        taken.rallies += part.rallies
        taken.matches += part.matches
    db.info[training_copy._TAKEN] = taken
    return training_copy.settle(db)


def allow_any_bundle(monkeypatch) -> None:
    """묶음 기준을 끈다. 기준이 아니라 다른 것을 보는 시험에서만 쓴다."""
    monkeypatch.setattr(training_copy, "MIN_MATCHES", 1)
    monkeypatch.setattr(training_copy, "MIN_PLAYERS", 1)
    monkeypatch.setattr(training_copy, "MAX_PLAYER_PERCENT", 100)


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
    """사본 테이블 하나뿐이다. 기다리는 랠리, 플레이어 해시, 솔트를 두는 곳은 없다."""
    tables = inspect(engine)
    training = [t for t in tables.get_table_names() if t.startswith("training")]
    assert training == ["training_rallies"]
    columns = {c["name"] for c in tables.get_columns("training_rallies")}
    assert columns == RALLY_COLUMNS | {"period"}
    assert tables.get_foreign_keys("training_rallies") == []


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
    result = training_copy.settle(db)
    copies = db.execute(text("SELECT t::text FROM training_rallies t")).scalars().all()

    expected = sum(len(play(n).summary.rallies) for n in (1, 2))
    assert len(copies) == result.published == expected
    leaked = [v for v in secret for row in (*copies, caplog.text) if v in row]
    assert leaked == []
    assert set(db.scalars(select(TrainingRally.period))) == {"2026-10"}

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


def test_failed_delete_changes_nothing_and_retry_makes_one_copy(db, opponent, monkeypatch):
    allow_any_bundle(monkeypatch)
    [guest] = add_guests(db, 1)
    match = add_match(db, opponent, play(1), owner={"guest_id": guest.guest_id})

    def fail():
        raise storage.StorageError("synthetic")

    with pytest.raises(storage.StorageError):
        training_copy.take(match, fail)
    db.commit()
    db.refresh(match)
    assert match.seed == play(1).seed and match.point_frames
    assert training_copy.settle(db) == training_copy.SettleResult()

    take(db, match)
    # 다시 불러도 원본이 없으므로 더 생기지 않는다.
    training_copy.take(match, lambda: None)
    # settle을 다시 불러도 같은 랠리를 두 번 넣지 않는다.
    assert training_copy.settle(db).published == len(play(1).summary.rallies)
    assert training_copy.settle(db) == training_copy.SettleResult()
    assert count(db, TrainingRally) == len(play(1).summary.rallies)


@pytest.mark.parametrize("problem", ["corrupt", "missing", "old_rules", "no_owner"])
def test_copy_problem_never_blocks_the_delete(db, opponent, problem, monkeypatch):
    allow_any_bundle(monkeypatch)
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
    assert training_copy.settle(db) == training_copy.SettleResult()
    assert deleted == [True]
    assert match.seed is None
    assert count(db, TrainingRally) == 0


# --- 끄고 켜기 --------------------------------------------------------------------------------


@pytest.mark.parametrize("enabled", [False, True])
def test_disabled_copy_writes_nothing_even_for_a_full_bundle(
    db, engine, tmp_path, monkeypatch, enabled
):
    """점수를 보지 않는 가중치를 실제 등록 명령으로 넣고, 기준을 채운 50판의 60일 정리를 돌린다.

    켜면 나가는 묶음이 끄면 사본도 조각도 0건이다. 원본과 시드는 어느 쪽이든 지워진다.
    """
    (tmp_path / "volley-synthetic.bin").write_bytes(WEIGHTS)
    register(db, {"models": [entry()]}, tmp_path)
    db.commit()
    model = db.scalars(select(AiModel)).one()
    assert model.model["score_blind"] is True
    guests = add_guests(db, 10)
    for i in range(50):
        add_match(db, model, play(i % 5 + 1), owner={"guest_id": guests[i % 10].guest_id})
    paths = [storage._path(key) for key in db.scalars(select(Match.replay_key))]
    monkeypatch.setattr(get_settings(), "training_copy_enabled", enabled)
    split = []
    real = training_copy.split_rallies
    monkeypatch.setattr(
        training_copy, "split_rallies", lambda *args: split.append(1) or real(*args)
    )

    run_daily(db, now=OCTOBER + timedelta(days=60))

    assert len(split) == (50 if enabled else 0)
    assert training_copy._TAKEN not in db.info
    with Session(engine) as other:
        assert (count(other, TrainingRally) > 0) is enabled
    assert not any(p.exists() for p in paths)


def test_disabled_take_and_settle_keep_no_pieces(db, opponent, monkeypatch):
    """끈 채로 부르면 메모리에도 모으지 않는다. 켜고 모은 뒤에 꺼도 쓰지 않는다."""
    allow_any_bundle(monkeypatch)
    first, second = add_guests(db, 2)
    settings = get_settings()
    monkeypatch.setattr(settings, "training_copy_enabled", False)
    match = add_match(db, opponent, play(1), owner={"guest_id": first.guest_id})
    take(db, match)
    assert training_copy._TAKEN not in db.info
    assert match.seed is match.point_frames is match.rally_results is None

    monkeypatch.setattr(settings, "training_copy_enabled", True)
    take(db, add_match(db, opponent, play(2), owner={"guest_id": second.guest_id}))
    monkeypatch.setattr(settings, "training_copy_enabled", False)
    assert training_copy.settle(db).published == 0
    assert training_copy._TAKEN not in db.info
    assert count(db, TrainingRally) == 0


def test_copy_is_off_by_default(monkeypatch):
    monkeypatch.delenv("TRAINING_COPY_ENABLED", raising=False)
    assert Settings().training_copy_enabled is False


@pytest.mark.parametrize(
    ("value", "expected"), [("true", True), ("True", True), ("false", False), ("FALSE", False)]
)
def test_copy_setting_accepts_true_and_false(monkeypatch, value, expected):
    monkeypatch.setenv("TRAINING_COPY_ENABLED", value)
    assert Settings().training_copy_enabled is expected


@pytest.mark.parametrize("value", ["", "1", "0", "yes", "on", "t", "enabled", " true"])
def test_copy_setting_rejects_other_values(monkeypatch, value):
    monkeypatch.setenv("TRAINING_COPY_ENABLED", value)
    with pytest.raises(ValidationError):
        Settings()


# --- 끝까지 가지 않은 경기 빼기 ------------------------------------------------------------------


def after_first_rally(game: Game) -> bytes:
    """첫 득점 뒤 조금 더 하다가 그만둔 입력. 랠리 하나는 득점으로 끝나 있다."""
    return game.inputs[: game.summary.rallies[0].end_tick + 10]


def test_bundle_of_mostly_forfeits_is_not_published(db, opponent):
    """끝까지 5판과 포기 45판(10명, 한 사람 5판). 모두 세면 기준을 채우지만 끝까지 한 경기는 5판이다."""
    guests = add_guests(db, 10)
    for i in range(50):
        game = play(i % 5 + 1)
        inputs = None if i < 5 else after_first_rally(game)
        add_match(db, opponent, game, owner={"guest_id": guests[i % 10].guest_id}, inputs=inputs)
    statuses = Counter(db.scalars(select(Match.status)))
    assert statuses == {"completed": 5, "forfeit": 45}
    paths = [storage._path(key) for key in db.scalars(select(Match.replay_key))]
    run_daily(db, now=OCTOBER + timedelta(days=60))
    assert count(db, TrainingRally) == 0
    assert not any(p.exists() for p in paths)


def test_forfeited_match_is_neither_copied_nor_counted(db, opponent, monkeypatch):
    """포기 경기의 랠리는 득점으로 끝났어도 넣지 않는다(30분 상한 경기도 상태가 forfeit다)."""
    allow_any_bundle(monkeypatch)
    first, second = add_guests(db, 2)
    forfeit = add_match(
        db,
        opponent,
        play(1),
        owner={"guest_id": first.guest_id},
        inputs=after_first_rally(play(1)),
    )
    assert forfeit.status == "forfeit"
    assert len(training_copy.split_rallies(play(1).seed, after_first_rally(play(1)))) == 1
    path = storage._path(forfeit.replay_key)
    take(db, forfeit)
    assert not path.exists() and forfeit.seed is None
    take(db, add_match(db, opponent, play(2), owner={"guest_id": second.guest_id}))
    taken = db.info[training_copy._TAKEN]
    assert [(player, n) for (_, player), n in taken.matches.items()] == [(second.guest_id, 1)]
    training_copy.settle(db)
    copies = Counter(bytes(i) for i in db.scalars(select(TrainingRally.inputs)))
    expected = training_copy.split_rallies(play(2).seed, play(2).inputs)
    assert copies == Counter(r["inputs"] for r in expected)


# --- 점수를 보는 AI의 경기 빼기 ----------------------------------------------------------------


@pytest.mark.parametrize("mark", [None, False, "true", 1])
def test_match_of_an_unmarked_deployment_is_not_copied(db, opponent, mark, monkeypatch):
    """표시가 없거나 정확히 true가 아니면 사본을 만들지 않는다. 원본은 그대로 지운다."""
    allow_any_bundle(monkeypatch)
    opponent.model = {k: v for k, v in opponent.model.items() if k != "score_blind"} | (
        {} if mark is None else {"score_blind": mark}
    )
    [guest] = add_guests(db, 1)
    match = add_match(db, opponent, play(1), owner={"guest_id": guest.guest_id})
    path = storage._path(match.replay_key)
    take(db, match)
    assert training_copy.settle(db) == training_copy.SettleResult()
    assert count(db, TrainingRally) == 0
    assert not path.exists() and match.seed is None


def test_old_weights_match_is_excluded_after_the_opponent_is_replaced(db, monkeypatch):
    """같은 상대라도 옛 가중치 배포의 경기는 빼고, 묶음 기준을 셀 때도 넣지 않는다."""
    allow_any_bundle(monkeypatch)
    old = add_opponent(db)
    old.retired_at = OCTOBER
    db.commit()
    new = add_opponent(db, score_blind=True)
    assert old.opponent_id == new.opponent_id
    first, second = add_guests(db, 2)
    take(db, add_match(db, old, play(1), owner={"guest_id": first.guest_id}))
    take(db, add_match(db, new, play(2), owner={"guest_id": second.guest_id}))
    taken = db.info[training_copy._TAKEN]
    assert [player for _, player in taken.matches] == [second.guest_id]
    training_copy.settle(db)
    copies = Counter(bytes(i) for i in db.scalars(select(TrainingRally.inputs)))
    expected = training_copy.split_rallies(play(2).seed, play(2).inputs)
    assert copies == Counter(r["inputs"] for r in expected)


# --- 묶음 내보내기 ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("counts", "published"), [([5] * 10, 50), ([5] * 9 + [4], 0), ([6] * 5 + [5] * 4, 0)]
)
def test_minimum_bundle(db, counts, published):
    """50판·10명은 넣고, 49판·10명과 50판·9명은 버린다."""
    result = settle(db, collect(counts))
    assert (result.published, result.discarded) == (published, sum(counts) - published)
    assert count(db, TrainingRally) == published


@pytest.mark.parametrize(("top", "published"), [(10, 50), (11, 0)])
def test_one_player_cannot_exceed_a_fifth_of_a_bundle(db, top, published):
    """50판 중 10판(20%)까지는 넣고 11판이면 버린다. 나머지 사람은 고르게 나눈다."""
    others = [(50 - top) // 9 + (i < (50 - top) % 9) for i in range(9)]
    result = settle(db, collect([top, *others]))
    assert (result.published, result.discarded) == (published, 50 - published)


def test_months_and_opponents_are_not_merged(db):
    small = [3] * 10
    result = settle(
        db,
        collect(small),
        collect(small, period="2026-11"),
        collect(small, opponent_id="volley-easy"),
        collect([5] * 10, opponent_id="volley-normal"),
    )
    assert (result.published, result.discarded) == (50, 90)
    rows = db.execute(select(TrainingRally.period, TrainingRally.opponent_id).distinct()).all()
    assert rows == [("2026-10", "volley-normal")]


def test_rallies_short_of_a_bundle_are_discarded_at_sixty_days(db, engine, opponent, caplog):
    """원본을 지우는 날(경기 시작 60일) 기준을 못 채운 조각은 그 실행에서 버린다.

    DB 어디에도, 세션에도 남지 않고, 다음 날 들어온 조각과 합쳐 세지도 않는다.
    """
    caplog.set_level("DEBUG", logger="game_cat_api")
    guests = add_guests(db, 3)
    for n, guest in enumerate(guests, start=1):
        take(db, add_match(db, opponent, play(n), owner={"guest_id": guest.guest_id}))
    rallies = sum(len(play(n).summary.rallies) for n in (1, 2, 3))
    assert training_copy.settle(db) == training_copy.SettleResult(published=0, discarded=rallies)
    assert training_copy._TAKEN not in db.info
    with Session(engine) as other:
        for table in inspect(engine).get_table_names():
            if table.startswith("training"):
                assert other.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0
    assert not any(str(g.guest_id) in caplog.text for g in guests)

    # 다음 실행: 이틀 치를 합치면 50판을 넘지만 하루 치로는 모자란다.
    assert settle(db, collect([3] * 10)).published == 0
    assert settle(db, collect([3] * 10)).published == 0
    assert count(db, TrainingRally) == 0


def test_stopping_before_settle_leaves_nothing_to_link(db, engine, opponent, monkeypatch):
    """`take`가 커밋된 뒤 작업이 죽은 경우. 사본 테이블에 아무것도 없고, 다음 실행도 정상이다."""
    allow_any_bundle(monkeypatch)
    [guest] = add_guests(db, 1)
    take(db, add_match(db, opponent, play(1), owner={"guest_id": guest.guest_id}))
    with Session(engine) as other:
        # 죽은 실행이 모은 랠리는 사라지고 원본과 비운 값도 돌아오지 않는다.
        assert training_copy.settle(other) == training_copy.SettleResult()
        assert count(other, TrainingRally) == 0
        assert all(m.seed is None for m in other.scalars(select(Match)))


def test_failed_settle_is_raised_and_writes_nothing(db, opponent, monkeypatch):
    allow_any_bundle(monkeypatch)
    [guest] = add_guests(db, 1)
    take(db, add_match(db, opponent, play(1), owner={"guest_id": guest.guest_id}))

    def fail(*args):
        raise RuntimeError("synthetic")

    with monkeypatch.context() as patch, pytest.raises(RuntimeError):
        patch.setattr(training_copy, "_publishable", fail)
        training_copy.settle(db)
    db.rollback()
    assert training_copy.settle(db) == training_copy.SettleResult()
    assert count(db, TrainingRally) == 0


def test_hidden_transaction_number_and_order_do_not_point_to_the_match(db, opponent, monkeypatch):
    """PostgreSQL의 숨은 칸(xmin)과 저장 순서(ctid)로 경기 행이나 원래 순서를 알 수 없다."""
    allow_any_bundle(monkeypatch)
    original = []
    for n, guest in enumerate(add_guests(db, 3), start=1):
        match = add_match(db, opponent, play(n), owner={"guest_id": guest.guest_id})
        # 부른 쪽이 커밋하지 않아도 트랜잭션은 나뉜다.
        training_copy.take(match, lambda m=match: remove_file(m))
        original += [r["inputs"] for r in training_copy.split_rallies(play(n).seed, play(n).inputs)]
    training_copy.settle(db)
    match_xmin = set(db.execute(text("SELECT xmin::text FROM matches")).scalars())
    rows = db.execute(text("SELECT xmin::text, inputs FROM training_rallies ORDER BY ctid")).all()
    assert len({r.xmin for r in rows}) == 1
    assert not {r.xmin for r in rows} & match_xmin
    stored = [bytes(r.inputs) for r in rows]
    assert Counter(stored) == Counter(original)
    assert stored != original


# --- 정리 작업과 함께 -------------------------------------------------------------------------


def test_daily_job_copies_at_sixty_days_and_not_before(db, opponent, monkeypatch):
    """정확히 60일 된 경기만 원본이 지워지고 사본이 된다. 1마이크로초 모자란 경기는 그대로다."""
    allow_any_bundle(monkeypatch)
    first, second = add_guests(db, 2)
    due = add_match(db, opponent, play(1), owner={"guest_id": first.guest_id})
    later = OCTOBER + timedelta(microseconds=1)
    young = add_match(db, opponent, play(2), owner={"guest_id": second.guest_id}, started_at=later)
    due_path, young_path = storage._path(due.replay_key), storage._path(young.replay_key)
    young_id = young.match_id
    run_daily(db, now=OCTOBER + timedelta(days=60))
    assert not due_path.exists() and young_path.exists()
    copies = Counter(bytes(i) for i in db.scalars(select(TrainingRally.inputs)))
    expected = training_copy.split_rallies(play(1).seed, play(1).inputs)
    assert copies == Counter(r["inputs"] for r in expected)
    db.expire_all()
    assert db.get(Match, young_id).seed == play(2).seed


def test_daily_job_discards_a_small_bundle_with_the_original(db, opponent):
    """기준을 못 채우면 60일에 원본과 조각이 함께 없어지고, 다음 실행에도 나타나지 않는다."""
    [guest] = add_guests(db, 1)
    match = add_match(db, opponent, play(1), owner={"guest_id": guest.guest_id})
    path = storage._path(match.replay_key)
    for day in (60, 61):
        run_daily(db, now=OCTOBER + timedelta(days=day))
        assert not path.exists()
        assert training_copy._TAKEN not in db.info
        assert count(db, TrainingRally) == 0


def test_daily_job_fails_when_settle_fails(db, opponent, monkeypatch):
    allow_any_bundle(monkeypatch)
    [guest] = add_guests(db, 1)
    add_match(db, opponent, play(1), owner={"guest_id": guest.guest_id})

    def fail(*args):
        raise RuntimeError("synthetic")

    monkeypatch.setattr(training_copy, "_publishable", fail)
    with pytest.raises(RuntimeError):
        run_daily(db, now=OCTOBER + timedelta(days=60))
    db.rollback()
    assert count(db, TrainingRally) == 0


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
    서브 속도로 시드를 되찾는 공격(#73 검수 F01)은 넣지 않았다. Security가 실제 모델로 한
    공격에서는 일부 경기가 이어졌다. 그래서 사본 만들기는 기본으로 꺼 둔다.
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
    assert training_copy.settle(db).discarded == 0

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
