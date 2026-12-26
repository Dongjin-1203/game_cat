"""Evaluations that cannot decide every requested rally."""

import re
import json
import math
from pathlib import Path

import mlflow
import numpy as np
import pytest
from stable_baselines3.common.vec_env import DummyVecEnv
from volley_core import BOT_STRONG, BOT_WEAK, OBS_SIZE

from volley_ml import evaluate
from volley_ml.calibrate import (
    Trial,
    calibrate,
    choose_tiers,
    deploy_tiers,
    measure,
    pick,
    play_vs_bot,
    verify_elo,
)
from volley_ml.dqn import DoubleDQN
from volley_ml.env import VolleyEnv
from volley_ml.evaluate import RETRY_SEED_STEP, MatchResult, evaluate_policy, play_points
from volley_ml.opponents import RuleBotOpponent
from volley_ml.train import MlflowCallback


def random_layers(seed=0, hidden=16):
    rng = np.random.default_rng(seed)
    return [
        (rng.normal(size=(hidden, OBS_SIZE)).astype(np.float32), rng.normal(size=hidden).astype(np.float32)),
        (rng.normal(size=(9, hidden)).astype(np.float32), rng.normal(size=9).astype(np.float32)),
    ]


def idle(_obs):
    return 0


# --- play_points / evaluate_policy -------------------------------------------------


def test_result_without_requested_rallies_is_not_complete():
    assert not MatchResult("bot-weak", 0, 0, 0, 0).complete
    assert not MatchResult("bot-weak", 3, 2).complete  # nothing requested
    assert MatchResult("bot-weak", 3, 2, 5, 0).complete


def test_zero_rallies_are_rejected_at_every_entry_point():
    with pytest.raises(ValueError):
        evaluate_policy(lambda s: idle, n_points=0)
    with pytest.raises(ValueError):
        measure("m", random_layers(), 0, 0.0, n_points=0, seed=1)
    with pytest.raises(ValueError):
        verify_elo(random_layers(), 0, 0.0, n_points=0, seeds=(1,), workers=1)
    with pytest.raises(ValueError):
        calibrate({"a": random_layers()}, n_points=0, workers=1, delays=(0,), temperatures=(0.0,))
    assert not play_points(idle, RuleBotOpponent(BOT_WEAK), n_points=0).complete


@pytest.mark.parametrize("module, argv", [("train", ["--eval-points", "0"]), ("calibrate", ["--model", "a=x", "--points", "0"]),
                                          ("evaluate", ["m.zip", "--points", "0"])])
def test_cli_rejects_zero_rallies(module, argv, monkeypatch, capsys):
    import importlib
    import sys

    mod = importlib.import_module(f"volley_ml.{module}")
    monkeypatch.setattr(sys, "argv", ["prog", *argv])
    with pytest.raises(SystemExit):
        mod.main()
    assert "must be positive" in capsys.readouterr().err


def test_play_points_reports_an_exhausted_budget():
    r = play_points(idle, RuleBotOpponent(BOT_WEAK), n_points=5, max_decisions=3)
    assert (r.points_requested, r.capped_games) == (5, 1)
    assert r.points < 5 and not r.complete
    full = play_points(idle, RuleBotOpponent(BOT_WEAK), n_points=5)
    assert full.complete and full.points == 5


def test_incomplete_evaluation_is_retried_then_invalid():
    seeds = []

    def make_policy(seed):
        seeds.append(seed)
        return idle

    m = evaluate_policy(make_policy, n_points=5, seed=100, max_decisions=3)
    assert seeds == [100, 100 + RETRY_SEED_STEP, 100 + 2 * RETRY_SEED_STEP]
    assert m["eval/valid"] == 0 and m["eval/retries"] == 2
    assert "eval/elo" not in m and "eval/bot_weak/point_share" not in m
    assert m["eval/bot_weak/points_requested"] == 5 and m["eval/bot_weak/points"] < 5


