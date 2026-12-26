"""Training reads only the anonymous rally copy (issue #47), never an original replay."""

from __future__ import annotations

import ast
import json
import sqlite3
from pathlib import Path

import mlflow
import numpy as np
import pytest
from stable_baselines3.common.buffers import ReplayBuffer
from gymnasium import spaces
from volley_core import BOT_STRONG, BOT_WEAK, OBS_SIZE, action_to_input, bot_input, init, is_terminal, step
from volley_core import constants as C

from volley_ml import rallies as R

SRC = Path(R.__file__).resolve().parent


def cut_like_the_api(seed: int, inputs: bytes) -> list[dict]:
    """The API's cut of a replay into copy rows (apps/api training_copy.split_rallies), written again here."""
    state = init(seed)
    out, begin, server, serve_vx = [], None, 0, 0
    for tick, byte in enumerate(inputs):
        if is_terminal(state):
            break
        if state.phase == C.PHASE_PLAYING and begin is None:
            begin, server, serve_vx = tick, state.server, state.ball.vx
        events = step(state, byte & 0xF, byte >> 4)
        if events & C.EV_SCORE:
            out.append(
                {
                    "server": R.SIDES[server],
                    "serve_vx": serve_vx,
                    "inputs": bytes(inputs[begin : tick + 1]),
                    "winner": R.SIDES[state.server],
                    "fault": bool(events & C.EV_FAULT),
                }
            )
            begin = None
    return out


def bot_game(seed: int) -> bytes:
    s, inputs = init(seed), bytearray()
    while not is_terminal(s):
        p1, p2 = bot_input(s, 0, BOT_STRONG), bot_input(s, 1, BOT_WEAK)
        inputs.append(p1 | p2 << 4)
        step(s, p1, p2)
    return bytes(inputs)


def copy_row(cut: dict, **over) -> dict:
    row = {
        "sample_id": "00000000-0000-4000-8000-000000000001",
        "game_id": "volleyball",
        "rules_version": C.RULES_VERSION,
        "opponent_id": "volley-normal",
        "period": "2026-12",
        **cut,
    }
    return {**row, **over}


def write_jsonl(path: Path, rows: list[dict]) -> Path:
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return path


@pytest.fixture
def game_rows():
    return [copy_row(c) for c in cut_like_the_api(7, bot_game(7))]


