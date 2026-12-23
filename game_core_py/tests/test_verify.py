"""Server-side replay verification (volley_core.verify). Replays are synthetic: rule bots plus seeded noise."""

from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest

from volley_core import (
    GAME_ID,
    MAX_REPLAY_FRAMES,
    REPLAY_VERSION,
    ReplayRejected,
    bot_input,
    decode_inputs,
    init,
    is_terminal,
    make_replay,
    pack_inputs,
    run_replay,
    step,
    verify_replay,
)
from volley_core import constants as C

GOLDEN_DIR = Path(__file__).resolve().parents[2] / "shared" / "golden-replays"
REPLAY_FILES = sorted(GOLDEN_DIR.glob("replay-*.json"))


def bot_replay(seed: int, max_frames: int, levels: tuple[int, int] = (0, 1)) -> dict:
    """Two rule bots; the frames until the match ends or `max_frames`."""
    s = init(seed)
    frames = []
    while not is_terminal(s) and s.frame < max_frames:
        a, b = bot_input(s, 0, levels[0]), bot_input(s, 1, levels[1])
        frames.append(pack_inputs(a, b))
        step(s, a, b)
    return make_replay(seed, frames)


def with_inputs(replay: dict, frames: bytes) -> dict:
    return {**replay, "inputs": base64.b64encode(frames).decode("ascii")}


def test_golden_replays_give_the_ts_result():
    assert REPLAY_FILES
    for path in REPLAY_FILES:
        g = json.loads(path.read_text(encoding="utf-8"))
        r = g["replay"]
        assert r["game_id"] == GAME_ID and r["version"] == REPLAY_VERSION and r["rules_version"] == C.RULES_VERSION
        summary = verify_replay(r, seed=r["seed"])
        assert list(summary.score) == g["finalScore"]
        assert [summary.total_ticks, summary.final_hash] == g["checkpoints"][-1]


def test_rallies_add_up_to_the_score_and_the_ticks():
    replay = bot_replay(4242, 200_000)
    summary = verify_replay(replay, seed=4242)
    assert summary.completed and max(summary.score) == C.WIN_SCORE
    assert summary.winner == (0 if summary.score[0] == C.WIN_SCORE else 1)
    rallies = summary.rallies
    assert len(rallies) == sum(summary.score)
    assert [sum(r.winner == side for r in rallies) for side in (0, 1)] == list(summary.score)
    # The match opens with a serve pause; every point is followed by one.
    assert rallies[0].serve_tick == C.POINT_PAUSE_FRAMES + 1
    for prev, cur in zip(rallies, rallies[1:]):
        assert cur.serve_tick == prev.end_tick + C.POINT_PAUSE_FRAMES + 1
    assert rallies[-1].end_tick == summary.total_ticks == len(decode_inputs(replay["inputs"]))
    assert summary.final_hash == run_replay(replay).checkpoints[-1][1]


def test_a_replay_that_stops_mid_rally_has_an_unfinished_rally():
    summary = verify_replay(bot_replay(7, 2000), seed=7)
    assert not summary.completed and summary.winner is None
    last = summary.rallies[-1]
    assert last.end_tick is None and last.winner is None
    assert summary.total_ticks == 2000


def test_the_same_inputs_give_the_same_summary_and_other_inputs_do_not():
    replay = bot_replay(11, 3000)
    assert verify_replay(replay, seed=11) == verify_replay(dict(replay), seed=11)
    frames = bytearray(decode_inputs(replay["inputs"]))
    frames[100:400] = bytes(len(frames[100:400]))  # P1 stands still for 5 s
    assert verify_replay(with_inputs(replay, bytes(frames)), seed=11) != verify_replay(replay, seed=11)


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"version": 1}, "UNSUPPORTED_VERSION"),
        ({"version": "2"}, "UNSUPPORTED_VERSION"),
        ({"version": True}, "UNSUPPORTED_VERSION"),
        ({"inputs": "not base64!"}, "INVALID_FORMAT"),
        ({"inputs": 123}, "INVALID_FORMAT"),
        ({"game_id": "tennis"}, "MISMATCH"),
        ({"rules_version": C.RULES_VERSION - 1}, "MISMATCH"),
        ({"seed": 12}, "MISMATCH"),
        ({"seed": 11.0}, "MISMATCH"),
    ],
)
def test_rejected_fields(change, reason):
    replay = bot_replay(11, 300)
    with pytest.raises(ReplayRejected) as e:
        verify_replay({**replay, **change}, seed=11)
    assert e.value.reason == reason


def test_missing_fields_are_rejected():
    replay = bot_replay(11, 300)
    for key in ("version", "inputs", "game_id", "rules_version", "seed"):
        with pytest.raises(ReplayRejected):
            verify_replay({k: v for k, v in replay.items() if k != key}, seed=11)


def test_too_long_is_checked_before_simulating():
    replay = with_inputs(bot_replay(11, 1), bytes(MAX_REPLAY_FRAMES + 1))
    with pytest.raises(ReplayRejected) as e:
        verify_replay(replay, seed=11)
    assert e.value.reason == "TOO_LONG"
    # Exactly the cap is not too long (idle players lose every point, so the
    # match ends early and the rest of the frames are a MISMATCH instead).
    with pytest.raises(ReplayRejected) as e:
        verify_replay(with_inputs(replay, bytes(MAX_REPLAY_FRAMES)), seed=11)
    assert e.value.reason == "MISMATCH"


def test_inputs_after_the_end_are_a_mismatch():
    replay = bot_replay(4242, 200_000)
    frames = decode_inputs(replay["inputs"]) + bytes(1)
    with pytest.raises(ReplayRejected) as e:
        verify_replay(with_inputs(replay, frames), seed=4242)
    assert e.value.reason == "MISMATCH"
