"""Per-algorithm calibration (grids, base temperatures, Trial.algo), looping
rallies left out of the deployed measurement, and the champion match."""

import json
import math

import mlflow
import numpy as np
import pytest
import torch
from volley_core import BOT_STRONG, BOT_WEAK, OBS_SIZE, hash_state, init, is_terminal, step, winner
from volley_core.constants import (
    BALL_R,
    COURT_W,
    EV_HIT,
    EV_SCORE,
    IN_LEFT,
    IN_RIGHT,
    NET_HALF_W,
    NET_X,
    PHASE_PAUSE,
    PLAYER_R,
    PLAYER_SPEED,
    POINT_PAUSE_FRAMES,
    START_X,
)

from volley_ml import calibrate as cal
from volley_ml import compare
from volley_ml.calibrate import (
    MAX_CAPPED_SHARE,
    MAX_FRAMES_PER_GAME,
    TEMPERATURES_BY_ALGO,
    Trial,
    base_sets,
    capped_allowance,
    choose_tiers,
    measure_grid,
    pick,
    play_vs_bot,
    verify_elo,
)
from volley_ml.compare import START_JITTER, CAPPED, Player, head_to_head, load_model_spec, play_game, vary_serve
from volley_ml.evaluate import RETRY_SEED_STEP, MatchResult
from volley_ml.export import deploy_to_web, export_onnx, onnx_to_mlp, read_web_model, web_file

TIERS = ("easy", "normal", "hard", "champion")


def random_layers(seed=0, hidden=16):
    rng = np.random.default_rng(seed)
    return [
        (rng.normal(size=(hidden, OBS_SIZE)).astype(np.float32), rng.normal(size=hidden).astype(np.float32)),
        (rng.normal(size=(9, hidden)).astype(np.float32), rng.normal(size=9).astype(np.float32)),
    ]


