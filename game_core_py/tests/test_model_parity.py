"""TS/Python parity of the AI opponents (volley_core.model vs packages/game-core-ts/src/model.ts).

Fixtures in shared/model-parity/ are made by the TS code from the deployed web
models (`npm run model-parity`); the matches are synthetic (seeded rule bot
and seeded random keys against the model). For all four opponents the Python
port must give the same float32 scores and the same AI input on every tick.
"""

from __future__ import annotations

import base64
import hashlib
import json
import random
import struct
from functools import cache
from pathlib import Path

import pytest

from volley_core import (
    GAME_ID,
    Model,
    ModelError,
    ReplayRejected,
    ScoreNetwork,
    choose_action,
    init,
    is_terminal,
    load_model,
    step,
    verify_ai_inputs,
    verify_replay,
)
from volley_core import constants as C

ROOT = Path(__file__).resolve().parents[2]
MODELS_DIR = ROOT / "apps" / "web" / "public" / "models"
PARITY_DIR = ROOT / "shared" / "model-parity"
DIFFICULTIES = ("easy", "normal", "hard", "champion")


def _manifest() -> list[dict]:
    return json.loads((MODELS_DIR / "manifest.json").read_text(encoding="utf-8"))["models"]


def _weights(entry: dict) -> bytes:
    return (MODELS_DIR / entry["file"].removeprefix("/models/")).read_bytes()


@cache
def _model(model_id: str) -> Model:
    entry = next(e for e in _manifest() if e["id"] == model_id)
    return load_model(entry, _weights(entry))


ENTRIES = _manifest()
IDS = [e["id"] for e in ENTRIES]


def _fixture(model_id: str) -> dict:
    return json.loads((PARITY_DIR / f"{model_id}.json").read_text(encoding="utf-8"))


def test_all_difficulties_have_fixtures():
    assert sorted(e["difficulty"] for e in ENTRIES) == sorted(DIFFICULTIES)
    assert sorted(p.stem for p in PARITY_DIR.glob("*.json")) == sorted(IDS)


@pytest.mark.parametrize("model_id", IDS)
def test_fixture_matches_deployed_model(model_id):
    fx = _fixture(model_id)
    entry = next(e for e in ENTRIES if e["id"] == model_id)
    assert fx["game_id"] == GAME_ID and fx["rules_version"] == C.RULES_VERSION
    assert fx["model"]["sha256"] == hashlib.sha256(_weights(entry)).hexdigest(), (
        "weights changed: regenerate with `npm run model-parity`"
    )
    for key in ("frame_skip", "temperature", "reaction_delay"):
        assert fx["model"][key] == entry[key]


@pytest.mark.parametrize("model_id", IDS)
def test_forward_scores_match_ts_exactly(model_id):
    net = _model(model_id).net
    for sample in _fixture(model_id)["forward"]:
        # JSON numbers are the float32 scores widened to float64: exact equality.
        assert net.forward(sample["obs"]) == sample["scores"]


@pytest.mark.parametrize("model_id", IDS)
def test_ai_input_matches_ts_every_tick(model_id):
    model = _model(model_id)
    for m in _fixture(model_id)["matches"]:
        replay = m["replay"]
        frames = base64.b64decode(replay["inputs"])
        assert len(frames) == m["ticks"]
        summary = verify_replay(replay, seed=m["seed"])
        assert list(summary.score) == m["final_score"] and summary.final_hash == m["final_hash"]

        # Tick by tick, so a failure names the first tick and both actions.
        agent = model.agent()
        side = m["ai_side"]
        state = init(m["seed"])
        for tick, byte in enumerate(frames, start=1):
            expected = (byte >> (4 * side)) & 0xF
            got = agent.next(state, side)
            assert got == expected, f"seed {m['seed']} tick {tick}: python {got:#x} != ts {expected:#x}"
            step(state, byte & 0xF, (byte >> 4) & 0xF)

        verify_ai_inputs(frames, seed=m["seed"], model=model, ai_side=side)


@pytest.mark.parametrize("model_id", IDS)
def test_ai_input_does_not_depend_on_the_score(model_id):
    """The same rally at any score gets the same AI input (issue #45): otherwise the
    AI inputs of a rally would tell which score, and so which match, it came from."""
    m = _fixture(model_id)["matches"][0]
    frames = base64.b64decode(m["replay"]["inputs"])[:1500]
    side = m["ai_side"]

    def play(score: tuple[int, int]) -> list[int]:
        agent, state, out = _model(model_id).agent(), init(m["seed"]), []
        for byte in frames:
            state.score[:] = score  # the rules only read it at a point; keep the match going
            ai = agent.next(state, side)
            out.append(ai)
            user = (byte >> (4 * (1 - side))) & 0xF
            step(state, *((ai, user) if side == 0 else (user, ai)))
        return out

    first = play((0, 0))
    assert any(first)
    for score in ((13, 0), (0, 13), (7, 7), (13, 13)):
        assert play(score) == first


def test_verify_ai_inputs_rejects_a_changed_ai_input():
    m = _fixture(IDS[0])["matches"][0]
    frames = bytearray(base64.b64decode(m["replay"]["inputs"]))
    shift = 4 * m["ai_side"]
    # Flip the AI's jump bit on a tick in play.
    state = init(m["seed"])
    target = None
    for i, byte in enumerate(frames):
        if state.phase == C.PHASE_PLAYING and i > 200:
            target = i
            break
        step(state, byte & 0xF, (byte >> 4) & 0xF)
    assert target is not None
    frames[target] ^= C.IN_JUMP << shift
    with pytest.raises(ReplayRejected) as exc:
        verify_ai_inputs(bytes(frames), seed=m["seed"], model=_model(IDS[0]), ai_side=m["ai_side"])
    assert exc.value.reason == "MISMATCH"
    assert f"tick {target + 1}" in exc.value.detail


