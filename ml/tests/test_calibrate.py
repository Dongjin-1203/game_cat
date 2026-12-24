import sys
from pathlib import Path

import mlflow
import numpy as np
import pytest
import torch
from volley_core import OBS_SIZE, init, step
from volley_core import constants as C

from volley_ml.calibrate import Trial, WebAgent, calibrate, choose_action, pick, play_vs_bot
from volley_ml.export import champion_identity, read_champion, read_web_model, web_file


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

    def fake_grid(models, n_points, workers=None, algos=None):
        # One knob-free trial per model: it is every tier and the champion.
        return [Trial(name, 0, 0.0, 0.5, 0.5, 1000.0, algo=(algos or {}).get(name, "dqn")) for name in models]

    monkeypatch.setattr(cal, "measure_grid", fake_grid)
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
              "--deploy", "--web-dir", str(web), "--first-champion"])
    client = mlflow.MlflowClient()
    for tier in TIERS:
        assert client.get_model_version_by_alias(REGISTERED_MODEL, tier).version == version
    names = [web_file(read_web_model(cal.TIER_WEB[t][0], web)[1]).name for t in TIERS]
    assert sorted(f.name for f in web.iterdir()) == sorted([*names, "manifest.json", "old.bin"])
    assert (web / "old.bin").read_bytes() == b"old"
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
                  "--deploy", "--web-dir", str(web), "--first-champion"])
    assert sorted(f.name for f in web.iterdir()) == ["manifest.json", "old.bin"]


def test_deploy_tiers_keeps_the_old_set_if_a_later_tier_fails(mlflow_tmp, monkeypatch):

    from volley_ml import calibrate as cal
    from volley_ml.export import export_onnx

    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    onnx_path = export_onnx(net, mlflow_tmp / "m.onnx")
    web = old_web_dir(mlflow_tmp)
    real, calls = cal.prepare_web_model, []

    def fail_third(*args, **kwargs):
        calls.append(args[1])
        if len(calls) == 3:
            raise ValueError("extracted MLP does not match onnxruntime")
        return real(*args, **kwargs)

    monkeypatch.setattr(cal, "prepare_web_model", fail_third)
    chosen = {tier: Trial("m", 0, 0.0, 0.5, 0.5, 1000.0) for tier in TIERS}
    with pytest.raises(ValueError, match="onnxruntime"):
        cal.deploy_tiers(chosen, {"m": "runs:/x/onnx"}, {"m": onnx_path}, web,
                         first_champion=True)
    assert sorted(f.name for f in web.iterdir()) == ["manifest.json", "old.bin"]
    assert (web / "old.bin").read_bytes() == b"old"
    assert not list(web.parent.glob(f".{web.name}-staging-*"))


# --- replacing the web set: a failed move keeps the old set ---------------------------

OLD_SET = {"manifest.json": b'{"models": []}', "old.bin": b"old", "volley-easy.bin": b"old easy"}


def old_set_dir(tmp_path):
    web = tmp_path / "web"
    web.mkdir()
    for name, data in OLD_SET.items():
        (web / name).write_bytes(data)
    return web


def assert_old_set(web):
    assert {f.name: f.read_bytes() for f in web.iterdir()} == OLD_SET
    assert not [p.name for p in web.parent.iterdir() if p.name.startswith(f".{web.name}-")]


def tier_inputs(tmp_path):
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    from volley_ml.export import export_onnx

    onnx_path = export_onnx(net, tmp_path / "m.onnx")
    chosen = {tier: Trial("m", 0, 0.0, 0.5, 0.5, 1000.0) for tier in TIERS}
    return chosen, {"m": "runs:/x/onnx"}, {"m": onnx_path}


def failing_replace(monkeypatch, fail_calls):
    """os.replace that raises on the given call numbers (1-based), like a locked file."""
    import os

    real, calls = os.replace, []

    def replace(src, dst):
        calls.append((src, dst))
        if len(calls) in fail_calls:
            raise PermissionError(13, "simulated lock", str(src))
        return real(src, dst)

    monkeypatch.setattr(os, "replace", replace)
    return calls


@pytest.mark.parametrize("fail_at", [1, 2, len(TIERS), len(TIERS) + 1])
def test_a_failed_move_leaves_the_old_set(tmp_path, monkeypatch, fail_at):
    """The first calls move the new .bin files in, the last one replaces the manifest."""
    from volley_ml import calibrate as cal

    web = old_set_dir(tmp_path)
    chosen, sources, onnx_files = tier_inputs(tmp_path)
    failing_replace(monkeypatch, {fail_at})
    with pytest.raises(PermissionError, match="simulated lock"):
        cal.deploy_tiers(chosen, sources, onnx_files, web, first_champion=True)
    assert_old_set(web)