class InProcessPool:
    """ProcessPoolExecutor stand-in, so monkeypatched module functions are used."""

    def __init__(self, max_workers=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def map(self, fn, tasks):
        return [fn(t) for t in tasks]


# --- looping rallies left out ------------------------------------------------------


def test_allowance_is_five_percent_rounded_down():
    assert MAX_CAPPED_SHARE == 0.05
    assert [capped_allowance(n) for n in (4, 20, 300, 400)] == [0, 1, 15, 20]


def test_play_vs_bot_goes_on_after_a_tolerated_capped_game():
    # 2000 frames decide a few rallies but never a whole game, so every game is capped.
    r = play_vs_bot(random_layers(), 0.0, 0, BOT_STRONG, n_points=20, seed=3, max_frames_per_game=2000,
                    max_capped_games=50)
    assert r.complete and r.points == 20
    assert 1 < r.capped_games <= 50 and r.max_capped_games == 50


def test_play_vs_bot_stops_one_capped_game_past_the_allowance():
    r = play_vs_bot(random_layers(), 0.0, 0, BOT_STRONG, n_points=100, seed=3, max_frames_per_game=2000,
                    max_capped_games=2)
    assert r.capped_games == 3 and not r.complete
    assert 0 < r.points < 100


def test_default_play_vs_bot_still_returns_at_the_first_capped_game():
    r = play_vs_bot(random_layers(), 0.0, 0, BOT_STRONG, n_points=100, seed=3, max_frames_per_game=2000)
    assert r.capped_games == 1 and not r.complete


def test_match_result_tolerates_only_its_allowance():
    assert MatchResult("bot-weak", 15, 5, 20, 1, 1).complete
    assert not MatchResult("bot-weak", 15, 5, 20, 2, 1).complete
    assert not MatchResult("bot-weak", 15, 5, 20, 1).complete  # default: nothing tolerated


def scripted_play(capped_by_seed):
    """play_vs_bot stand-in: every rally decided, `capped_by_seed[seed]` games capped."""

    def play(layers, temperature, delay, level, n_points, seed, max_frames, allowed):
        capped = capped_by_seed.get(seed, 0)
        if capped > allowed:
            return MatchResult("bot-weak" if level == BOT_WEAK else "bot-strong", 1, 0, n_points, capped, allowed)
        won = n_points // 2 if level == BOT_STRONG else n_points - 1
        return MatchResult("bot-weak" if level == BOT_WEAK else "bot-strong", won, n_points - won, n_points,
                           capped, allowed)

    return play


def test_verify_elo_leaves_out_looping_rallies_within_the_allowance(monkeypatch):
    monkeypatch.setattr(cal, "ProcessPoolExecutor", InProcessPool)
    # Seed 10 against the strong bot (seed + level) loops once; 1 of 20 rallies is the allowance.
    monkeypatch.setattr(cal, "play_vs_bot", scripted_play({10 + BOT_STRONG: 1}))
    v = verify_elo(random_layers(), 0, 0.0, n_points=20, seeds=(10, 20), workers=1)
    assert v.valid and v.retries == 0 and math.isfinite(v.elo)
    assert v.excluded_rallies == 1 and v.capped_games == 1


def test_verify_elo_retries_when_a_task_loops_too_often(monkeypatch):
    monkeypatch.setattr(cal, "ProcessPoolExecutor", InProcessPool)
    monkeypatch.setattr(cal, "play_vs_bot", scripted_play({10 + BOT_STRONG: 2}))
    v = verify_elo(random_layers(), 0, 0.0, n_points=20, seeds=(10, 20), workers=1)
    # The retry moves every seed by RETRY_SEED_STEP, away from the scripted loop.
    assert v.valid and v.retries == 1 and v.excluded_rallies == 0 and v.capped_games == 2


def test_verify_elo_is_invalid_when_every_attempt_loops_too_often(monkeypatch):
    monkeypatch.setattr(cal, "ProcessPoolExecutor", InProcessPool)
    loops = {10 + BOT_STRONG + k * RETRY_SEED_STEP: 2 for k in range(3)}
    monkeypatch.setattr(cal, "play_vs_bot", scripted_play(loops))
    v = verify_elo(random_layers(), 0, 0.0, n_points=20, seeds=(10, 20), workers=1)
    assert not v.valid and math.isnan(v.elo) and v.retries == 2 and v.excluded_rallies == 0


# --- per-algorithm grids and bases -------------------------------------------------


def test_measure_grid_uses_the_dqn_temperatures():
    trials = measure_grid({"d": random_layers(1)}, n_points=2, workers=1, delays=(0,))
    assert sorted(t.temperature for t in trials) == sorted(TEMPERATURES_BY_ALGO["dqn"])
    assert {t.algo for t in trials} == {"dqn"}


def dqn(model, delay, temperature, elo):
    return Trial(model, delay, temperature, 0, 0, elo)


def test_pick_prefers_the_temperature_nearest_the_base():
    trials = [dqn("d", 0, 0.2, 1100.0), dqn("d", 6, 0.0, 1120.0), dqn("d", 0, 0.1, 1105.0)]
    assert pick(trials, 1100).temperature == 0.0  # no extra randomness, a longer delay instead
    with pytest.raises(ValueError, match="base temperature"):
        pick(trials, 1100, bases={})


def test_champion_is_knob_free_at_the_base():
    trials = [dqn("a", 0, 0.0, 1450.0), dqn("b", 0, 0.0, 1500.0), dqn("b", 0, 0.05, 1600.0),
              dqn("b", 4, 0.0, 1250.0), dqn("b", 8, 0.0, 1100.0), dqn("b", 12, 0.1, 950.0)]
    chosen = choose_tiers(trials)
    assert (chosen["champion"].model, chosen["champion"].temperature, chosen["champion"].reaction_delay) == (
        "b", 0.0, 0)


def test_base_sets_has_one_dqn_set():
    assert base_sets({"a": "dqn", "b": "dqn"}) == [("", {"dqn": 0.0})]
    with pytest.raises(ValueError, match="base temperature"):
        base_sets({"p": "ppo"})


# --- calibrate main -----------------------------------------------------------------


def log_onnx_run(mlflow_tmp, algo):
    """A run tagged `algo` (untagged if empty) logging a tiny ONNX model as onnx; returns its runs:/ URI."""
    import onnx

    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    path = export_onnx(net, mlflow_tmp / f"m-{algo}.onnx")
    with mlflow.start_run() as run:
        if algo:
            mlflow.set_tag("algo", algo)
        mlflow.onnx.log_model(onnx.load(str(path)), name="onnx", save_as_external_data=False)
    return f"runs:/{run.info.run_id}/onnx"


def fake_grid(monkeypatch, temperature_of):
    """Every model gives one trial at delay 0; verify_elo returns a fixed valid Elo."""

    def grid(models, n_points, workers=None, algos=None):
        algos = algos or {}
        return [Trial(n, 0, temperature_of[algos.get(n, "dqn")], 0.5, 0.5, 1000.0 + i, algo=algos.get(n, "dqn"))
                for i, n in enumerate(models)]

    monkeypatch.setattr(cal, "measure_grid", grid)
    monkeypatch.setattr(cal, "verify_elo", lambda *a, **k: cal.Verification(1000.0, True, 0, 0, 4, 4, 4, 4))


def test_calibrate_writes_one_set_of_tiers(mlflow_tmp, monkeypatch):
    uri = log_onnx_run(mlflow_tmp, "dqn")
    fake_grid(monkeypatch, {"dqn": 0.0})
    cal.main(["--model", f"d={uri}", "--points", "2", "--experiment", "test"])
    run = mlflow.search_runs(experiment_names=["test"], filter_string="tags.`mlflow.runName` LIKE '%-calibration'",
                             output_format="list")[0]
    chosen = json.loads(mlflow.artifacts.load_text(f"runs:/{run.info.run_id}/calibration/chosen.json"))
    assert {t["algo"] for t in chosen.values()} == {"dqn"}
    assert run.data.metrics["champion/elo"] == 1000.0
    assert run.data.params["algo.d"] == "dqn"


def test_calibrate_refuses_a_run_of_another_algo(mlflow_tmp, tmp_path):
    uri = log_onnx_run(mlflow_tmp, "ppo")
    web = tmp_path / "web"
    with pytest.raises(SystemExit):
        cal.main(["--model", f"p={uri}", "--points", "2", "--deploy", "--web-dir", str(web), "--first-champion"])
    assert not web.exists()


def test_model_algo_must_agree_with_the_tag_and_name_a_model(mlflow_tmp):
    uri = log_onnx_run(mlflow_tmp, "dqn")
    with pytest.raises(SystemExit):
        cal.main(["--model", f"p={uri}", "--model-algo", "p=ppo", "--points", "2"])
    with pytest.raises(SystemExit):
        cal.main(["--model", f"p={uri}", "--model-algo", "q=dqn", "--points", "2"])
    untagged = log_onnx_run(mlflow_tmp, "")
    with pytest.raises(SystemExit):  # no tag and no --model-algo
        cal.main(["--model", f"u={untagged}", "--points", "2"])


# --- web models and the champion match --------------------------------------------


def test_manifest_entry_uses_api_field_names(tmp_path):
    from volley_core import GAME_ID, NUM_ACTIONS
    from volley_core.constants import RULES_VERSION

    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    deploy_to_web(export_onnx(net, tmp_path / "m.onnx"), "m", "m", "hard", 1200.0, "test", tmp_path / "web",
                  0.1, 4, algo="dqn")
    (entry,) = json.loads((tmp_path / "web" / "manifest.json").read_text(encoding="utf-8"))["models"]
    assert set(entry) == {"game_id", "id", "name", "tagline", "character_key", "difficulty", "algo", "file", "layers", "elo",
                          "rules_version",
                          "obs_size", "num_actions", "frame_skip", "temperature", "reaction_delay"}
    assert (entry["game_id"], entry["rules_version"], entry["obs_size"], entry["num_actions"]) == (
        GAME_ID, RULES_VERSION, OBS_SIZE, NUM_ACTIONS)
    assert (entry["temperature"], entry["reaction_delay"]) == (0.1, 4)


def test_read_web_model_inverts_deploy_to_web(tmp_path):
    torch.manual_seed(0)
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    path = export_onnx(net, tmp_path / "m.onnx")
    deploy_to_web(path, "m", "m", "hard", 1200.0, "test", tmp_path / "web", 0.1, 4, algo="dqn")
    layers, entry = read_web_model("m", tmp_path / "web")
    import onnx

    expected = onnx_to_mlp(onnx.load(str(path)))
    assert all(np.array_equal(w, w2) and np.array_equal(b, b2) for (w, b), (w2, b2) in zip(layers, expected))
    spec = load_model_spec("m", "web:m", web_dir=tmp_path / "web")
    assert (spec.algo, spec.temperatures, spec.reaction_delay) == ("dqn", (0.1,), 4)
    with pytest.raises(ValueError):
        load_model_spec("m", "web:m", algo="ppo", web_dir=tmp_path / "web")


def test_play_game_is_reproducible_and_reports_caps():
    a, b = Player("a", random_layers(1), 1.0), Player("b", random_layers(2), 1.0)
    first = [play_game(a, b, seed=5, game=g) for g in range(4)]
    assert first == [play_game(a, b, seed=5, game=g) for g in range(4)]
    assert set(first) <= {0, 1}
    assert play_game(a, b, seed=5, game=0, max_frames=100) == CAPPED


# --- varied serves (volley-match only) ----------------------------------------------


def play_game_before_variation(a, b, seed, game, max_frames=MAX_FRAMES_PER_GAME):
    """play_game as it was before start variation; (outcome, final state hash)."""
    side_a = game % 2
    rng_a, rng_b = (np.random.default_rng(s) for s in np.random.SeedSequence([seed, game]).spawn(2))
    agent_a = cal.WebAgent(a.layers, a.temperature, a.reaction_delay, rng_a)
    agent_b = cal.WebAgent(b.layers, b.temperature, b.reaction_delay, rng_b)
    s = init(seed * 1000 + game)
    for _ in range(max_frames):
        if is_terminal(s):
            break
        ia = agent_a.next(s, side_a)
        ib = agent_b.next(s, 1 - side_a)
        if side_a == 0:
            step(s, ia, ib)
        else:
            step(s, ib, ia)
    outcome = CAPPED if not is_terminal(s) else int(winner(s) == side_a)
    return outcome, hash_state(s)


def play_recording(monkeypatch, *args, **kwargs):
    """play_game(*args, **kwargs) and the hash of the state it ended in."""
    states = []

    def recording_init(seed):
        states.append(init(seed))
        return states[-1]

    monkeypatch.setattr(compare, "init", recording_init)
    outcome = play_game(*args, **kwargs)
    monkeypatch.undo()
    return outcome, hash_state(states[0])


def test_play_game_without_variation_is_the_game_it_was(monkeypatch):
    a, b = Player("a", random_layers(1), 1.0), Player("b", random_layers(2), 1.0)
    for game, max_frames in ((0, MAX_FRAMES_PER_GAME), (1, MAX_FRAMES_PER_GAME), (2, 700)):
        assert play_recording(monkeypatch, a, b, 5, game, max_frames, 0) == \
            play_game_before_variation(a, b, 5, game, max_frames)


def test_varied_games_repeat_with_their_seed_and_differ_from_unvaried_ones(monkeypatch):
    a, b = Player("a", random_layers(1), 1.0), Player("b", random_layers(2), 1.0)
    for game in range(3):
        varied = play_recording(monkeypatch, a, b, 5, game, start_jitter=START_JITTER)
        assert varied == play_recording(monkeypatch, a, b, 5, game, start_jitter=START_JITTER)
        assert varied != play_recording(monkeypatch, a, b, 5, game, start_jitter=0)
    assert play_recording(monkeypatch, a, b, 5, 0, start_jitter=START_JITTER) != \
        play_recording(monkeypatch, a, b, 6, 0, start_jitter=START_JITTER)


def test_every_serve_of_a_varied_game_is_varied(monkeypatch):
    calls = []
    original = compare.vary_serve

    def spy(s, rng, jitter):
        assert s.phase == PHASE_PAUSE and s.timer == POINT_PAUSE_FRAMES  # before the serve starts
        original(s, rng, jitter)
        calls.append(s.copy())

    states = []
    monkeypatch.setattr(compare, "vary_serve", spy)
    monkeypatch.setattr(compare, "init", lambda seed: states.append(init(seed)) or states[-1])
    a, b = Player("a", random_layers(1), 1.0), Player("b", random_layers(2), 1.0)
    assert play_game(a, b, 5, 0, start_jitter=START_JITTER) in (0, 1)
    assert len(calls) == sum(states[0].score)  # one per point played, the first serve included
    for s in calls:
        for side, p in enumerate(s.players):
            assert abs(p.x - START_X[side]) <= START_JITTER
        assert abs(s.ball.x - START_X[s.server]) <= START_JITTER
    assert len({(s.players[0].x, s.players[1].x, s.ball.x) for s in calls}) > 1


class FixedDraws:
    def __init__(self, *values):
        self.values = list(values)

    def integers(self, lo, hi):
        v = self.values.pop(0)
        assert lo <= v < hi
        return v


@pytest.mark.parametrize("server", [0, 1])
@pytest.mark.parametrize("player_off,ball_off", [(-START_JITTER, START_JITTER), (START_JITTER, -START_JITTER),
                                                 (-START_JITTER, -START_JITTER), (START_JITTER, START_JITTER)])
def test_varied_serves_stay_real_game_states_the_server_can_reach(server, player_off, ball_off):
    s = init(3)
    s.server = server
    offsets = [player_off if side == server else -player_off for side in (0, 1)]
    vary_serve(s, FixedDraws(*offsets, ball_off), START_JITTER)
    for side, p in enumerate(s.players):
        lo = PLAYER_R if side == 0 else NET_X + NET_HALF_W + PLAYER_R
        hi = NET_X - NET_HALF_W - PLAYER_R if side == 0 else COURT_W - PLAYER_R
        assert lo <= p.x <= hi
    assert (s.ball.x < NET_X - NET_HALF_W - BALL_R) == (server == 0)
    assert BALL_R <= s.ball.x <= COURT_W - BALL_R
    # A server that walks to the ball touches it before it lands.
    for _ in range(POINT_PAUSE_FRAMES + 200):
        dx = s.ball.x - s.players[server].x
        move = IN_RIGHT if dx > PLAYER_SPEED else IN_LEFT if dx < -PLAYER_SPEED else 0
        events = step(s, *((move, 0) if server == 0 else (0, move)))
        if events & EV_HIT:
            assert s.touch_side == server
            return
        assert not events & EV_SCORE
    pytest.fail("the serve was never touched")


def test_match_cli_varies_serves_unless_turned_off(mlflow_tmp, monkeypatch, tmp_path):
    uri = log_onnx_run(mlflow_tmp, "dqn")
    torch.manual_seed(1)
    champ = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    deploy_to_web(export_onnx(champ, tmp_path / "c.onnx"), "volley-champion", "c", "champion", 1700.0, "t",
                  tmp_path / "web", algo="dqn", first_champion=True)
    monkeypatch.setattr(compare, "ProcessPoolExecutor", InProcessPool)
    seen = []

    def play(a, b, seed, game, max_frames, start_jitter=0):
        seen.append(start_jitter)
        return 1

    monkeypatch.setattr(compare, "play_game", play)
    base = ["--challenger", uri, "--games", "4", "--web-dir", str(tmp_path / "web"), "--experiment", "test",
            "--workers", "2"]
    compare.match_main(base + ["--run-name", "on"])
    assert set(seen) == {START_JITTER}
    seen.clear()
    compare.match_main(base + ["--run-name", "off", "--start-jitter", "0"])
    assert set(seen) == {0}
    runs = {r.info.run_name.split("-", 1)[1]: r for r in mlflow.search_runs(experiment_names=["test"], output_format="list")}
    assert runs["on"].data.params["start_jitter"] == str(START_JITTER)
    assert runs["off"].data.params["start_jitter"] == "0"
    with pytest.raises(SystemExit):
        compare.match_main(base + ["--start-jitter", str(START_JITTER + 1)])


def scripted_games(capped_games_by_seed, wins_of=lambda g: g % 3 != 0):
    def play(a, b, seed, game, max_frames, start_jitter=0):
        if game in capped_games_by_seed.get(seed, ()):
            return CAPPED
        return int(wins_of(game))

    return play


def test_head_to_head_leaves_out_capped_games_up_to_five_percent(monkeypatch):
    monkeypatch.setattr(compare, "ProcessPoolExecutor", InProcessPool)
    monkeypatch.setattr(compare, "play_game", scripted_games({7: {0}}))  # 1 of 20 is the allowance
    a, b = Player("a", random_layers(1)), Player("b", random_layers(2))
    r = head_to_head(a, b, n_games=20, seed=7, workers=2)
    wins = sum(1 for g in range(1, 20) if g % 3 != 0)
    assert r.valid and r.retries == 0 and r.capped == 1 and r.max_capped == 1
    assert (r.wins, r.losses) == (wins, 19 - wins)
    assert r.win_rate == pytest.approx(wins / 19)
    assert r.passed == (wins / 19 >= 0.55)


def test_head_to_head_replays_with_a_new_seed_when_too_many_games_cap(monkeypatch):
    monkeypatch.setattr(compare, "ProcessPoolExecutor", InProcessPool)
    monkeypatch.setattr(compare, "play_game", scripted_games({7: {0, 1}}))
    r = head_to_head(Player("a", random_layers(1)), Player("b", random_layers(2)), n_games=20, seed=7, workers=2)
    assert r.valid and r.retries == 1 and r.seed == 7 + RETRY_SEED_STEP
    assert r.capped == 0 and r.capped_total == 2


def test_head_to_head_is_invalid_when_every_attempt_caps(monkeypatch):
    monkeypatch.setattr(compare, "ProcessPoolExecutor", InProcessPool)
    many = {7 + k * RETRY_SEED_STEP: {0, 1} for k in range(3)}
    monkeypatch.setattr(compare, "play_game", scripted_games(many))
    r = head_to_head(Player("a", random_layers(1)), Player("b", random_layers(2)), n_games=20, seed=7, workers=2)
    assert not r.valid and not r.passed and math.isnan(r.win_rate)
    assert r.retries == 2 and r.capped_total == 6


def test_head_to_head_plays_every_game_once(monkeypatch):
    monkeypatch.setattr(compare, "ProcessPoolExecutor", InProcessPool)
    seen = []

    def play(a, b, seed, game, max_frames, start_jitter=0):
        seen.append(game)
        return 1

    monkeypatch.setattr(compare, "play_game", play)
    r = head_to_head(Player("a", random_layers(1)), Player("b", random_layers(2)), n_games=37, workers=3)
    assert sorted(seen) == list(range(37))
    assert r.wins == 37 and r.passed


def test_head_to_head_real_games_finish():
    r = head_to_head(Player("a", random_layers(1), 1.0), Player("b", random_layers(2), 1.0), n_games=4, workers=1)
    assert r.wins + r.losses + r.capped == 4


def test_match_cli_records_one_match_per_temperature(mlflow_tmp, monkeypatch, tmp_path):
    uri = log_onnx_run(mlflow_tmp, "dqn")
    torch.manual_seed(1)
    champ = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    deploy_to_web(export_onnx(champ, tmp_path / "c.onnx"), "volley-champion", "c", "champion", 1700.0, "t",
                  tmp_path / "web", algo="dqn", first_champion=True)
    monkeypatch.setattr(compare, "ProcessPoolExecutor", InProcessPool)
    monkeypatch.setattr(compare, "play_game", scripted_games({}))
    compare.match_main(["--challenger", uri, "--challenger-temperature", "0", "--challenger-temperature", "1",
                        "--games", "20", "--web-dir", str(tmp_path / "web"), "--experiment", "test", "--workers", "2"])
    run = mlflow.search_runs(experiment_names=["test"], output_format="list")[0]
    results = json.loads(mlflow.artifacts.load_text(f"runs:/{run.info.run_id}/match/results.json"))["results"]
    assert [r["temperature"] for r in results] == [0.0, 1.0]
    assert run.data.params["challenger_algo"] == "dqn"
    assert "t1/win_rate" in run.data.metrics


# --- champion replacement gate and registration order (PR #6 review) -------------------


def web_with_champion(tmp_path):
    """A web dir holding the four tiers, the champion a fixed tiny DQN."""
    web = tmp_path / "web"
    for i, tier in enumerate(TIERS):
        torch.manual_seed(100 + i)
        net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
        model_id, display = cal.TIER_WEB[tier]
        deploy_to_web(export_onnx(net, tmp_path / f"old-{tier}.onnx"), model_id, display, tier, 1000.0 + i,
                      "old", web, algo="dqn", first_champion=tier == "champion")
    return web


def bin_of(web, model_id="volley-champion"):
    """The .bin file the manifest names for `model_id`."""
    return web_file(read_web_model(model_id, web)[1], web)


def snapshot(web):
    return {f.name: f.read_bytes() for f in sorted(web.iterdir())}


def fake_gate(monkeypatch, web, candidate_elo, valid=True):
    """One knob-free trial per model; verify_elo gives the current champion 1700 and
    anything else `candidate_elo` (invalid when `valid` is False)."""
    from volley_ml.export import layers_sha256

    incumbent = layers_sha256(read_web_model("volley-champion", web)[0])

    def grid(models, n_points, workers=None, algos=None):
        return [Trial(n, 0, 0.0, 0.5, 0.5, 1000.0, algo=(algos or {}).get(n, "dqn")) for n in models]

    def verify(layers, delay, temperature, n_points, **kwargs):
        if layers_sha256(layers) == incumbent:
            return cal.Verification(1700.0, True, 0, 0, 4, 4, 4, 4)
        return cal.Verification(candidate_elo if valid else math.nan, valid, 2 * (not valid), 0, 4, 4, 4, 4)

    monkeypatch.setattr(cal, "measure_grid", grid)
    monkeypatch.setattr(cal, "verify_elo", verify)


def play_match(monkeypatch, uri, web, outcome=lambda g: 1):
    """A real volley-match record (scripted games) of `uri` against the web champion; its run id."""
    monkeypatch.setattr(compare, "ProcessPoolExecutor", InProcessPool)
    monkeypatch.setattr(compare, "play_game", lambda a, b, seed, game, max_frames, start_jitter=0: outcome(game))
    compare.match_main(["--challenger", uri, "--web-dir", str(web), "--experiment", "test", "--workers", "2",
                        "--run-name", "match"])
    return mlflow.search_runs(experiment_names=["test"], filter_string="tags.`mlflow.runName` LIKE '%-match'",
                              output_format="list")[0].info.run_id


def no_versions():
    return not mlflow.MlflowClient().search_model_versions("name='volley-agent'")


def test_deploy_keeps_the_current_champion_without_a_match(mlflow_tmp, monkeypatch, tmp_path):
    from volley_ml.tracking import REGISTERED_MODEL

    web = web_with_champion(tmp_path)
    before = snapshot(web)
    old_entry, old_easy = read_web_model("volley-champion", web)[1], bin_of(web, "volley-easy")
    uri = log_onnx_run(mlflow_tmp, "dqn")
    fake_gate(monkeypatch, web, 1800.0)
    cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web)])
    after = snapshot(web)
    assert read_web_model("volley-champion", web)[1] == old_entry
    assert bin_of(web, "volley-easy") != old_easy
    # The old files, the champion's included, are all still there.
    assert {n: after[n] for n in before if n != "manifest.json"} == {
        n: b for n, b in before.items() if n != "manifest.json"}
    client = mlflow.MlflowClient()
    assert client.get_model_version_by_alias(REGISTERED_MODEL, "easy")
    with pytest.raises(mlflow.exceptions.MlflowException):
        client.get_model_version_by_alias(REGISTERED_MODEL, "champion")


