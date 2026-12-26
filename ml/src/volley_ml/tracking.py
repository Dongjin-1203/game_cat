"""MLflow setup: the shared MLflow server when it is configured, else a local SQLite store.

Where runs go (connect_tracking()):
- MLFLOW_TRACKING_URI=https://... : the shared server behind IAP. mlops.mlflow_auth.connect()
  gets a short-lived token by impersonating MLFLOW_CLIENT_SA with your own Google login
  (`gcloud auth application-default login` once); the token stays in the environment only.
- MLFLOW_TRACKING_URI=<anything else> (sqlite:///..., tests): used as is.
- unset: the offline store ml/mlflow.db with artifacts under ml/artifacts/ (both gitignored).
  `uv run volley-mlflow-sync` later copies its runs, logged models and the volley-agent
  registry to the server (sync.py).

Experiment names follow the shared server's rule `<project>/<task>-<model>`
(mlops.tracking.experiment_name): game_cat/dqn-volleyball, game_cat/ppo-volleyball,
game_cat/calibration-volleyball. Every run gets the standard tags git_commit and env
(local/kaggle/ci) from mlops.tracking.standard_tags() on top of its own tags.

The server token lives in the environment (MLFLOW_TRACKING_TOKEN), which child processes
inherit. Worker processes (SubprocVecEnv, ProcessPoolExecutor) take no env= argument, so
they are started inside without_token(), the multiprocessing counterpart of
mlops.mlflow_auth.child_env().
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from .mlops.tracking import experiment_name as _rule_name

ML_DIR = Path(__file__).resolve().parents[2]
OFFLINE_DIR = ML_DIR  # mlflow.db + artifacts/ (mlops.tracking.offline_store layout)
PROJECT = "game_cat"
GAME = "volleyball"
# One experiment per algorithm by default; pass --experiment to volley-train to
# put the runs of one comparison side by side. ppo is reserved for the PPO learner.
EXPERIMENTS = {algo: _rule_name(PROJECT, algo, GAME) for algo in ("dqn", "ppo")}
EXPERIMENT = EXPERIMENTS["dqn"]
CALIBRATION_EXPERIMENT = _rule_name(PROJECT, "calibration", GAME)
REGISTERED_MODEL = "volley-agent"


def experiment_name(algo: str, override: str | None = None) -> str:
    if override:
        return override
    if algo not in EXPERIMENTS:
        raise ValueError(f"unknown algo {algo!r}")
    return EXPERIMENTS[algo]


def is_server(uri: str | None) -> bool:
    return bool(uri) and uri.startswith("https://")


def connect_tracking() -> str:
    """Points MLflow at the server, the given URI or the offline store, and returns the URI.

    The returned URI is only for comparisons: never print or log it (it is the server address)."""
    import mlflow

    from .mlops.tracking import offline_store

    # Windows consoles default to cp949/cp1252; library logs contain emoji.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

    uri = os.environ.get("MLFLOW_TRACKING_URI")
    if is_server(uri):
        from .mlops.mlflow_auth import connect

        connect()  # needs MLFLOW_CLIENT_SA; raises without leaking the account or address
    elif uri:
        mlflow.set_tracking_uri(uri)
    else:
        offline_store(OFFLINE_DIR)
    return mlflow.get_tracking_uri()


def setup_mlflow(experiment: str = EXPERIMENT) -> None:
    """connect_tracking(), then activates `experiment` (created if missing).

    In a local SQLite store the experiment keeps its artifacts next to the database
    (<db folder>/artifacts/<name>), as mlops.tracking.setup() does; on the server the
    server's artifact root is used."""
    import mlflow

    from .mlops.tracking import _local_artifact_location

    uri = connect_tracking()
    location = _local_artifact_location(uri, experiment)
    if location is not None and mlflow.get_experiment_by_name(experiment) is None:
        mlflow.create_experiment(experiment, artifact_location=location)
    mlflow.set_experiment(experiment)


def run_tags(tags: dict | None = None) -> dict[str, str]:
    """The standard tags (git_commit, env) with `tags` on top (they win)."""
    from .mlops.tracking import standard_tags

    return {**standard_tags(), **{k: str(v) for k, v in (tags or {}).items()}}


def start_run(run_name: str | None = None, tags: dict | None = None, **kwargs):
    """mlflow.start_run with the standard tags. The run name is kept as given
    (None lets MLflow pick one), so runs can still be found by name."""
    import mlflow

    return mlflow.start_run(run_name=run_name, tags=run_tags(tags), **kwargs)


@contextmanager
def without_token() -> Iterator[None]:
    """Child processes started inside do not inherit the server token.

    For worker pools, which take no env= (subprocess.run uses mlflow_auth.child_env()).
    Make no MLflow call inside: the token is back only on exit (unless the refresh
    thread wrote a newer one meanwhile)."""
    from .mlops.mlflow_auth import TOKEN_ENV

    saved = os.environ.pop(TOKEN_ENV, None)
    try:
        yield
    finally:
        if saved is not None and TOKEN_ENV not in os.environ:
            os.environ[TOKEN_ENV] = saved
