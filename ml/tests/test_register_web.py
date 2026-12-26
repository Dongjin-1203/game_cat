"""volley-register-web: the deployed web weights as volley-agent versions without a training run."""

from __future__ import annotations

import json
import shutil

import mlflow
import pytest

from volley_ml import register_web
from volley_ml.export import WEB_MODELS_DIR


def test_register_web_weights_and_export_them_back(mlflow_tmp, monkeypatch):
    web = mlflow_tmp / "web"
    shutil.copytree(WEB_MODELS_DIR, web)
    register_web.main(["--web-dir", str(web)])

    client = mlflow.MlflowClient()
    entries = json.loads((web / "manifest.json").read_text(encoding="utf-8"))["models"]
    by_tier = {e["difficulty"]: client.get_model_version_by_alias("volley-agent", e["difficulty"]) for e in entries}
    # Tiers sharing a .bin share a version; each version says it has no training run.
    assert len({v.version for v in by_tier.values()}) == len({e["file"].rsplit("-", 1)[1] for e in entries})
    for e in entries:
        mv = by_tier[e["difficulty"]]
        assert mv.tags["training_run_origin"] == "none" and mv.tags["transform_issue"] == "#45"
        assert mv.tags[f"web_file.{e['difficulty']}"] == e["file"].rsplit("/", 1)[1]
        assert json.loads(mv.tags[f"knobs.{e['difficulty']}"])["elo"] == e["elo"]
        assert mlflow.get_run(mv.run_id).data.tags["algo"] == "dqn"

    # Again: same versions, nothing new; and the check alone passes.
    versions = {v.version for v in client.search_model_versions("name='volley-agent'")}
    register_web.main(["--web-dir", str(web)])
    assert {v.version for v in client.search_model_versions("name='volley-agent'")} == versions
    register_web.main(["--web-dir", str(web), "--check"])


def test_register_web_refuses_the_server(monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "https://mlflow.example.com")
    with pytest.raises(SystemExit):
        register_web.main([])