def test_deploy_replaces_the_champion_after_a_higher_elo_and_a_won_match(mlflow_tmp, monkeypatch, tmp_path):
    from volley_ml.export import layers_sha256
    from volley_ml.tracking import REGISTERED_MODEL

    web = web_with_champion(tmp_path)
    uri = log_onnx_run(mlflow_tmp, "dqn")
    match = play_match(monkeypatch, uri, web)
    fake_gate(monkeypatch, web, 1800.0)
    cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web), "--champion-match", match])
    candidate = load_model_spec("c", uri)
    assert layers_sha256(read_web_model("volley-champion", web)[0]) == layers_sha256(candidate.layers)
    assert mlflow.MlflowClient().get_model_version_by_alias(REGISTERED_MODEL, "champion")


@pytest.mark.parametrize("case", ["capped", "below_55", "lower_elo", "other_challenger", "too_few_games"])
def test_champion_stays_and_nothing_registers_unless_both_conditions_hold(mlflow_tmp, monkeypatch, tmp_path, case):
    web = web_with_champion(tmp_path)
    uri = log_onnx_run(mlflow_tmp, "dqn")
    outcome = {"capped": lambda g: CAPPED if g % 10 == 0 else 1,  # 40 of 400 capped, every attempt
               "below_55": lambda g: int(g % 2 == 0)}.get(case, lambda g: 1)
    played_by = log_onnx_run(mlflow_tmp, "dqn") if case == "other_challenger" else uri
    match = play_match(monkeypatch, played_by, web, outcome)
    if case == "too_few_games":
        compare.match_main(["--challenger", uri, "--web-dir", str(web), "--experiment", "test", "--workers", "2",
                            "--run-name", "short", "--games", "100"])
        match = mlflow.search_runs(experiment_names=["test"], filter_string="tags.`mlflow.runName` LIKE '%-short'",
                                   output_format="list")[0].info.run_id
    fake_gate(monkeypatch, web, 1600.0 if case == "lower_elo" else 1800.0)
    before = snapshot(web)
    with pytest.raises(ValueError):
        cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web),
                  "--champion-match", match])
    assert snapshot(web) == before
    assert no_versions()


