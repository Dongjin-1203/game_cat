"""학습용 익명 사본 점검(#45 완료 조건): 식별 값 0건, 리더보드 대조 재연결, AI 학습 입력 충분성.

`test_training_copy.py`의 합성 경기와 도우미를 쓴다. 사본 만들기는 기본으로 꺼져 있어 여기서도 켜고 본다.
"""

from __future__ import annotations

import random
import re
import uuid
from collections import Counter, defaultdict
from pathlib import Path

import pytest
from sqlalchemy import select, text
from volley_core import OBS_SIZE, observe
from volley_core import constants as core
from volley_core.core import init, is_terminal, step

from game_cat_api import training_copy
from game_cat_api.config import get_settings
from game_cat_api.models import (
    AiModel,
    LoginSession,
    Match,
    RateLimit,
    TrainingRally,
    User,
    UserGameRating,
)
from game_cat_api.schemas import LeaderboardUser
from game_cat_api.services import ticks_to_ms
from tests.support import BASE, add_opponent
from tests.test_training_copy import (
    OCTOBER,
    RALLY_COLUMNS,
    _pick_with_length,
    add_guests,
    add_match,
    play,
    take,
)

# 관측(observe)에서 점수 두 칸의 위치. AI 코드 `ml/src/volley_ml/score_blind.py`의 SCORE_INPUTS와 같아야 한다.
SCORE_INPUTS = (16, 17)
# 학습 환경(`ml/src/volley_ml/env.py`)의 observation_space 범위
OBS_LOW, OBS_HIGH = -2.0, 2.0
# 리더보드 공격을 회원마다 되풀이하는 횟수
ATTEMPTS = 5
SCORE_BLIND_FILE = Path(__file__).resolve().parents[3] / "ml/src/volley_ml/score_blind.py"


@pytest.fixture
def opponent(db):
    return add_opponent(db, score_blind=True)


@pytest.fixture(autouse=True)
def replay_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "replay_dir", str(tmp_path / "replays"))


@pytest.fixture(autouse=True)
def copy_enabled(monkeypatch):
    monkeypatch.setattr(get_settings(), "training_copy_enabled", True)