def test_a_deploy_only_adds_files_and_moves_the_manifest_last(tmp_path, monkeypatch):
    """A running match still loads the old file: it is not even moved away for a moment."""
    from volley_ml import calibrate as cal

    web = old_set_dir(tmp_path)
    chosen, sources, onnx_files = tier_inputs(tmp_path)
    calls = failing_replace(monkeypatch, set())
    cal.deploy_tiers(chosen, sources, onnx_files, web, first_champion=True)
    assert not [src for src, _ in calls if Path(src).parent == web]
    assert [Path(dst).name for _, dst in calls].index("manifest.json") == len(calls) - 1 == len(TIERS)
    after = {f.name: f.read_bytes() for f in web.iterdir()}
    assert {n: after[n] for n in ("old.bin", "volley-easy.bin")} == {
        n: OLD_SET[n] for n in ("old.bin", "volley-easy.bin")}
    assert len(after) == len(OLD_SET) + len(TIERS)
    # The same weights again: their files are already there and nothing is added.
    again = read_champion(web)
    cal.deploy_tiers(chosen, sources, onnx_files, web, incumbent_id=champion_identity(*again))
    assert {f.name: f.read_bytes() for f in web.iterdir()} == after


def test_a_new_file_that_cannot_be_taken_out_again_is_named(tmp_path, monkeypatch):
    from volley_ml import calibrate as cal

    web = old_set_dir(tmp_path)
    chosen, sources, onnx_files = tier_inputs(tmp_path)
    failing_replace(monkeypatch, {2})  # the first new file is in, the second fails
    real = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.parent == web:
            raise PermissionError(13, "held open", str(self))
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    with pytest.raises(PermissionError, match="simulated lock") as e:
        cal.deploy_tiers(chosen, sources, onnx_files, web, first_champion=True)
    (left,) = [f for f in web.iterdir() if f.name not in OLD_SET]
    assert str(left) in e.value.__notes__[0] and "by hand" in e.value.__notes__[0]
    assert {n: (web / n).read_bytes() for n in OLD_SET} == OLD_SET


@pytest.mark.skipif(sys.platform != "win32", reason="Windows refuses to move a file another handle holds open")
def test_a_manifest_held_open_on_windows_keeps_the_old_set(tmp_path):
    from volley_ml import calibrate as cal

    web = old_set_dir(tmp_path)
    chosen, sources, onnx_files = tier_inputs(tmp_path)
    with open(web / "manifest.json", "rb"):  # Python opens without FILE_SHARE_DELETE
        with pytest.raises(PermissionError):
            cal.deploy_tiers(chosen, sources, onnx_files, web, first_champion=True)
    assert_old_set(web)


# --- one registry version per exported checkpoint, not per run -------------------------

def small_onnx(tmp_path, name, seed):
    from volley_ml.export import export_onnx

    torch.manual_seed(seed)
    net = torch.nn.Sequential(torch.nn.Linear(OBS_SIZE, 8), torch.nn.ReLU(), torch.nn.Linear(8, 9))
    return export_onnx(net, tmp_path / f"{name}.onnx")


def deploy_run_artifact(mlflow_tmp, monkeypatch, uri):
    from volley_ml import calibrate as cal

    import tempfile

    fake_measurements(monkeypatch)
    # A fresh web dir each time: with a champion already there, --deploy would keep
    # it and its alias (champion replacement needs a won match, test_compare.py).
    web = Path(tempfile.mkdtemp(dir=mlflow_tmp)) / "web"
    cal.main(["--model", f"candidate={uri}", "--points", "2", "--deploy", "--web-dir", str(web), "--first-champion"])
    client = mlflow.MlflowClient()
    (version,) = {client.get_model_version_by_alias("volley-agent", t).version for t in TIERS}
    return client.get_model_version("volley-agent", version)


def test_runs_uri_aliases_the_version_of_that_checkpoint(mlflow_tmp, monkeypatch):
    """onnx_t0 of a run is already registered; deploying onnx_t1 of the same run must not reuse it."""
    import onnx

    with mlflow.start_run() as run:
        mlflow.set_tag("algo", "dqn")
        for i, name in enumerate(("onnx_t0", "onnx_t1")):
            mlflow.onnx.log_model(onnx.load(str(small_onnx(mlflow_tmp, name, i))), name=name,
                                  save_as_external_data=False)
    rid = run.info.run_id
    t0 = mlflow.register_model(f"runs:/{rid}/onnx_t0", "volley-agent").version
    t1 = deploy_run_artifact(mlflow_tmp, monkeypatch, f"runs:/{rid}/onnx_t1")
    assert t1.version != t0
    assert (t1.tags["checkpoint"], t1.tags["source"]) == ("best_t1", f"runs:/{rid}/onnx_t1")
    # Deploying the same checkpoint again reuses its version; the other one gets its own.
    assert deploy_run_artifact(mlflow_tmp, monkeypatch, f"runs:/{rid}/onnx_t1").version == t1.version
    assert deploy_run_artifact(mlflow_tmp, monkeypatch, f"runs:/{rid}/onnx_t0").version == t0


def test_runs_uri_matches_plain_artifact_versions_by_path(mlflow_tmp, monkeypatch):
    with mlflow.start_run() as run:
        mlflow.set_tag("algo", "dqn")
        for i, name in enumerate(("raw_a", "raw_b")):
            mlflow.log_artifact(str(small_onnx(mlflow_tmp, name, i)), artifact_path=name)
    client = mlflow.MlflowClient()
    client.create_registered_model("volley-agent")
    versions = {name: client.create_model_version("volley-agent", f"{run.info.artifact_uri}/{name}",
                                                  run_id=run.info.run_id).version
                for name in ("raw_a", "raw_b")}
    got = deploy_run_artifact(mlflow_tmp, monkeypatch, f"runs:/{run.info.run_id}/raw_b")
    assert got.version == versions["raw_b"]
