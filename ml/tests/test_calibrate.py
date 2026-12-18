import mlflow
import numpy as np
import pytest
import torch
from volley_core import OBS_SIZE, init, step
from volley_core import constants as C

from volley_ml.calibrate import Trial, WebAgent, calibrate, choose_action, pick, play_vs_bot


def random_layers(seed=0, hidden=16):
    rng = np.random.default_rng(seed)
    return [
        (rng.normal(size=(hidden, OBS_SIZE)).astype(np.float32), rng.normal(size=hidden).astype(np.float32)),
        (rng.normal(size=(9, hidden)).astype(np.float32), rng.normal(size=9).astype(np.float32)),
    ]


def test_choose_action_greedy_and_softmax():
    rng = np.random.default_rng(0)
    q = np.array([0.0, 1.0, 0.5], dtype=np.float32)
    assert choose_action(q, 0.0, rng) == 1
    # Very high temperature is close to uniform; very low is close to greedy.
    counts = np.bincount([choose_action(q, 100.0, rng) for _ in range(3000)], minlength=3)
    assert counts.min() > 800
    assert all(choose_action(q, 0.001, rng) == 1 for _ in range(50))


def test_web_agent_idles_in_pause_and_restarts_cycle():
    s = init(1)
    assert s.phase == C.PHASE_PAUSE
    agent = WebAgent(random_layers(), 0.0, 0, np.random.default_rng(0))
    while s.phase == C.PHASE_PAUSE:
        assert agent.next(s, 0) == 0
        assert agent.counter == 0
        step(s, 0, 0)
    agent.next(s, 0)
    assert agent.counter == 1


def test_web_agent_uses_delayed_observation():
    s = init(2)
    agent = WebAgent(random_layers(), 0.0, 3, np.random.default_rng(0))
    for _ in range(10):
        agent.next(s, 0)
        step(s, 0, 0)
    assert len(agent.history) == 4


def test_pick_prefers_no_noise_then_small_delay_within_tolerance():
    trials = [
        Trial("m", 4, 0.1, 0, 0, 1100),
        Trial("m", 8, 0.0, 0, 0, 1120),
        Trial("m", 6, 0.0, 0, 0, 1135),
        Trial("m", 2, 0.0, 0, 0, 1300),
    ]
    assert (pick(trials, 1110).reaction_delay, pick(trials, 1110).temperature) == (6, 0.0)
    assert pick(trials, 1400).reaction_delay == 2  # nothing close: nearest wins


def test_play_vs_bot_counts_points():
    r = play_vs_bot(random_layers(), 0.1, 2, 0, 6, seed=3)
    assert r.points == 6


def test_calibrate_returns_all_tiers():
    trials, chosen = calibrate({"a": random_layers(1)}, n_points=4, workers=1, delays=(0, 4), temperatures=(0.0, 0.2))
    assert len(trials) == 4
    assert set(chosen) == {"easy", "normal", "hard", "champion"}
    assert chosen["champion"].reaction_delay == 0 and chosen["champion"].temperature == 0


def test_verify_elo_runs_over_seeds():
    from volley_ml.calibrate import verify_elo

    v = verify_elo(random_layers(2), 2, 0.1, n_points=4, seeds=(1, 2), workers=1)
    assert v.valid and 0 < v.elo < 3000


# --- calibrate --deploy against a real MLflow registry ------------------------------

TIERS = ("easy", "normal", "hard", "champion")


def register_dqn_onnx(mlflow_tmp, versions=2):
    """Registers `versions` plain-ONNX versions of an algo=dqn run under
    volley-agent and puts the last one in the Production stage."""
    import pytest

    from volley_ml.export import export_onnx
    from volley_ml.tracking import REGISTERED_MODEL

    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    path = export_onnx(net, mlflow_tmp / "cal.onnx")
    client = mlflow.MlflowClient()
    client.create_registered_model(REGISTERED_MODEL)
    for _ in range(versions):
        with mlflow.start_run() as run:
            mlflow.set_tag("algo", "dqn")
            mlflow.log_artifact(str(path), artifact_path="raw")
        version = client.create_model_version(REGISTERED_MODEL, f"{run.info.artifact_uri}/raw",
                                              run_id=run.info.run_id).version
    with pytest.warns(FutureWarning):  # stages are deprecated but still resolvable
        client.transition_model_version_stage(REGISTERED_MODEL, version, "Production")
    return version