def test_invalid_verification_registers_nothing(mlflow_tmp, monkeypatch, tmp_path):
    web = web_with_champion(tmp_path)
    uri = log_onnx_run(mlflow_tmp, "dqn")
    fake_gate(monkeypatch, web, 1800.0, valid=False)
    before = snapshot(web)
    with pytest.raises(ValueError, match="invalid verification"):
        cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web)])
    assert snapshot(web) == before
    assert no_versions()


def test_invalid_verification_registers_nothing_on_a_first_deploy(mlflow_tmp, monkeypatch, tmp_path):
    web = tmp_path / "empty-web"
    web.mkdir()
    uri = log_onnx_run(mlflow_tmp, "dqn")
    monkeypatch.setattr(cal, "measure_grid", lambda models, n, workers=None, algos=None: [
        Trial(m, 0, 0.0, 0.5, 0.5, 1000.0) for m in models])
    monkeypatch.setattr(cal, "verify_elo", lambda *a, **k: cal.Verification(math.nan, False, 2, 3, 1, 4, 4, 4))
    with pytest.raises(ValueError, match="invalid verification"):
        cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web), "--first-champion"])
    assert not list(web.iterdir())
    assert no_versions()


# --- every web write goes through export.publish_web_models (PR #6 reviews 2 and 3) ----