def test_every_rally_the_api_cuts_replays_from_the_copy_alone(game_rows):
    assert len(game_rows) >= C.WIN_SCORE
    for row in game_rows:
        rally = R._check(row, "row")
        R.check_rally(rally)  # no seed, no score: server, serve_vx and inputs are enough
        for side in (0, 1):
            t = R.rally_transitions(rally, side)
            won = R.SIDES.index(rally.winner) == side
            assert t.rewards.sum() == (1.0 if won else -1.0)
            assert t.dones.tolist() == [0.0] * (len(t) - 1) + [1.0]
            assert len(t) == -(-len(rally.inputs) // R.FRAME_SKIP)


def test_transitions_never_carry_a_score(game_rows):
    t = R.transitions([R._check(r, "row") for r in game_rows])
    assert t.obs.shape[1] == OBS_SIZE
    assert not t.obs[:, list(R.SCORE_INPUTS)].any() and not t.next_obs[:, list(R.SCORE_INPUTS)].any()
    # The same two inputs the deployed weights ignore (#45).
    from volley_ml.score_blind import SCORE_INPUTS

    assert R.SCORE_INPUTS == SCORE_INPUTS


def test_actions_are_the_inputs_seen_from_each_side():
    for action in range(9):
        assert R.input_to_action(action_to_input(action)) == action
    row = cut_like_the_api(3, bot_game(3))[0]
    rally = R._check(copy_row(row), "row")
    p2_first = rally.inputs[0] >> 4
    # P2 plays mirrored: its absolute left is its own right.
    mirrored = (p2_first & ~3) | (2 if p2_first & 1 else 0) | (1 if p2_first & 2 else 0)
    assert R.rally_transitions(rally, 1).actions[0] == R.input_to_action(mirrored)


@pytest.mark.parametrize("extra", ["seed", "match_id", "user_score", "rally_index", "created_at", "user_id"])
def test_a_file_with_any_value_outside_the_copy_is_refused(tmp_path, game_rows, extra):
    path = write_jsonl(tmp_path / "r.jsonl", [{**R._check(game_rows[0], "row").to_json(), extra: 1}])
    with pytest.raises(ValueError, match="training_rallies columns"):
        R.load_rallies(path)


def test_a_file_missing_a_column_is_refused(tmp_path, game_rows):
    row = R._check(game_rows[0], "row").to_json()
    del row["serve_vx"]
    with pytest.raises(ValueError, match="missing"):
        R.load_rallies(write_jsonl(tmp_path / "r.jsonl", [row]))


@pytest.mark.parametrize(
    "change, message",
    [
        (lambda r: {**r, "winner": "user" if r["winner"] == "ai" else "ai"}, "winner or fault"),
        (lambda r: {**r, "fault": not r["fault"]}, "winner or fault"),
        (lambda r: {**r, "inputs": r["inputs"][:-1]}, "no point"),
        (lambda r: {**r, "inputs": r["inputs"] + b"\0"}, "before the last input"),
        (lambda r: {**r, "rules_version": C.RULES_VERSION - 1}, "rules_version"),
        (lambda r: {**r, "game_id": "other"}, "game_id"),
    ],
)
def test_a_copy_that_does_not_replay_is_refused(game_rows, change, message):
    with pytest.raises(ValueError, match=message):
        R.check_rally(R._check(change(game_rows[0]), "row"))


def test_synthetic_copy_round_trips_and_is_shuffled(tmp_path):
    made = R.synthetic_rallies(40, seed=1)
    assert R.write_rallies(made, tmp_path / "r.jsonl") == 40
    loaded = R.load_rallies(tmp_path / "r.jsonl")
    assert loaded == made
    assert len({r.sample_id for r in loaded}) == 40
    for r in loaded:
        R.check_rally(r)
    assert R.synthetic_rallies(40, seed=1) == made


def make_db(path: Path, rows: list[R.Rally]) -> str:
    """The API's tables, reduced: training_rallies (migration 0004) and an original next to it."""
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE training_rallies (sample_id TEXT PRIMARY KEY, game_id TEXT, rules_version INTEGER, "
        "opponent_id TEXT, server TEXT, serve_vx INTEGER, inputs BLOB, winner TEXT, fault BOOLEAN, "
        "period TEXT)"
    )
    con.execute("CREATE TABLE matches (match_id TEXT, seed INTEGER, replay_key TEXT)")
    con.execute("INSERT INTO matches VALUES ('m1', 12345, 'replays/volleyball/2026/12/m1.json.gz')")
    con.executemany(
        "INSERT INTO training_rallies VALUES (?,?,?,?,?,?,?,?,?,?)",
        [tuple(getattr(r, c) for c in R.COLUMNS) for r in rows],
    )
    con.commit()
    con.close()
    return f"sqlite:///{path.as_posix()}"


def test_export_writes_the_table_and_nothing_else(tmp_path):
    made = R.synthetic_rallies(30, seed=2)
    other = R.Rally(**{**R.synthetic_rallies(1, seed=3)[0].__dict__, "game_id": "other-game"})
    url = make_db(tmp_path / "api.db", [*made, other])
    assert R.export_rallies(url, tmp_path / "out.jsonl") == 30
    lines = (tmp_path / "out.jsonl").read_text(encoding="utf-8").splitlines()
    assert all(set(json.loads(line)) == set(R.COLUMNS) for line in lines)
    assert "12345" not in (tmp_path / "out.jsonl").read_text(encoding="utf-8")
    assert sorted(R.load_rallies(tmp_path / "out.jsonl"), key=lambda r: r.sample_id) == sorted(
        made, key=lambda r: r.sample_id
    )


def test_export_cli(tmp_path, capsys):
    url = make_db(tmp_path / "api.db", R.synthetic_rallies(5, seed=4))
    R.main(["export", "--database-url", url, "--out", str(tmp_path / "o.jsonl")])
    assert capsys.readouterr().out.strip() == "export: wrote 5 rallies"


def test_prefill_fills_whole_rows_of_the_buffer():
    data = R.transitions(R.synthetic_rallies(3, seed=5))
    space = spaces.Box(low=-2.0, high=2.0, shape=(OBS_SIZE,), dtype=np.float32)
    buffer = ReplayBuffer(len(data), space, spaces.Discrete(9), device="cpu", n_envs=3)
    added = R.prefill(buffer, data)
    assert added == len(data) - len(data) % 3
    stored = buffer.observations[: added // 3].reshape(-1, OBS_SIZE)
    np.testing.assert_array_equal(stored, data.obs[:added])
    np.testing.assert_array_equal(buffer.actions[: added // 3].reshape(-1), data.actions[:added])
    np.testing.assert_array_equal(buffer.rewards[: added // 3].reshape(-1), data.rewards[:added])


def test_training_with_a_rally_copy(mlflow_tmp):
    from test_completion import train_args

    from volley_ml import train

    path = mlflow_tmp / "rallies.jsonl"
    R.write_rallies(R.synthetic_rallies(4, seed=6), path)
    train.main(train_args("--rallies", str(path), "--buffer-size", "20000", "--run-name", "rallies"))
    run = mlflow.search_runs(experiment_names=["game_cat/dqn-volleyball"], output_format="list")[0]
    assert run.data.tags["train_data"] == "training_rallies"
    assert run.data.tags["data_id"] == run.data.params["rallies_sha256"]  # hash only, server tag rule
    assert run.data.params["rallies_count"] == "4"
    assert run.data.metrics["rallies/prefilled"] == run.data.metrics["rallies/transitions"] > 0
    # Score-blind: the trained network has no weight on the score inputs, before export already.
    assert run.data.tags["score_blind"] == "True"
    from volley_ml.policies import load_model, score_net

    last = mlflow.artifacts.download_artifacts(f"runs:/{run.info.run_id}/sb3/last.zip")
    first = next(m for m in score_net(load_model(last, "dqn", device="cpu")).modules() if hasattr(m, "weight"))
    assert not first.weight[:, list(R.SCORE_INPUTS)].any()
    assert first.weight.abs().sum() > 0


def test_score_blind_env_hides_the_score():
    from volley_core import BOT_WEAK as WEAK

    from volley_ml.env import VolleyEnv
    from volley_ml.opponents import RuleBotOpponent

    env = VolleyEnv(lambda _rng: RuleBotOpponent(WEAK), agent_side=0, score_blind=True)
    env.reset(seed=0)
    env.state.score = [3, 5]
    assert not env._obs()[list(R.SCORE_INPUTS)].any()
    env.score_blind = False
    np.testing.assert_allclose(env._obs()[list(R.SCORE_INPUTS)], [3 / C.WIN_SCORE, 5 / C.WIN_SCORE], rtol=1e-6)


def test_training_refuses_a_file_that_is_not_the_copy(tmp_path, capsys):
    from volley_ml import train

    path = write_jsonl(tmp_path / "replay.jsonl", [{"game_id": "volleyball", "seed": 1, "inputs": "AA=="}])
    with pytest.raises(SystemExit):
        train.main(["--rallies", str(path)])
    assert "training_rallies columns" in capsys.readouterr().err


# What reading an original replay would take: the API's storage, the replay files
# (replays/.../*.json.gz), the match table, or the core's whole-replay functions.
ORIGINAL_NAMES = {
    "storage",
    "gzip",
    "run_replay",
    "decode_inputs",
    "verify_replay",
    "verify_ai_inputs",
    "replay_key",
    "point_frames",
    "make_replay",
}
ORIGINAL_TEXT = ("replays/", ".json.gz", "from matches", "join matches")


def test_no_training_code_reads_an_original_replay():
    files = sorted(SRC.glob("*.py"))
    assert len(files) > 5
    hits = []
    for f in files:
        source = f.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            names = []
            if isinstance(node, ast.Name):
                names = [node.id]
            elif isinstance(node, ast.Attribute):
                names = [node.attr]
            elif isinstance(node, ast.alias):
                names = node.name.split(".")
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                low = node.value.lower()
                hits += [(f.name, node.lineno, t) for t in ORIGINAL_TEXT if t in low]
            hits += [(f.name, node.lineno, n) for n in names if n in ORIGINAL_NAMES]
    assert hits == []
    # The only table export reads.
    assert R.TABLE == "training_rallies"