def fake_measurements(monkeypatch):
    """The grid and the re-measurement are not under test: every tier picks the one model."""
    from volley_ml import calibrate as cal

    def fake_calibrate(models, n_points, workers=None, on_trials=None):
        (name,) = models
        return [], {tier: Trial(name, 0, 0.0, 0.5, 0.5, 1000.0) for tier in TIERS}

    monkeypatch.setattr(cal, "calibrate", fake_calibrate)
    monkeypatch.setattr(cal, "verify_elo", lambda *a, **k: cal.Verification(1000.0, True, 0, 0, 4, 4, 4, 4))


def old_web_dir(mlflow_tmp):
    web = mlflow_tmp / "web"
    web.mkdir()
    (web / "manifest.json").write_text('{"models": []}', encoding="utf-8")
    (web / "old.bin").write_bytes(b"old")
    return web


def test_deploy_from_a_stage_uri_points_the_aliases_at_its_numeric_version(mlflow_tmp, monkeypatch):

    from volley_ml import calibrate as cal
    from volley_ml.tracking import REGISTERED_MODEL

    version = register_dqn_onnx(mlflow_tmp)
    fake_measurements(monkeypatch)
    web = old_web_dir(mlflow_tmp)
    cal.main(["--model", f"candidate=models:/{REGISTERED_MODEL}/Production", "--points", "2",
              "--deploy", "--web-dir", str(web)])
    client = mlflow.MlflowClient()
    for tier in TIERS:
        assert client.get_model_version_by_alias(REGISTERED_MODEL, tier).version == version
    assert sorted(f.name for f in web.iterdir()) == sorted(
        [f"{cal.TIER_WEB[t][0]}.bin" for t in TIERS] + ["manifest.json"])
    assert not list(web.parent.glob(f".{web.name}-staging-*"))


def test_deploy_settles_the_versions_before_touching_the_web_dir(mlflow_tmp, monkeypatch):

    from volley_ml import calibrate as cal
    from volley_ml.tracking import REGISTERED_MODEL

    register_dqn_onnx(mlflow_tmp)
    fake_measurements(monkeypatch)
    web = old_web_dir(mlflow_tmp)

    def no_version(source):
        raise RuntimeError("registry down")

    monkeypatch.setattr(cal, "_registry_version", no_version)
    with pytest.raises(RuntimeError, match="registry down"):
        cal.main(["--model", f"candidate=models:/{REGISTERED_MODEL}/Production", "--points", "2",
                  "--deploy", "--web-dir", str(web)])
    assert sorted(f.name for f in web.iterdir()) == ["manifest.json", "old.bin"]


def test_deploy_tiers_keeps_the_old_set_if_a_later_tier_fails(mlflow_tmp, monkeypatch):

    from volley_ml import calibrate as cal
    from volley_ml.export import export_onnx

    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    onnx_path = export_onnx(net, mlflow_tmp / "m.onnx")
    web = old_web_dir(mlflow_tmp)
    real, calls = cal.deploy_to_web, []

    def fail_third(*args, **kwargs):
        calls.append(args[1])
        if len(calls) == 3:
            raise ValueError("extracted MLP does not match onnxruntime")
        return real(*args, **kwargs)

    monkeypatch.setattr(cal, "deploy_to_web", fail_third)
    chosen = {tier: Trial("m", 0, 0.0, 0.5, 0.5, 1000.0) for tier in TIERS}
    with pytest.raises(ValueError, match="onnxruntime"):
        cal.deploy_tiers(chosen, {"m": "runs:/x/onnx"}, {"m": onnx_path}, web)
    assert sorted(f.name for f in web.iterdir()) == ["manifest.json", "old.bin"]
    assert (web / "old.bin").read_bytes() == b"old"
    assert not list(web.parent.glob(f".{web.name}-staging-*"))