def candidate_onnx(tmp_path, seed=7):
    torch.manual_seed(seed)
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    return export_onnx(net, tmp_path / f"cand-{seed}.onnx")


def candidate_file(tmp_path, model_id):
    """The file name candidate_onnx() gets when it is written as `model_id`."""
    from volley_ml.export import prepare_web_model

    return prepare_web_model(candidate_onnx(tmp_path), model_id, "c", "hard", 1.0, "t", algo="dqn").file_name


def export_cli(path, web, *extra):
    from volley_ml import export

    export.main([str(path), "--name", "x", "--algo", "dqn", "--elo", "1000", "--web-dir", str(web), *extra])


def edit_champion(web, file=None, model_id=None, **fields):
    """Moves the champion's file to `file` (its entry follows, as the web app would
    load it), renames its id and/or sets other entry `fields` (e.g. temperature);
    the manifest stays valid."""
    path = web / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    (entry,) = [m for m in manifest["models"] if m["difficulty"] == "champion"]
    if file:
        (web / entry["file"].rsplit("/", 1)[-1]).rename(web / file)
        entry["file"] = f"/models/{file}"
    if model_id:
        entry["id"] = model_id
    entry.update(fields)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return entry


@pytest.mark.parametrize("args", [
    ("--id", "volley-champion", "--difficulty", "champion"),  # the review's reproduction
    ("--id", "volley-champion", "--difficulty", "hard"),
    ("--id", "another", "--difficulty", "champion"),
    ("--id", "volley-champion", "--difficulty", "champion", "--first-champion"),
    # review 3: a relative id and another case named the champion's file past the name checks
    ("--id", "./volley-champion", "--difficulty", "normal"),
    ("--id", "VOLLEY-CHAMPION", "--difficulty", "normal"),
    ("--id", "Volley-Champion", "--difficulty", "hard"),
    ("--id", "../web/volley-champion", "--difficulty", "normal"),
])
def test_export_cannot_write_over_the_champion(mlflow_tmp, tmp_path, args):
    web = web_with_champion(tmp_path)
    before = snapshot(web)
    with pytest.raises(SystemExit):
        export_cli(candidate_onnx(tmp_path), web, *args)
    assert snapshot(web) == before


def test_export_cannot_write_over_a_champion_under_another_id_or_file(mlflow_tmp, tmp_path):
    web = web_with_champion(tmp_path)
    edit_champion(web, file="cached-champion.bin", model_id="cached-champion")
    before = snapshot(web)
    for args in (("--id", "cached-champion", "--difficulty", "hard"),
                 ("--id", "volley-champion", "--difficulty", "hard")):
        with pytest.raises(SystemExit):
            export_cli(candidate_onnx(tmp_path), web, *args)
        assert snapshot(web) == before


def test_a_write_onto_the_champions_file_is_a_champion_write_whatever_the_id(tmp_path):
    """Only the file says it: the champion keeps its id, its file has the name the write would take."""
    from volley_ml.export import ChampionGuardError

    web = web_with_champion(tmp_path)
    edit_champion(web, file=candidate_file(tmp_path, "cached"))
    before = snapshot(web)
    with pytest.raises(ChampionGuardError):
        deploy_to_web(candidate_onnx(tmp_path), "cached", "c", "hard", 1.0, "t", web, algo="dqn")
    assert snapshot(web) == before


def test_a_write_under_the_champions_id_is_a_champion_write_whatever_the_file(tmp_path):
    """The manifest entry would be replaced even though the file differs."""
    from volley_ml.export import ChampionGuardError

    web = web_with_champion(tmp_path)
    edit_champion(web, file="cached.bin", model_id="old-champ")
    before = snapshot(web)
    for model_id in ("old-champ",):
        with pytest.raises(ChampionGuardError):
            deploy_to_web(candidate_onnx(tmp_path), model_id, "c", "hard", 1.0, "t", web, algo="dqn")
    assert snapshot(web) == before


def test_a_champion_file_in_another_case_is_the_same_file_where_the_disk_says_so(tmp_path):
    from volley_ml.export import ChampionGuardError

    web = web_with_champion(tmp_path)
    name = candidate_file(tmp_path, "cached-champion")
    edit_champion(web, file=name.title())
    before = snapshot(web)
    if (web / name).exists():  # a case-insensitive file system (Windows, macOS)
        with pytest.raises(ChampionGuardError):
            deploy_to_web(candidate_onnx(tmp_path), "cached-champion", "c", "hard", 1.0, "t", web, algo="dqn")
        assert snapshot(web) == before
    else:  # two different files: an ordinary write
        deploy_to_web(candidate_onnx(tmp_path), "cached-champion", "c", "hard", 1.0, "t", web, algo="dqn")
        assert snapshot(web)[name.title()] == before[name.title()]


@pytest.mark.parametrize("model_id", ["./volley-champion", "VOLLEY-CHAMPION", "../outside", "a/b", "a\\b",
                                      "a.b", "", "-a", "a--b", "volley_easy"])
def test_model_ids_are_plain_lower_case_file_names(tmp_path, model_id):
    from volley_ml.export import check_model_id

    with pytest.raises(ValueError, match="model id"):
        check_model_id(model_id)
    web = tmp_path / "web"
    with pytest.raises(ValueError, match="model id"):
        deploy_to_web(candidate_onnx(tmp_path), model_id, "c", "easy", 1.0, "t", web, algo="dqn")
    assert not web.exists() and not (tmp_path / "outside.bin").exists()
    assert check_model_id("volley-easy2") == "volley-easy2"