def test_retry_that_completes_is_valid(monkeypatch):
    real = evaluate.play_points
    calls = []

    def flaky(policy, opponent, n_points, seed, max_decisions):
        calls.append(seed)
        r = real(policy, opponent, n_points, seed, max_decisions)
        if len(calls) <= 2:  # both bots of the first attempt fall short
            return MatchResult(r.opponent, 0, 1, n_points, 1)
        return r

    monkeypatch.setattr(evaluate, "play_points", flaky)
    m = evaluate_policy(lambda s: idle, n_points=4, seed=0)
    assert m["eval/valid"] == 1 and m["eval/retries"] == 1
    assert m["eval/elo"] < 800 and m["eval/bot_weak/points"] == 4
    assert calls[2] == RETRY_SEED_STEP


# --- calibrate --------------------------------------------------------------------


def test_play_vs_bot_returns_at_the_first_capped_game():
    # 2000 frames decide a few rallies but never a whole game: the old loop
    # dropped the game and started another, forever if none could finish.
    r = play_vs_bot(random_layers(), 0.0, 0, BOT_STRONG, n_points=100, seed=3, max_frames_per_game=2000)
    assert r.capped_games == 1 and not r.complete
    assert 0 < r.points < 15
    assert r.points_requested == 100


def test_play_vs_bot_counts_no_cap_normally():
    r = play_vs_bot(random_layers(), 0.1, 2, BOT_WEAK, n_points=6, seed=3)
    assert r.complete and r.capped_games == 0


def test_measure_marks_capped_trials_invalid():
    t = measure("m", random_layers(), 0, 0.0, n_points=20, seed=1, max_frames_per_game=300)
    assert not t.valid and math.isnan(t.elo)
    assert t.retries == 2 and t.capped_games >= 3


def test_pick_and_champion_skip_invalid_trials():
    invalid = Trial("m", 0, 0.0, 0.5, 0.5, 1100.0, valid=False)
    trials = [
        invalid,
        Trial("m", 6, 0.0, 0, 0, 1060.0),
        Trial("m", 0, 0.0, 0, 0, 2000.0, valid=False),
        Trial("m", 0, 0.0, 0, 0, 1300.0),
        Trial("m", 8, 0.0, 0, 0, 950.0),
    ]
    assert pick(trials, 1100) is not invalid
    assert pick(trials, 1100).elo == 1060.0
    chosen = choose_tiers(trials)
    assert chosen["champion"].elo == 1300.0
    assert all(t.valid for t in chosen.values())


def test_tier_without_valid_trial_is_an_error():
    with pytest.raises(ValueError):
        pick([Trial("m", 0, 0.0, 0, 0, 1100.0, valid=False)], 1100)
    only_knobs = [Trial("m", 4, 0.0, 0, 0, 1100.0), Trial("m", 0, 0.0, 0, 0, 1500.0, valid=False)]
    with pytest.raises(ValueError, match="champion"):
        choose_tiers(only_knobs)


def test_verify_elo_is_invalid_when_games_are_capped():
    v = verify_elo(random_layers(2), 0, 0.0, n_points=20, seeds=(1,), workers=1, max_frames_per_game=300)
    assert not v.valid and math.isnan(v.elo)
    assert v.retries == 2 and v.capped_games >= 3


def test_verify_elo_valid_run():
    v = verify_elo(random_layers(2), 2, 0.1, n_points=4, seeds=(1, 2), workers=1)
    assert v.valid and v.retries == 0 and v.capped_games == 0
    assert v.weak_points == v.weak_points_requested == 8
    assert v.strong_points == v.strong_points_requested == 8


def test_verify_elo_reads_an_iterator_of_seeds_once():
    # An iterator used to run out on the weak bot, leaving the strong bot 0/0
    # while the Elo still came out finite and valid.
    fixed = verify_elo(random_layers(2), 2, 0.1, n_points=4, seeds=(1, 2), workers=1)
    once = verify_elo(random_layers(2), 2, 0.1, n_points=4, seeds=iter((1, 2)), workers=1)
    assert once == fixed
    assert once.strong_points_requested == 8


def test_verify_elo_iterator_stays_invalid_on_retries():
    # The first attempt is capped; retries must replay both seeds, not an empty task list.
    v = verify_elo(random_layers(2), 0, 0.0, n_points=20, seeds=iter((1, 2)), workers=1, max_frames_per_game=300)
    assert not v.valid and math.isnan(v.elo)
    assert (v.weak_points_requested, v.strong_points_requested) == (40, 40)


