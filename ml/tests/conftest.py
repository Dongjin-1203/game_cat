"""Fixtures shared by the ml tests."""

import mlflow
import pytest


@pytest.fixture
def mlflow_tmp(tmp_path, monkeypatch):
    """An isolated MLflow store whose experiments keep artifacts under tmp_path.

    User configuration only accepts an http(s) server (volley_ml.tracking), so the
    temporary SQLite store is wired in here, test-side only, by replacing
    connect_tracking(), the one function that decides the URI setup_mlflow() uses.
    """
    from volley_ml import tracking

    uri = f"sqlite:///{(tmp_path / 'mlflow.db').as_posix()}"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    monkeypatch.setattr(tracking, "connect_tracking", lambda: uri)
    mlflow.set_tracking_uri(uri)
    for name in ("volley-dqn", "volley-ppo", "test"):
        mlflow.create_experiment(name, artifact_location=(tmp_path / "artifacts" / name).as_uri())
    mlflow.set_experiment("test")
    yield tmp_path
    if mlflow.active_run():
        mlflow.end_run()