def test_export_writes_other_tiers_and_a_first_champion_only_when_asked(mlflow_tmp, tmp_path):
    web = web_with_champion(tmp_path)
    before = snapshot(web)
    export_cli(candidate_onnx(tmp_path), web, "--id", "volley-easy", "--difficulty", "easy")
    after = snapshot(web)
    assert len(after) == len(before) + 1  # the new easy file; the old one stays
    assert {n: after[n] for n in before if n != "manifest.json"} == {
        n: b for n, b in before.items() if n != "manifest.json"}
    empty = tmp_path / "empty"
    with pytest.raises(SystemExit):
        export_cli(candidate_onnx(tmp_path), empty, "--id", "volley-champion", "--difficulty", "champion")
    assert not (empty / "manifest.json").exists()
    export_cli(candidate_onnx(tmp_path), empty, "--id", "volley-champion", "--difficulty", "champion",
               "--first-champion")
    assert read_web_model("volley-champion", empty)[1]["difficulty"] == "champion"


def test_publish_decides_from_the_folder_it_writes(tmp_path):
    """Review 3: a first-champion decision for an empty folder A must not let B's
    champion be replaced. Nothing is handed over: each write judges its own target."""
    from volley_ml.export import (ChampionGuardError, champion_identity, layers_sha256, prepare_web_model,
                                  publish_web_models, read_champion)

    empty_a = tmp_path / "a"
    empty_a.mkdir()
    (tmp_path / "b").mkdir()
    web_b = web_with_champion(tmp_path / "b")
    before = snapshot(web_b)
    champ = prepare_web_model(candidate_onnx(tmp_path), "volley-champion", "c", "champion", 1.0, "t", algo="dqn")
    with pytest.raises(ChampionGuardError):
        deploy_to_web(candidate_onnx(tmp_path), "volley-champion", "c", "champion", 1.0, "t", web_b, algo="dqn",
                      first_champion=True)
    with pytest.raises(ChampionGuardError):
        publish_web_models(web_b, [champ], champion="first")
    # An incumbent checked elsewhere (A's champion) does not open B either.
    publish_web_models(empty_a, [champ], champion="first")
    a_id = champion_identity(*read_champion(empty_a))
    with pytest.raises(ChampionGuardError):
        publish_web_models(web_b, [champ], champion="replace", incumbent_id=a_id)
    assert snapshot(web_b) == before
    # The incumbent of B itself does.
    b_id = champion_identity(*read_champion(web_b))
    publish_web_models(web_b, [champ], champion="replace", incumbent_id=b_id)
    assert layers_sha256(read_web_model("volley-champion", web_b)[0]) == layers_sha256(champ.layers)


def test_publish_refuses_when_the_champion_changed_after_the_gate(tmp_path):
    from volley_ml.export import ChampionGuardError, champion_identity, prepare_web_model, publish_web_models

    web = web_with_champion(tmp_path)
    checked = champion_identity(*read_web_model("volley-champion", web))
    bin_of(web).write_bytes(bin_of(web, "volley-easy").read_bytes())
    changed = snapshot(web)
    champ = prepare_web_model(candidate_onnx(tmp_path), "volley-champion", "c", "champion", 1.0, "t", algo="dqn")
    with pytest.raises(ChampionGuardError):
        publish_web_models(web, [champ], champion="replace", incumbent_id=checked)
    assert snapshot(web) == changed


def test_deploy_keeps_a_champion_whose_file_has_another_name(mlflow_tmp, monkeypatch, tmp_path):
    web = web_with_champion(tmp_path)
    entry = edit_champion(web, file="cached-champion.bin")
    kept = (web / "cached-champion.bin").read_bytes()
    uri = log_onnx_run(mlflow_tmp, "dqn")
    fake_gate(monkeypatch, web, 1800.0)
    cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web)])
    after = snapshot(web)
    assert after["cached-champion.bin"] == kept and bin_of(web).name == "cached-champion.bin"
    assert read_web_model("volley-champion", web)[1] == entry
    assert load_model_spec("champion", "web:volley-champion", web_dir=web).layers is not None


def break_manifest(web):
    (web / "manifest.json").write_text("{not json", encoding="utf-8")


def truncate_champion(web):
    path = bin_of(web)
    path.write_bytes(path.read_bytes()[:-8])


def lose_champion_file(web):
    bin_of(web).unlink()


def duplicate_champion(web):
    path = web / "manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["models"].append({**manifest["models"][-1], "id": "second"})
    path.write_text(json.dumps(manifest), encoding="utf-8")


@pytest.mark.parametrize("damage", [break_manifest, truncate_champion, lose_champion_file, duplicate_champion])
@pytest.mark.parametrize("flags", [(), ("--first-champion",)])
def test_deploy_stops_when_the_current_champion_cannot_be_verified(mlflow_tmp, monkeypatch, tmp_path, damage, flags):
    web = web_with_champion(tmp_path)
    damage(web)
    before = snapshot(web)
    uri = log_onnx_run(mlflow_tmp, "dqn")
    monkeypatch.setattr(cal, "measure_grid", lambda models, n, workers=None, algos=None: [
        Trial(m, 0, 0.0, 0.5, 0.5, 1000.0) for m in models])
    monkeypatch.setattr(cal, "verify_elo", lambda *a, **k: cal.Verification(1000.0, True, 0, 0, 4, 4, 4, 4))
    with pytest.raises(SystemExit):
        cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web), *flags])
    assert snapshot(web) == before
    assert no_versions()


def test_deploy_stops_if_the_champion_cannot_be_verified_after_measuring(mlflow_tmp, monkeypatch, tmp_path):
    """The check before writing is not only the early one: damage during the measurement is caught too."""
    from volley_ml.export import ChampionGuardError

    web = web_with_champion(tmp_path)
    uri = log_onnx_run(mlflow_tmp, "dqn")

    def grid(models, n_points, workers=None, algos=None):
        truncate_champion(web)
        return [Trial(m, 0, 0.0, 0.5, 0.5, 1000.0) for m in models]

    monkeypatch.setattr(cal, "measure_grid", grid)
    monkeypatch.setattr(cal, "verify_elo", lambda *a, **k: cal.Verification(1000.0, True, 0, 0, 4, 4, 4, 4))
    with pytest.raises(ChampionGuardError):
        cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web)])
    assert no_versions()


def test_first_deploy_needs_the_flag_and_no_champion(mlflow_tmp, monkeypatch, tmp_path):
    uri = log_onnx_run(mlflow_tmp, "dqn")
    fake_grid(monkeypatch, {"dqn": 0.0})
    web = tmp_path / "empty-web"
    with pytest.raises(SystemExit):
        cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web)])
    assert not web.exists() and no_versions()
    cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web), "--first-champion"])
    assert read_web_model("volley-champion", web)[1]["difficulty"] == "champion"
    before = snapshot(web)
    with pytest.raises(SystemExit):
        cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web), "--first-champion"])
    assert snapshot(web) == before


def test_deploy_tiers_judges_the_target_folder(tmp_path):
    from volley_ml.export import ChampionGuardError, champion_identity

    web = web_with_champion(tmp_path)
    before = snapshot(web)
    chosen = {tier: Trial("m", 0, 0.0, 0.5, 0.5, 1000.0) for tier in TIERS}
    onnx_files = {"m": candidate_onnx(tmp_path)}
    with pytest.raises(ChampionGuardError):  # a first champion where there is one
        cal.deploy_tiers(chosen, {"m": "x"}, onnx_files, web, first_champion=True)
    (tmp_path / "other").mkdir()
    other = web_with_champion(tmp_path / "other")
    bin_of(other).write_bytes(bin_of(other, "volley-easy").read_bytes())  # another champion
    wrong = champion_identity(*read_web_model("volley-champion", other))
    with pytest.raises(ChampionGuardError):
        cal.deploy_tiers(chosen, {"m": "x"}, onnx_files, web, incumbent_id=wrong)
    without_champion = {t: v for t, v in chosen.items() if t != "champion"}
    with pytest.raises(ChampionGuardError):
        cal.deploy_tiers(without_champion, {"m": "x"}, onnx_files, web, incumbent_id=wrong)
    assert snapshot(web) == before
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".web-")]


