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


FAKE_SERVER = "https://mlflow.example.com"


def _end_run_on_fake_server(monkeypatch):
    """Ends a run through MLflow's real http(s) client path (TrackingServiceClient.set_terminated,
    which prints the run URL) against a fake https store: no network, the store is stubbed."""
    from types import SimpleNamespace

    from mlflow.store.tracking.rest_store import RestStore
    from mlflow.tracking._tracking_service.client import TrackingServiceClient

    run = SimpleNamespace(info=SimpleNamespace(experiment_id="1", run_name="20261226-x"), data=SimpleNamespace(tags={}))
    monkeypatch.setattr(RestStore, "get_run", lambda self, run_id: run)
    monkeypatch.setattr(RestStore, "update_run_info", lambda self, *a, **k: None)
    TrackingServiceClient(FAKE_SERVER).set_terminated("abc123")


def test_no_server_address_on_stdout(monkeypatch, capsys):
    monkeypatch.delenv(tracking.SUPPRESS_URL_ENV, raising=False)
    _end_run_on_fake_server(monkeypatch)
    assert FAKE_SERVER in capsys.readouterr().out  # what MLflow does on its own
    tracking.prepare_process()
    _end_run_on_fake_server(monkeypatch)
    assert FAKE_SERVER not in capsys.readouterr().out


@pytest.mark.parametrize("entry", ["sync", "register_web"])
def test_entry_points_suppress_the_address_first(entry, tmp_path, monkeypatch):
    from volley_ml import register_web

    monkeypatch.delenv(tracking.SUPPRESS_URL_ENV, raising=False)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", FAKE_SERVER)
    with pytest.raises(SystemExit):  # both stop before any network call
        if entry == "sync":
            sync.main(["--offline", str(tmp_path)])
        else:
            register_web.main([])
    assert tracking.os.environ[tracking.SUPPRESS_URL_ENV] == "true"


def test_cp949_pipe_no_longer_breaks_a_run(monkeypatch):
    import io
    import sys

    monkeypatch.delenv(tracking.SUPPRESS_URL_ENV, raising=False)
    pipe = io.TextIOWrapper(io.BytesIO(), encoding="cp949")  # a Windows pipe without PYTHONUTF8
    monkeypatch.setattr(sys, "stdout", pipe)
    with pytest.raises(UnicodeEncodeError):  # the review's failure: MLflow's emoji run line
        _end_run_on_fake_server(monkeypatch)
    tracking.prepare_process()
    assert sys.stdout.encoding == "utf-8"
    _end_run_on_fake_server(monkeypatch)
    print("🏃 synced")  # any emoji line is safe now
    sys.stdout.flush()
    assert FAKE_SERVER.encode() not in pipe.buffer.getvalue()


def test_failed_sync_is_resumed_without_leftover_runs(tmp_path, monkeypatch):
    from mlflow.entities import ViewType

    from volley_ml import train

    offline, server = tmp_path / "offline", tmp_path / "server"
    offline.mkdir()
    server.mkdir()
    server_uri = f"sqlite:///{(server / 'mlflow.db').as_posix()}"
    offline_uri = f"sqlite:///{(offline / 'mlflow.db').as_posix()}"
    _use(offline_uri, monkeypatch)
    train.main([*TRAIN, "--run-name", "retry", "--register"])
    src = mlflow.MlflowClient(tracking_uri=offline_uri)
    src_run = mlflow.search_runs(experiment_names=["game_cat/dqn-volleyball"], output_format="list")[0]

    real = mlflow.MlflowClient.log_artifacts
    calls = {"n": 0}

    def flaky(self, run_id, local_dir, artifact_path=None):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("synthetic upload failure")
        return real(self, run_id, local_dir, artifact_path)

    monkeypatch.setattr(mlflow.MlflowClient, "log_artifacts", flaky)
    with pytest.raises(ConnectionError):
        sync.sync(offline, server_uri)
    dst = mlflow.MlflowClient(tracking_uri=server_uri, registry_uri=server_uri)
    exp = dst.get_experiment_by_name("game_cat/dqn-volleyball").experiment_id
    (failed,) = dst.search_runs([exp], run_view_type=ViewType.ALL)
    assert failed.info.status == "FAILED" and failed.data.tags[sync.PENDING_RUN_TAG] == src_run.info.run_id

    assert sync.sync(offline, server_uri)["runs"] == 1
    assert sync.sync(offline, server_uri)["runs"] == 0
    (copied,) = dst.search_runs([exp], run_view_type=ViewType.ALL)  # the same run, nothing deleted
    assert copied.info.run_id == failed.info.run_id and copied.info.status == src_run.info.status
    assert sync.PENDING_RUN_TAG not in copied.data.tags
    for key in src_run.data.metrics:  # resumed without duplicate metric points
        assert len(dst.get_metric_history(copied.info.run_id, key)) == len(
            src.get_metric_history(src_run.info.run_id, key))
    assert {a.path for a in dst.list_artifacts(copied.info.run_id, "sb3")} == {"sb3/best.zip", "sb3/last.zip"}