def small_bundle(monkeypatch, matches: int, players: int) -> None:
    monkeypatch.setattr(training_copy, "MIN_MATCHES", matches)
    monkeypatch.setattr(training_copy, "MIN_PLAYERS", players)
    monkeypatch.setattr(training_copy, "MAX_PLAYER_PERCENT", -(-100 // players))


def add_member(db, number: int) -> User:
    user = User(
        user_id=uuid.uuid4(),
        google_sub=f"synthetic-sub-audit-{number}",
        email_hmac=f"synthetic-email-hmac-audit-{number:04d}",
        nickname=f"합성닉네임{number:02d}",
        nickname_key=f"합성닉네임{number:02d}",
        terms_accepted_at=OCTOBER,
    )
    db.add(user)
    db.commit()
    return user


def copy_texts(db) -> list[str]:
    return list(db.execute(text("SELECT t::text FROM training_rallies t")).scalars())


# --- 1. 식별 값 0건 ---------------------------------------------------------------------------


def test_copy_holds_no_identifying_value_from_any_table(db, opponent, monkeypatch, caplog):
    """회원·게스트 ID, 닉네임, 이메일 HMAC, 구글 sub, 세션·게스트 토큰 해시, IP, 경기 번호·시드·시각.

    DB에 있는 식별 값을 모두 모아 사본 행 전체(텍스트)와 로그에 하나도 없는지 본다.
    """
    small_bundle(monkeypatch, 2, 2)
    caplog.set_level("INFO", logger="game_cat_api")
    user = add_member(db, 1)
    [guest] = add_guests(db, 1)
    session_hash = uuid.uuid4().hex + uuid.uuid4().hex
    synthetic_ip = "203.0.113.45"  # 문서용 주소 범위(RFC 5737)
    db.add(
        LoginSession(
            token_hash=session_hash,
            user_id=user.user_id,
            claim_guest_id=guest.guest_id,
            created_at=OCTOBER,
            expires_at=OCTOBER,
        )
    )
    db.add_all(
        RateLimit(bucket=bucket, window_start=OCTOBER, count=1)
        for bucket in (
            f"start:ip:{synthetic_ip}",
            f"start:user:{user.user_id}",
            f"start:guest:{guest.guest_id}",
        )
    )
    db.commit()
    matches = [
        add_match(db, opponent, play(1), owner={"user_id": user.user_id}),
        add_match(db, opponent, play(2), owner={"guest_id": guest.guest_id}),
    ]
    secret = {synthetic_ip, session_hash, guest.token_hash}
    secret |= {str(user.user_id), user.user_id.hex, str(guest.guest_id), guest.guest_id.hex}
    secret |= {user.google_sub, user.email_hmac, user.nickname}
    for m in matches:
        secret |= {str(m.match_id), m.match_id.hex, str(m.deployment_id), m.replay_key}
        secret |= {m.started_at.isoformat(), f"{m.started_at:%Y-%m-%d}", str(m.seed)}
    for m in matches:
        take(db, m)
    assert training_copy.settle(db).published > 0

    rows = copy_texts(db)
    assert rows
    assert [v for v in secret for row in (*rows, caplog.text) if v in row] == []
    # 컬럼도 승인된 것뿐이고 날짜는 달까지만이다.
    for rally in db.scalars(select(TrainingRally)):
        assert re.fullmatch(r"\d{4}-\d{2}", rally.period)
    assert set(TrainingRally.__table__.columns.keys()) == RALLY_COLUMNS | {"period"}


# --- 2. 리더보드와 대조 -----------------------------------------------------------------------


def test_leaderboard_cannot_relink_copies_to_a_member(client, db, opponent, record_property):
    """최소 묶음(회원 10명 × 끝까지 한 경기 5판)의 사본을 공개 리더보드 값으로 회원에게 되돌려 본다.

    리더보드가 회원마다 주는 값: 닉네임, Elo, 경기 수, 승률, 최고 버틴 시간(ms), AI를 이긴 적.
    이 가운데 랠리와 맞춰 볼 수 있는 것은 최고 버틴 시간 하나다. 공격자에게 그 경기의 점수까지
    (리더보드에 없는데도) 준다. 그래도 고른 랠리가 그 회원의 것일 비율이 우연 수준인지 본다.

    대조: 원본을 지우기 전의 득점 시점(정확한 랠리 길이)을 아는 공격은 대부분 맞힌다.
    한계: AI가 규칙 봇이고, 서브 속도로 시드를 되찾는 공격(#73 F01)은 넣지 않았다.
    """
    members = [add_member(db, n) for n in range(training_copy.MIN_PLAYERS)]
    per_member = training_copy.MIN_MATCHES // training_copy.MIN_PLAYERS
    owner_of: dict[int, int] = {}
    best: dict[int, Match] = {}
    numbers = iter(range(1, training_copy.MIN_MATCHES + 1))
    matches = []
    for who, user in enumerate(members):
        mine = []
        for _ in range(per_member):
            number = next(numbers)
            mine.append(add_match(db, opponent, play(number), owner={"user_id": user.user_id}))
            owner_of[number] = who
        top = max(mine, key=lambda m: m.survived_ticks)
        best[who] = top
        wins = sum(m.result == "win" for m in mine)
        db.add(
            UserGameRating(
                user_id=user.user_id,
                game_id="volleyball",
                elo=1000.0 + 7 * who + wins,
                rated_match_count=per_member,
                best_survived_ticks=top.survived_ticks,
                last_rated_at=OCTOBER,
            )
        )
        matches += mine
    db.commit()
    # 대조용(공격자가 원본을 본 경우): 최고 경기의 랠리 길이와 승자
    seen = {}
    for who, match in best.items():
        previous, rallies = 0, []
        for end, won in zip(match.point_frames, match.rally_results, strict=True):
            rallies.append(
                (end - previous - core.POINT_PAUSE_FRAMES, "user" if won == "1" else "ai")
            )
            previous = end
        seen[who] = (rallies, match.user_score, match.ai_score)
    # 정답표는 시험만 안다: 입력 → 그 랠리를 가진 회원
    truth: dict[bytes, set[int]] = defaultdict(set)
    for number, who in owner_of.items():
        game = play(number)
        for rally in training_copy.split_rallies(game.seed, game.inputs):
            truth[rally["inputs"]].add(who)

    for match in matches:
        take(db, match)
    assert training_copy.settle(db).discarded == 0

    response = client.get(f"{BASE}/games/volleyball/leaderboard", params={"limit": 100})
    assert response.status_code == 200, response.text
    board = [row["user"] for row in response.json()["items"] if row["kind"] == "user"]
    assert len(board) == len(members)
    # 리더보드와 사본에 같은 칸이 없고, 리더보드 값이 사본에 나오지 않는다.
    assert set(LeaderboardUser.model_fields) & (RALLY_COLUMNS | {"period"}) == set()
    rows = copy_texts(db)
    shown = {row["nickname"] for row in board} | {str(row["best_survived_ms"]) for row in board}
    assert [v for v in shown for r in rows if v in r] == []

    copies = db.scalars(select(TrainingRally)).all()
    answer = [truth[bytes(c.inputs)] for c in copies]
    assert all(answer)
    length = [len(c.inputs) for c in copies]
    pools = [[i for i, c in enumerate(copies) if c.winner == side] for side in ("user", "ai")]
    by_key: dict[tuple[int, str], list[int]] = defaultdict(list)
    for i, c in enumerate(copies):
        by_key[(length[i], c.winner)].append(i)
    rng = random.Random(4545)
    nickname_of = {user.nickname: who for who, user in enumerate(members)}

    control_hits = control_guesses = 0
    hits = guesses = found = 0
    chance = 0.0
    for row in board:
        who = nickname_of[row["nickname"]]
        rallies, user_score, ai_score = seen[who]
        for key in rallies:
            control_guesses += 1
            control_hits += who in answer[rng.choice(by_key[key])] if by_key[key] else 0
        ticks = (3 * row["best_survived_ms"] + 25) // 50
        assert ticks_to_ms(ticks) == row["best_survived_ms"]
        wants = [user_score, ai_score]
        target = ticks - core.POINT_PAUSE_FRAMES * sum(wants)
        # 회원마다 여러 번 찾아 평균을 낸다(사본 순서가 매번 섞여 한 번으로는 흔들림이 크다).
        for _ in range(ATTEMPTS):
            picked = _pick_with_length(rng, pools, wants, length, target)
            if picked is None:
                continue
            found += 1
            guesses += len(picked)
            hits += sum(who in answer[i] for i in picked)
            for pool, want in zip(pools, wants, strict=True):
                chance += want * sum(who in answer[i] for i in pool) / len(pool)
    control = control_hits / control_guesses
    hit_rate, chance_rate = hits / guesses, chance / guesses
    summary = (
        f"members={len(board)} rallies={len(copies)} control={control:.3f} "
        f"attack={hit_rate:.3f} chance={chance_rate:.3f} found={found}/{ATTEMPTS * len(board)}"
    )
    record_property("leaderboard_relink", summary)
    print(summary)
    assert control > 0.5
    assert found >= 0.8 * ATTEMPTS * len(board)
    assert hit_rate < chance_rate + 0.05


# --- 3. AI 학습 입력 --------------------------------------------------------------------------


def _replay_rally(server: int, serve_vx: int, inputs: bytes):
    """사본 한 행만으로 랠리를 다시 돌려 학습이 쓰는 값을 틱마다 낸다."""
    state = init(0)
    state.phase, state.timer = core.PHASE_PLAYING, 0
    state.server = server
    state.ball.x, state.ball.vx = core.START_X[server], serve_vx
    yield from _ticks(state, inputs)


def _ticks(state, inputs: bytes):
    for byte in inputs:
        obs = tuple(tuple(observe(state, side)) for side in (0, 1))
        events = step(state, byte & 0xF, byte >> 4)
        yield obs, byte, bool(events & core.EV_SCORE), bool(events & core.EV_FAULT)


def _blind(obs):
    """점수 칸을 0으로(사본에는 점수가 없다). 점수를 보지 않는 가중치는 이 칸을 읽지 않는다."""
    return tuple(tuple(0 if i in SCORE_INPUTS else v for i, v in enumerate(o)) for o in obs)


def _original_rallies(seed: int, inputs: bytes) -> list[tuple]:
    """원본 경기(시드 포함)를 돌려 랠리마다 학습 환경이 보는 값. 서브 대기 틱은 결정이 없어 뺀다."""
    state, out, current = init(seed), [], []
    for tick, byte in enumerate(inputs):
        if is_terminal(state):
            break
        if state.phase != core.PHASE_PLAYING:
            step(state, byte & 0xF, byte >> 4)
            continue
        [(obs, b, scored, fault)] = _ticks(state, inputs[tick : tick + 1])
        current.append((_blind(obs), b))
        if scored:
            # 득점한 쪽이 다음 서브를 한다.
            out.append((tuple(current), state.server, fault))
            current = []
    return out


def test_score_slots_match_the_ai_code():
    """점수 두 칸의 위치를 코어로 확인한다. AI 코드가 있으면 그 상수와도 대조한다(AI 코드는 고치지 않는다)."""
    state = init(1)
    before = observe(state, 0)
    state.score[0], state.score[1] = 3, 5
    after = observe(state, 0)
    assert len(before) == OBS_SIZE
    assert tuple(i for i in range(OBS_SIZE) if before[i] != after[i]) == SCORE_INPUTS
    if not SCORE_BLIND_FILE.exists():
        pytest.skip("ml/ 폴더가 없는 실행 환경(API 테스트 컨테이너)")
    assert "SCORE_INPUTS = (16, 17)" in SCORE_BLIND_FILE.read_text(encoding="utf-8")


def test_copy_has_every_input_the_training_needs(db, opponent, monkeypatch):
    """사본만으로 학습 환경이 쓰는 값(관측 20칸, 양쪽 입력, 득점·승자·반칙, 상대, 규칙 버전)이 원본과 같다.

    - 관측: `volley_core.observe`(학습 환경 `env.py`가 그대로 쓴다). 점수 두 칸만 0이다.
    - 행동: 틱마다 입력 바이트(아래 4비트 유저 P1, 위 4비트 AI P2)가 원본과 같은 순서로 남는다.
    - 보상: 마지막 틱에 득점하고 `winner`가 득점한 쪽이다. `fault`는 원본과 같다.
    - 상대·규칙: `opponent_id`는 등록된 상대이고 `rules_version`은 지금 코어와 같아 다시 돌릴 수 있다.
    """
    numbers = (1, 2, 3)
    small_bundle(monkeypatch, len(numbers), len(numbers))
    expected: Counter = Counter()
    for number, guest in zip(numbers, add_guests(db, len(numbers)), strict=True):
        game = play(number)
        take(db, add_match(db, opponent, game, owner={"guest_id": guest.guest_id}))
        for ticks, winner, fault in _original_rallies(game.seed, game.inputs):
            expected[(ticks, winner, fault)] += 1
    assert training_copy.settle(db).published == expected.total()

    opponents = set(db.scalars(select(AiModel.opponent_id)))
    got: Counter = Counter()
    for rally in db.scalars(select(TrainingRally)):
        assert rally.game_id == "volleyball"
        assert rally.rules_version == core.RULES_VERSION
        assert rally.opponent_id in opponents
        assert re.fullmatch(r"\d{4}-\d{2}", rally.period)
        server = training_copy.SIDES.index(rally.server)
        ticks = list(_replay_rally(server, rally.serve_vx, bytes(rally.inputs)))
        assert ticks
        assert not any(scored for _obs, _byte, scored, _fault in ticks[:-1])
        *_, (_, _, scored, fault) = ticks
        assert scored and fault == rally.fault
        for obs, _byte, _s, _f in ticks:
            assert all(len(o) == OBS_SIZE for o in obs)
            assert all(OBS_LOW <= v <= OBS_HIGH for o in obs for v in o)
            assert all(o[i] == 0 for o in obs for i in SCORE_INPUTS)
        key = tuple((_blind(obs), byte) for obs, byte, _s, _f in ticks)
        got[(key, training_copy.SIDES.index(rally.winner), rally.fault)] += 1
    assert got == expected