# --- damaged folders, one deploy at a time, decided before registering (PR #6 review 4) ---


def drop_manifest(web):
    (web / "manifest.json").unlink()


def empty_manifest(web):
    (web / "manifest.json").write_text('{"models": []}', encoding="utf-8")


def only_the_champion_file(web):
    champion = bin_of(web)
    for f in web.iterdir():
        if f != champion:
            f.unlink()


def only_an_unversioned_champion_file(web):
    champion = bin_of(web)
    only_the_champion_file(web)
    champion.rename(web / "volley-champion.bin")
    (web / "manifest.json").write_text('{"models": []}', encoding="utf-8")


@pytest.mark.parametrize("damage", [drop_manifest, empty_manifest, only_the_champion_file,
                                    only_an_unversioned_champion_file])
def test_a_champion_file_without_its_entry_stops_every_deploy(mlflow_tmp, monkeypatch, tmp_path, damage):
    from volley_ml.export import ChampionGuardError

    web = web_with_champion(tmp_path)
    damage(web)
    before = snapshot(web)
    with pytest.raises(SystemExit):  # the review's reproduction
        export_cli(candidate_onnx(tmp_path), web, "--id", "volley-champion", "--difficulty", "champion",
                   "--first-champion")
    with pytest.raises(SystemExit):
        export_cli(candidate_onnx(tmp_path), web, "--id", "volley-easy", "--difficulty", "easy")
    chosen = {tier: Trial("m", 0, 0.0, 0.5, 0.5, 1000.0) for tier in TIERS}
    with pytest.raises(ChampionGuardError):
        cal.deploy_tiers(chosen, {"m": "x"}, {"m": candidate_onnx(tmp_path)}, web, first_champion=True)
    uri = log_onnx_run(mlflow_tmp, "dqn")
    fake_grid(monkeypatch, {"dqn": 0.0})
    with pytest.raises(SystemExit):
        cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web), "--first-champion"])
    assert snapshot(web) == before
    assert no_versions()


def test_overlapping_deploys_to_one_folder_do_not_interleave(tmp_path, monkeypatch):
    """The review's reproduction: set deploy A pauses after its final decision, at the
    move; single deploy B to the same folder runs meanwhile. B is refused, A completes."""
    from volley_ml import export
    from volley_ml.export import WebLockError, layers_sha256

    web = tmp_path / "web"
    chosen = {tier: Trial("m", 0, 0.0, 0.5, 0.5, 1000.0) for tier in TIERS}
    a_onnx = candidate_onnx(tmp_path, seed=1)
    real_move, seen = export._move_in, []

    def move_after_b(staging, web_dir):
        with pytest.raises(WebLockError) as e:
            deploy_to_web(candidate_onnx(tmp_path, seed=2), "volley-champion", "b", "champion", 1.0, "t", web,
                          algo="dqn", first_champion=True)
        seen.append(str(e.value))
        return real_move(staging, web_dir)

    monkeypatch.setattr(export, "_move_in", move_after_b)
    cal.deploy_tiers(chosen, {"m": "x"}, {"m": a_onnx}, web, first_champion=True)
    assert len(seen) == 1 and "delete" in seen[0] and ".web.deploy.lock" in seen[0]
    a_layers = export.prepare_web_model(a_onnx, "volley-champion", "a", "champion", 1.0, "t", algo="dqn").layers
    assert layers_sha256(read_web_model("volley-champion", web)[0]) == layers_sha256(a_layers)
    assert not (tmp_path / ".web.deploy.lock").exists()


def test_a_held_or_left_lock_refuses_export_and_calibrate(mlflow_tmp, monkeypatch, tmp_path):
    from volley_ml.export import WebLockError, web_lock

    web = web_with_champion(tmp_path)
    before = snapshot(web)
    uri = log_onnx_run(mlflow_tmp, "dqn")
    fake_gate(monkeypatch, web, 1800.0)
    with web_lock(web):
        with pytest.raises(SystemExit):
            export_cli(candidate_onnx(tmp_path), web, "--id", "volley-easy", "--difficulty", "easy")
        with pytest.raises(WebLockError, match="delete"):
            cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web)])
    assert snapshot(web) == before and no_versions()
    # A lock file a crashed deploy left behind blocks until it is deleted by hand.
    lock = tmp_path / ".web.deploy.lock"
    lock.write_text("pid 1 at earlier", encoding="utf-8")
    with pytest.raises(WebLockError, match="pid 1 at earlier"):
        deploy_to_web(candidate_onnx(tmp_path), "volley-easy", "e", "easy", 1.0, "t", web, algo="dqn")
    assert snapshot(web) == before and lock.exists()
    lock.unlink()
    deploy_to_web(candidate_onnx(tmp_path), "volley-easy", "e", "easy", 1.0, "t", web, algo="dqn")
    assert not lock.exists()


def test_a_champion_changed_during_the_match_check_registers_nothing(mlflow_tmp, monkeypatch, tmp_path):
    """The review's reproduction: the champion's weights change while the match is
    checked. The deploy is refused before a registry version exists."""
    from volley_ml.export import ChampionGuardError

    web = web_with_champion(tmp_path)
    uri = log_onnx_run(mlflow_tmp, "dqn")
    match = play_match(monkeypatch, uri, web)
    fake_gate(monkeypatch, web, 1800.0)
    real_check = cal.check_champion_match

    def check_then_change(*args, **kwargs):
        r = real_check(*args, **kwargs)
        bin_of(web).write_bytes(bin_of(web, "volley-easy").read_bytes())
        return r

    monkeypatch.setattr(cal, "check_champion_match", check_then_change)
    with pytest.raises(ChampionGuardError):
        cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web), "--champion-match", match])
    assert bin_of(web).read_bytes() == bin_of(web, "volley-easy").read_bytes()  # only the outside change
    assert no_versions()


# --- lock file errors and one champion identity (PR #6 review 5) -----------------------


def test_champion_identity_covers_the_weights_and_every_play_knob(tmp_path):
    from volley_ml.export import champion_identity

    web = web_with_champion(tmp_path)
    layers, entry = read_web_model("volley-champion", web)
    base = champion_identity(layers, entry)
    assert base == champion_identity(layers, {**entry, "temperature": 0, "elo": 1, "name": "other"})
    for change in ({"temperature": 1.0}, {"reaction_delay": 3}, {"frame_skip": 2}):
        assert champion_identity(layers, {**entry, **change}) != base, change
    other = read_web_model("volley-easy", web)[0]
    assert champion_identity(other, entry) != base
    for broken in ({"temperature": None}, {"reaction_delay": 1.5}, {"frame_skip": 0}, {"algo": "ppo"}, {"algo": "sac"}):
        with pytest.raises(ValueError):
            champion_identity(layers, {**entry, **broken})
    with pytest.raises(ValueError):
        champion_identity(layers, {k: v for k, v in entry.items() if k != "reaction_delay"})


