"""Offline store -> shared server copy (sync.py), rehearsed with a second SQLite store."""

from __future__ import annotations

import mlflow
import pytest

from volley_ml import sync, tracking

TRAIN = ["--n-envs", "1", "--steps", "200", "--learning-starts", "50", "--buffer-size", "1000",
         "--batch-size", "16", "--net", "16", "--eval-freq", "100", "--eval-points", "4"]  # fmt: skip


def _use(uri: str, monkeypatch) -> None:
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    mlflow.set_tracking_uri(uri)


def _export(web_dir, monkeypatch, uri: str) -> None:
    from volley_ml import export

    _use(uri, monkeypatch)
    export.main(["models:/volley-agent@champion", "--id", "volley-champion", "--name", "최강 고양이",
                 "--difficulty", "champion", "--reaction-delay", "3", "--web-dir", str(web_dir), "--first-champion"])


def test_offline_store_is_the_default(tmp_path, monkeypatch):
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
    monkeypatch.setattr(tracking, "OFFLINE_DIR", tmp_path)
    tracking.setup_mlflow(tracking.EXPERIMENT)
    assert mlflow.get_tracking_uri() == f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}"
    exp = mlflow.get_experiment_by_name("game_cat/dqn-volleyball")
    assert exp.artifact_location == (tmp_path / "artifacts" / "game_cat__dqn-volleyball").as_uri()


def test_server_uri_goes_through_iap_connect(monkeypatch):
    from volley_ml.mlops import mlflow_auth

    calls = []
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example.com")
    monkeypatch.setattr(mlflow_auth, "connect", lambda: calls.append(1))
    tracking.connect_tracking()
    assert calls == [1]


def test_sync_copies_runs_models_and_registry(tmp_path, monkeypatch):
    from volley_ml import train

    offline, server = tmp_path / "offline", tmp_path / "server"
    offline_uri = f"sqlite:///{(offline / 'mlflow.db').as_posix()}"
    server_uri = f"sqlite:///{(server / 'mlflow.db').as_posix()}"
    offline.mkdir()
    server.mkdir()
    _use(offline_uri, monkeypatch)
    train.main([*TRAIN, "--run-name", "short", "--register"])
    client = mlflow.MlflowClient()
    client.set_registered_model_alias("volley-agent", "champion", "1")
    client.set_model_version_tag("volley-agent", "1", "knobs.champion", '{"elo": 1500}')
    run = mlflow.search_runs(experiment_names=["game_cat/dqn-volleyball"], output_format="list")[0]
    assert run.data.tags["env"] == "local"
    assert len(run.data.tags["git_commit"]) in (40, len("unknown"))

    counts = sync.sync(offline, server_uri)
    assert counts == {"runs": 1, "logged_models": 2, "versions": 1, "aliases": 1}  # onnx and onnx_last
    assert sync.sync(offline, server_uri) == {"runs": 0, "logged_models": 0, "versions": 0, "aliases": 1}

    dst = mlflow.MlflowClient(tracking_uri=server_uri, registry_uri=server_uri)
    mv = dst.get_model_version_by_alias("volley-agent", "champion")
    copied = dst.get_run(mv.run_id)
    assert copied.data.tags[sync.SOURCE_RUN_TAG] == run.info.run_id
    assert copied.data.tags["algo"] == "dqn" and copied.data.metrics["best/elo"] == run.data.metrics["best/elo"]
    assert mv.tags["knobs.champion"] == '{"elo": 1500}' and mv.tags[sync.SOURCE_VERSION_TAG] == "1"
    assert {a.path for a in dst.list_artifacts(mv.run_id, "sb3")} == {"sb3/best.zip", "sb3/last.zip"}

    # volley-export reads the champion from the copy and writes the same web files.
    _export(tmp_path / "web_offline", monkeypatch, offline_uri)
    _export(tmp_path / "web_server", monkeypatch, server_uri)
    a = {p.name: p.read_bytes() for p in (tmp_path / "web_offline").iterdir()}
    b = {p.name: p.read_bytes() for p in (tmp_path / "web_server").iterdir()}
    assert a == b and any(n.endswith(".bin") for n in a)
    assert server_uri.split("///")[1] not in a["manifest.json"].decode() and "runs:/" not in a["manifest.json"].decode()


def test_sync_refuses_to_move_a_server_alias(tmp_path, monkeypatch):
    from volley_ml import train

    offline, server = tmp_path / "offline", tmp_path / "server"
    offline.mkdir()
    server.mkdir()
    server_uri = f"sqlite:///{(server / 'mlflow.db').as_posix()}"
    _use(f"sqlite:///{(offline / 'mlflow.db').as_posix()}", monkeypatch)
    train.main([*TRAIN, "--run-name", "a", "--register"])
    train.main([*TRAIN, "--run-name", "b", "--register"])
    mlflow.MlflowClient().set_registered_model_alias("volley-agent", "champion", "2")
    sync.sync(offline, server_uri)
    dst = mlflow.MlflowClient(tracking_uri=server_uri, registry_uri=server_uri)
    other = [v.version for v in dst.search_model_versions("name='volley-agent'")
             if v.version != dst.get_model_version_by_alias("volley-agent", "champion").version][0]
    dst.set_registered_model_alias("volley-agent", "champion", other)
    with pytest.raises(ValueError, match="--move-aliases"):
        sync.sync(offline, server_uri)
    sync.sync(offline, server_uri, move_aliases=True)
    assert dst.get_model_version_by_alias("volley-agent", "champion").tags[sync.SOURCE_VERSION_TAG] == "2"


def _child_token(_: int) -> str | None:
    import os

    return os.environ.get("MLFLOW_TRACKING_TOKEN")


def test_worker_processes_do_not_inherit_the_token(monkeypatch):
    from concurrent.futures import ProcessPoolExecutor

    monkeypatch.setenv("MLFLOW_TRACKING_TOKEN", "synthetic-token")
    with tracking.without_token(), ProcessPoolExecutor(max_workers=1) as pool:
        assert list(pool.map(_child_token, [0])) == [None]
    import os

    assert os.environ["MLFLOW_TRACKING_TOKEN"] == "synthetic-token"
