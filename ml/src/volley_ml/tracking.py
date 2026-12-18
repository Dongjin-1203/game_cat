"""MLflow setup. Locally: a SQLite store and an artifact folder under ml/.
On GCP (M6) set MLFLOW_TRACKING_URI to the MLflow server instead."""

from __future__ import annotations

import os
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[2]
EXPERIMENT = "volley-dqn"
# One experiment per algorithm by default; pass --experiment to volley-train to
# put DQN and PPO runs of one comparison side by side.
EXPERIMENTS = {"dqn": EXPERIMENT, "ppo": "volley-ppo"}
REGISTERED_MODEL = "volley-agent"


def experiment_name(algo: str, override: str | None = None) -> str:
    if override:
        return override
    if algo not in EXPERIMENTS:
        raise ValueError(f"unknown algo {algo!r}")
    return EXPERIMENTS[algo]


def setup_mlflow(experiment: str = EXPERIMENT) -> None:
    import sys

    import mlflow

    # Windows consoles default to cp949/cp1252; library logs contain emoji.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

    uri = os.environ.get("MLFLOW_TRACKING_URI") or f"sqlite:///{(ML_DIR / 'mlflow.db').as_posix()}"
    mlflow.set_tracking_uri(uri)
    if mlflow.get_experiment_by_name(experiment) is None:
        artifact_location = None
        if uri.startswith("sqlite"):
            artifact_location = (ML_DIR / "mlartifacts").resolve().as_uri()
        mlflow.create_experiment(experiment, artifact_location=artifact_location)
    mlflow.set_experiment(experiment)