def test_publish_refuses_the_checked_weights_put_back_at_another_temperature(tmp_path):
    """The review's reproduction at the final decision: the match was played against
    the champion at temperature 1; meanwhile the same weights were deployed at 0."""
    from volley_ml.export import ChampionGuardError, champion_identity, prepare_web_model, publish_web_models

    web = web_with_champion(tmp_path)
    edit_champion(web, temperature=1.0)
    recorded = champion_identity(*read_web_model("volley-champion", web))
    edit_champion(web, temperature=0.0)  # same weights, other knob
    changed = snapshot(web)
    champ = prepare_web_model(candidate_onnx(tmp_path), "volley-champion", "c", "champion", 1.0, "t", algo="dqn")
    with pytest.raises(ChampionGuardError, match="temperature"):
        publish_web_models(web, [champ], champion="replace", incumbent_id=recorded)
    chosen = {tier: Trial("m", 0, 0.0, 0.5, 0.5, 1000.0) for tier in TIERS if tier != "champion"}
    with pytest.raises(ChampionGuardError):  # a kept champion is held to the same identity
        cal.deploy_tiers(chosen, {"m": "x"}, {"m": candidate_onnx(tmp_path)}, web, incumbent_id=recorded)
    assert snapshot(web) == changed


def test_a_champion_redeployed_at_another_temperature_during_the_check_registers_nothing(
        mlflow_tmp, monkeypatch, tmp_path):
    """The review's reproduction end to end: calibrate A checked a match played against
    the champion at temperature 1; B puts the same weights back at temperature 0 before
    A takes the lock. A is refused under the lock and registers nothing."""
    from volley_ml.export import ChampionGuardError

    web = web_with_champion(tmp_path)
    edit_champion(web, temperature=1.0)
    uri = log_onnx_run(mlflow_tmp, "dqn")
    match = play_match(monkeypatch, uri, web)
    fake_gate(monkeypatch, web, 1800.0)
    real_check = cal.check_champion_match

    def check_then_redeploy(*args, **kwargs):
        r = real_check(*args, **kwargs)
        edit_champion(web, temperature=0.0)
        return r

    monkeypatch.setattr(cal, "check_champion_match", check_then_redeploy)
    with pytest.raises(ChampionGuardError, match="not the one the replacement gate checked"):
        cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web), "--champion-match", match])
    champion = read_web_model("volley-champion", web)[1]
    assert champion["temperature"] == 0.0 and champion["elo"] == 1000 + TIERS.index("champion")  # the old one
    assert no_versions()


def test_a_match_against_other_champion_knobs_is_refused_at_the_check(mlflow_tmp, monkeypatch, tmp_path):
    web = web_with_champion(tmp_path)
    edit_champion(web, temperature=1.0)
    uri = log_onnx_run(mlflow_tmp, "dqn")
    monkeypatch.setattr(compare, "ProcessPoolExecutor", InProcessPool)
    monkeypatch.setattr(compare, "play_game", lambda a, b, seed, game, max_frames, start_jitter=0: 1)
    compare.match_main(["--challenger", uri, "--web-dir", str(web), "--experiment", "test", "--workers", "2",
                        "--run-name", "match", "--champion-temperature", "0"])
    match = mlflow.search_runs(experiment_names=["test"], output_format="list")[0].info.run_id
    fake_gate(monkeypatch, web, 1800.0)
    before = snapshot(web)
    with pytest.raises(ValueError, match="as it plays"):
        cal.main(["--model", f"c={uri}", "--points", "2", "--deploy", "--web-dir", str(web), "--champion-match", match])
    assert snapshot(web) == before and no_versions()


def failing_fdopen(monkeypatch, fail_open):
    """os.fdopen whose file fails on write (disk full), or that fails itself."""
    import errno
    import os

    real = os.fdopen

    def fdopen(fd, *args, **kwargs):
        if fail_open:
            raise OSError(errno.EMFILE, "Too many open files")
        f = real(fd, *args, **kwargs)

        def write(_):
            raise OSError(errno.ENOSPC, "No space left on device")

        f.write = write
        return f

    monkeypatch.setattr(os, "fdopen", fdopen)


@pytest.mark.parametrize("fail_open", [False, True])
def test_a_lock_whose_holder_line_cannot_be_written_is_removed(tmp_path, monkeypatch, fail_open):
    from volley_ml.export import web_lock

    web = web_with_champion(tmp_path)
    before = snapshot(web)
    lock = tmp_path / ".web.deploy.lock"
    with monkeypatch.context() as m:
        failing_fdopen(m, fail_open)
        with pytest.raises(OSError):
            deploy_to_web(candidate_onnx(tmp_path), "volley-easy", "e", "easy", 1.0, "t", web, algo="dqn")
        with pytest.raises(OSError), web_lock(web):
            pass
    assert not lock.exists()
    assert snapshot(web) == before
    deploy_to_web(candidate_onnx(tmp_path), "volley-easy", "e", "easy", 1.0, "t", web, algo="dqn")
    assert not lock.exists()


def test_reading_a_lock_holder_closes_its_handle(tmp_path, monkeypatch):
    """An open handle on the lock file keeps Windows from deleting it."""
    import builtins

    from volley_ml import export
    from volley_ml.export import WebLockError, web_lock

    web = web_with_champion(tmp_path)
    opened = []

    def tracking_open(*args, **kwargs):
        f = builtins.open(*args, **kwargs)
        opened.append(f)
        return f

    monkeypatch.setattr(export, "open", tracking_open, raising=False)
    with web_lock(web):
        with pytest.raises(WebLockError):  # reads the holder line of the held lock
            deploy_to_web(candidate_onnx(tmp_path), "volley-easy", "e", "easy", 1.0, "t", web, algo="dqn")
        assert opened and all(f.closed for f in opened)
    assert all(f.closed for f in opened)
    assert not (tmp_path / ".web.deploy.lock").exists()


def test_a_lock_that_cannot_be_removed_is_reported_with_its_path(tmp_path, monkeypatch):
    import pathlib

    from volley_ml.export import WebLockError, web_lock

    web = web_with_champion(tmp_path)
    lock = tmp_path / ".web.deploy.lock"
    real_unlink = pathlib.Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name.endswith(".deploy.lock"):
            raise PermissionError(13, "The process cannot access the file because it is being used")
        return real_unlink(self, *args, **kwargs)

    with monkeypatch.context() as m:
        m.setattr(pathlib.Path, "unlink", unlink)
        with pytest.raises(WebLockError) as e, web_lock(web):
            pass
        assert str(lock) in str(e.value) and "by hand" in str(e.value)
    # A failed deploy keeps its own error; the lock problem is added to it.
    real_unlink(lock)
    with monkeypatch.context() as m:
        m.setattr(pathlib.Path, "unlink", unlink)
        with pytest.raises(RuntimeError, match="deploy failed") as e, web_lock(web):
            raise RuntimeError("deploy failed")
        assert any(str(lock) in n and "by hand" in n for n in e.value.__notes__)
    # The lock left behind refuses the next deploy until it is deleted.
    with pytest.raises(WebLockError, match="delete"):
        deploy_to_web(candidate_onnx(tmp_path), "volley-easy", "e", "easy", 1.0, "t", web, algo="dqn")
    real_unlink(lock)
    deploy_to_web(candidate_onnx(tmp_path), "volley-easy", "e", "easy", 1.0, "t", web, algo="dqn")
    assert not lock.exists()