def test_verify_ai_inputs_rejects_frames_after_the_end():
    m = max(_fixture(IDS[0])["matches"], key=lambda m: m["ticks"])
    frames = base64.b64decode(m["replay"]["inputs"])
    state = init(m["seed"])
    for byte in frames:
        step(state, byte & 0xF, (byte >> 4) & 0xF)
    if not is_terminal(state):
        pytest.skip("this synthetic match stops at the frame cap, not at the end")
    with pytest.raises(ReplayRejected, match="after the match ended"):
        verify_ai_inputs(frames + b"\x00", seed=m["seed"], model=_model(IDS[0]), ai_side=m["ai_side"])


def test_choose_action_ties_pick_the_lowest_index():
    assert choose_action([1.0, 3.0, 3.0, 2.0], 0.0) == 1
    assert choose_action([0.0] * 9, 0.0) == 0
    assert choose_action([-0.0, 0.0], 0.0) == 0


def test_choose_action_rejects_sampling():
    with pytest.raises(ModelError):
        choose_action([1.0, 2.0], 0.5)


def _f32(v: float) -> float:
    return struct.unpack("<f", struct.pack("<f", v))[0]


def test_relu_and_float32_rounding():
    # 2x2 -> 2: weights [out][in] then bias, little-endian float32.
    w1 = [1.0, -1.0, 0.1, 0.2]
    b1 = [0.0, 0.0]
    w2 = [1.0, 1.0, 1.0, -1.0]
    b2 = [1e-8, 0.0]
    raw = struct.pack("<12f", *w1, *b1, *w2, *b2)
    net = ScoreNetwork(raw, [(2, 2), (2, 2)])
    h0 = 0.0  # 1*1 + -1*2 = -1 -> ReLU 0
    h1 = _f32(_f32(0.1) * 1.0 + _f32(0.2) * 2.0)
    assert net.forward([1.0, 2.0]) == [_f32(_f32(1e-8) + h0 + h1), _f32(h0 - h1)]


def _reference_forward(raw: bytes, shape: list[tuple[int, int]], obs: list[float]) -> list[float]:
    """The TS loop (model.ts ScoreNetwork.forward) written out in plain Python."""
    data = struct.unpack(f"<{len(raw) // 4}f", raw)
    x = [_f32(v) for v in obs]
    off = 0
    for li, (n_in, n_out) in enumerate(shape):
        w, b = data[off : off + n_in * n_out], data[off + n_in * n_out : off + (n_in + 1) * n_out]
        off += (n_in + 1) * n_out
        y = []
        for o in range(n_out):
            total = b[o]
            for k in range(n_in):
                total += w[o * n_in + k] * x[k]
            y.append(_f32(total if li == len(shape) - 1 or total > 0 else 0.0))
        x = y
    return x


@pytest.mark.parametrize("n_in, n_out", [(20, 256), (256, 9), (300, 2)])
def test_sums_run_in_input_order(n_in, n_out):
    """Every output adds a few huge terms that cancel later, so the small terms
    in between are rounded differently in any other order (BLAS, pairwise,
    reversed, bias last) and the float32 result changes. With ordinary weights
    the difference mostly hides below float32, so the other tests can miss it."""
    rng = random.Random(71)
    big = 2.0**55  # one float64 step is 8 here
    weights = []
    for _ in range(n_out):
        row = [rng.uniform(-9, 9) for _ in range(n_in)]
        at = rng.sample(range(n_in), 6)
        for plus, minus in zip(at[:3], at[3:]):
            row[plus], row[minus] = big, -big
        weights += row
    raw = struct.pack(f"<{(n_in + 1) * n_out}f", *weights, *(rng.uniform(-9, 9) for _ in range(n_out)))
    obs = [1.0] * n_in
    assert ScoreNetwork(raw, [(n_in, n_out)]).forward(obs) == _reference_forward(raw, [(n_in, n_out)], obs)


def _entry(**over) -> dict:
    e = dict(next(e for e in ENTRIES if e["difficulty"] == "hard"))
    e.update(over)
    return e


@pytest.mark.parametrize(
    "over",
    [
        {"game_id": "other"},
        {"rules_version": C.RULES_VERSION - 1},
        {"obs_size": 18},
        {"num_actions": 3},
        {"layers": [[20, 256], [255, 256], [256, 9]]},
        {"layers": [[20, 256], [256, 8]]},
        {"temperature": 0.5},
        {"temperature": float("nan")},
        {"frame_skip": 0},
        {"reaction_delay": -1},
    ],
    ids=lambda o: next(iter(o)),
)
def test_load_model_rejects_bad_entries(over):
    entry = _entry(**over)
    with pytest.raises(ModelError):
        load_model(entry, _weights(_entry()))


def test_load_model_rejects_wrong_weights_size():
    with pytest.raises(ModelError, match="weights size"):
        load_model(_entry(), _weights(_entry())[:-4])
    with pytest.raises(ModelError, match="weights size"):
        load_model(_entry(), _weights(_entry())[:-1])


def test_one_output_layer_is_rejected():
    with pytest.raises(ModelError, match="at least 2 outputs"):
        ScoreNetwork(bytes(4 * 5), [(4, 1)])
