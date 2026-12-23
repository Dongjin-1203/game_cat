"""실제 Python 게임 코어를 감싼 CoreSimulator와 코어 상수 연결(DB 없이).

리플레이는 코어의 봇끼리 둔 합성 경기다(실제 플레이 데이터 없음).
"""

from __future__ import annotations

from functools import cache

import pytest
from volley_core import (
    BOT_STRONG,
    BOT_WEAK,
    MAX_REPLAY_FRAMES,
    NUM_ACTIONS,
    OBS_SIZE,
    REPLAY_VERSION,
    bot_input,
    init,
    is_terminal,
    pack_inputs,
    step,
)
from volley_core.constants import RULES_VERSION

from game_cat_api import schemas
from game_cat_api.replay_check import (
    CoreSimulator,
    ReplayMismatch,
    SimulationInput,
    SimulatorUnavailable,
    get_simulator,
)
from game_cat_api.routers.matches import SUPPORTED_REPLAY_VERSIONS
from game_cat_api.services import CORE_SHAPE, ticks_to_ms

FULL_SEED = 7  # 강한 봇(P1)이 약한 봇(P2)을 15:1로 이긴다
CAPPED_SEED = 0  # 강한 봇끼리 30분 상한(108,000틱)까지 끝나지 않는다


@cache
def bot_frames(seed: int, p1_level: int, p2_level: int) -> bytes:
    state = init(seed)
    frames = bytearray()
    while not is_terminal(state) and len(frames) < MAX_REPLAY_FRAMES:
        byte = pack_inputs(bot_input(state, 0, p1_level), bot_input(state, 1, p2_level))
        frames.append(byte)
        step(state, byte & 0xF, (byte >> 4) & 0xF)
    return bytes(frames)


def run(seed: int, frames: bytes, game_id: str = "volleyball"):
    return CoreSimulator().simulate(
        SimulationInput(
            game_id=game_id,
            rules_version=RULES_VERSION,
            seed=seed,
            inputs=frames,
            opponent_model={},
        )
    )


def test_default_simulator_is_the_core():
    assert isinstance(get_simulator(), CoreSimulator)


def test_core_shape_is_the_core_constants():
    assert CORE_SHAPE == {
        "volleyball": {
            "rules_version": RULES_VERSION,
            "obs_size": OBS_SIZE,
            "num_actions": NUM_ACTIONS,
        }
    }
    # 값도 고정한다. 코어가 바뀌면 이 테스트와 마이그레이션(games.rules_version)을 함께 본다.
    assert (RULES_VERSION, OBS_SIZE, NUM_ACTIONS) == (3, 20, 9)


def test_api_replay_limits_match_the_core():
    assert schemas.MAX_REPLAY_FRAMES == MAX_REPLAY_FRAMES == 108_000
    assert SUPPORTED_REPLAY_VERSIONS == {REPLAY_VERSION}


def test_finished_match_maps_p1_to_the_user():
    frames = bot_frames(FULL_SEED, BOT_STRONG, BOT_WEAK)
    result = run(FULL_SEED, frames)

    assert (result.user_score, result.ai_score) == (15, 1)
    assert result.finished
    assert result.total_ticks == len(frames)
    assert result.survived_ticks == result.total_ticks
    assert len(result.rally_winners) == len(result.point_frames) == 16
    assert sum(result.rally_winners) == result.user_score
    assert result.point_frames == sorted(result.point_frames)
    assert result.point_frames[-1] == result.total_ticks


def test_input_after_the_end_is_a_mismatch():
    frames = bot_frames(FULL_SEED, BOT_STRONG, BOT_WEAK)
    with pytest.raises(ReplayMismatch):
        run(FULL_SEED, frames + b"\x00")


def test_different_seed_does_not_reproduce_the_result():
    frames = bot_frames(FULL_SEED, BOT_STRONG, BOT_WEAK)
    try:
        other = run(FULL_SEED + 1, frames)
    except ReplayMismatch:
        return
    assert (other.user_score, other.ai_score, other.finished) != (15, 1, True)


def test_thirty_minute_cap_is_unfinished_and_survived_ms_rule_holds():
    frames = bot_frames(CAPPED_SEED, BOT_STRONG, BOT_STRONG)
    result = run(CAPPED_SEED, frames)

    assert len(frames) == MAX_REPLAY_FRAMES
    assert not result.finished
    assert result.total_ticks == result.survived_ticks == 108_000
    assert ticks_to_ms(result.survived_ticks) == 1_800_000


def test_survived_ms_is_rounded_ticks_times_1000_over_60():
    for ticks in range(MAX_REPLAY_FRAMES + 1):
        assert ticks_to_ms(ticks) == round(ticks * 1000 / 60)


def test_unknown_game_has_no_core():
    with pytest.raises(SimulatorUnavailable):
        run(FULL_SEED, b"", game_id="other-game")