@pytest.mark.parametrize("seeds", [(), iter(())])
def test_verify_elo_rejects_no_seeds(seeds):
    with pytest.raises(ValueError, match="seed"):
        verify_elo(random_layers(2), 2, 0.1, n_points=4, seeds=seeds, workers=1)


def test_verify_elo_needs_both_bots_for_an_elo(monkeypatch):
    """If the strong bot's results go missing, the Elo must not come from the weak bot alone."""
    from volley_ml import calibrate as cal

    class WeakOnlyPool:
        def __init__(self, max_workers=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def map(self, fn, tasks):
            return [fn(t) for t in tasks if t[3] == BOT_WEAK]

    monkeypatch.setattr(cal, "ProcessPoolExecutor", WeakOnlyPool)
    v = verify_elo(random_layers(2), 2, 0.1, n_points=4, seeds=(1, 2), workers=1)
    assert not v.valid and math.isnan(v.elo)
    assert v.weak_points == 8 and v.strong_points == 0


def test_calibrate_reads_iterator_grids_once_and_rejects_empty_ones():
    trials, _ = calibrate({"a": random_layers(1)}, n_points=4, workers=1, delays=iter((0, 4)),
                          temperatures=iter((0.0, 0.2)))
    assert len(trials) == 4
    with pytest.raises(ValueError, match="at least one"):
        calibrate({"a": random_layers(1)}, n_points=4, workers=1, delays=(), temperatures=(0.0,))


def test_trial_and_verification_keep_per_bot_counts():
    t = measure("m", random_layers(), 0, 0.0, n_points=20, seed=1, max_frames_per_game=300)
    assert (t.weak_points_requested, t.strong_points_requested) == (20, 20)
    assert t.weak_points < 20 and t.strong_points < 20
    v = verify_elo(random_layers(2), 0, 0.0, n_points=20, seeds=(1, 2), workers=1, max_frames_per_game=300)
    assert (v.weak_points_requested, v.strong_points_requested) == (40, 40)
    assert v.weak_points < 40 and v.strong_points < 40


def test_grid_is_handed_over_before_choosing_fails():
    recorded = []
    with pytest.raises(ValueError, match="no valid trial"):
        calibrate({"a": random_layers()}, n_points=20, workers=1, delays=(0,), temperatures=(0.0,),
                  max_frames_per_game=300, on_trials=recorded.append)
    assert len(recorded) == 1 and len(recorded[0]) == 1
    t = recorded[0][0]
    assert not t.valid and t.retries == 2 and t.weak_points_requested == 20


def test_deploy_refuses_before_touching_the_web_app(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "manifest.json").write_text(json.dumps({"models": []}), encoding="utf-8")
    (web / "old.bin").write_bytes(b"x")
    chosen = {
        "easy": Trial("m", 4, 0.0, 0, 0, 950.0),
        "champion": Trial("m", 0, 0.0, 0, 0, math.nan, valid=False),
    }
    with pytest.raises(ValueError, match="champion"):
        deploy_tiers(chosen, {"m": "runs:/x/onnx"}, {}, web, first_champion=True)
    assert (web / "old.bin").exists() and (web / "manifest.json").exists()


def test_deploy_refuses_a_valid_flag_without_finite_elo(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    (web / "manifest.json").write_text(json.dumps({"models": []}), encoding="utf-8")
    (web / "old.bin").write_bytes(b"x")
    chosen = {"easy": Trial("m", 4, 0.0, 0.5, 0.5, math.nan, valid=True)}
    with pytest.raises(ValueError, match="easy"):
        deploy_tiers(chosen, {"m": "runs:/x/onnx"}, {}, web, first_champion=True)
    assert (web / "old.bin").exists() and (web / "manifest.json").exists()


# --- training ---------------------------------------------------------------------


def tiny_dqn():
    bot = RuleBotOpponent(BOT_WEAK)
    venv = DummyVecEnv([lambda: VolleyEnv(lambda _rng: bot)])
    return DoubleDQN("MlpPolicy", venv, policy_kwargs={"net_arch": [16]}, device="cpu", seed=0)


def make_callback(out_dir, model, eval_max_decisions):
    cb = MlflowCallback(out_dir, 1000, 0.05, 0.5, 1000, 4, 0, eval_max_decisions=eval_max_decisions)
    cb.init_callback(model)
    return cb


def test_callback_reads_eval_temperatures_once(tmp_path):
    cb = MlflowCallback(tmp_path, 1000, 0.05, 0.5, 1000, 4, 0, eval_temperatures=iter((0.0, 1.0)))
    assert cb.eval_temperatures == (0.0, 1.0)


def test_invalid_evaluation_keeps_best_checkpoint(mlflow_tmp):
    out = mlflow_tmp / "out"
    out.mkdir()
    model = tiny_dqn()
    with mlflow.start_run():
        cb = make_callback(out, model, eval_max_decisions=3)
        cb._evaluate()
        assert not (out / "best.zip").exists() and cb.best[0.0].metrics == {}

        cb = make_callback(out, model, eval_max_decisions=30000)
        cb._evaluate()
        assert (out / "best.zip").exists() and cb.best[0.0].metrics["best/valid"] == 1
        saved = (out / "best.zip").read_bytes()

        cb.best[0.0].elo = -float("inf")  # any valid result would replace it now
        cb.eval_max_decisions = 3
        cb._evaluate()
        assert (out / "best.zip").read_bytes() == saved


def train_args(*extra):
    return [
        "--n-envs", "1", "--steps", "200", "--learning-starts", "50", "--buffer-size", "1000",
        "--batch-size", "16", "--net", "16", "--eval-freq", "100", "--eval-points", "4", *extra,
    ]  # fmt: skip


def test_training_without_valid_evaluation_skips_export(mlflow_tmp):
    from volley_ml import train

    train.main(train_args("--eval-max-decisions", "3", "--run-name", "all-invalid"))
    run = mlflow.search_runs(experiment_names=["game_cat/dqn-volleyball"], output_format="list")[0]
    assert run.data.tags["best"] == "none"
    assert run.data.tags["algo"] == "dqn"
    from volley_core import constants

    assert run.data.tags["rulesVersion"] == str(constants.RULES_VERSION) and "rules_version" not in run.data.tags
    assert re.fullmatch(r"\d{8}-all-invalid", run.info.run_name)
    files = {a.path for a in mlflow.MlflowClient().list_artifacts(run.info.run_id, "sb3")}
    assert files == {"sb3/last.zip"}
    top = {a.path for a in mlflow.MlflowClient().list_artifacts(run.info.run_id)}
    assert "onnx" not in top
    assert not mlflow.search_registered_models()


def test_training_with_valid_evaluation_exports(mlflow_tmp):
    from volley_ml import train

    train.main(train_args("--run-name", "valid"))
    run = mlflow.search_runs(experiment_names=["game_cat/dqn-volleyball"], output_format="list")[0]
    assert "best" not in run.data.tags
    files = {a.path for a in mlflow.MlflowClient().list_artifacts(run.info.run_id, "sb3")}
    assert files == {"sb3/best.zip", "sb3/last.zip"}
    assert run.data.metrics["best/valid"] == 1
    # The final model is exported too (comparisons at equal steps), but never registered.
    assert list(Path(mlflow.artifacts.download_artifacts(f"runs:/{run.info.run_id}/onnx_last")).rglob("*.onnx"))


@pytest.mark.parametrize(
    "argv, message",
    [
        (["--algo", "ppo"], "invalid choice"),
        (["--n-steps", "64"], "unrecognized arguments"),
        (["--eval-temperatures", "0,1", "--select-temperatures", "2"], "select-temperatures"),
        (["--eval-temperatures", "0,1", "--select-temperatures", "1,1"], "distinct"),
        (["--eval-temperatures", "0,1", "--select-temperatures", "0,1", "--register"], "--register needs exactly one"),
        (["--tag", "novalue"], "KEY=VALUE"),
    ],
)
def test_train_rejects_bad_algo_options(argv, message, capsys):
    from volley_ml import train

    with pytest.raises(SystemExit):
        train.main(argv)
    assert message in capsys.readouterr().err
