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

import contextlib
import datetime
import os
import sys
from collections.abc import Iterator, Sequence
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


# MLflow prints "View run <name> at: <server address>/#/..." to stdout whenever a run ends
# on an http(s) store (TrackingServiceClient._log_url). The address must not reach logs.
SUPPRESS_URL_ENV = "MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT"


def use_utf8_stdio(streams: Sequence | None = None) -> None:
    """stdout and stderr as utf-8 (errors=replace). Windows pipes and redirects default
    to cp949, where MLflow's emoji output raises UnicodeEncodeError mid-run."""
    for stream in streams if streams is not None else (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def prepare_process() -> None:
    """First call of every entry point that records to MLflow, before mlflow is imported or
    connected: no server address on stdout, utf-8 output, no agent hint."""
    os.environ[SUPPRESS_URL_ENV] = "true"
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    use_utf8_stdio()


def connect_tracking() -> str:
    """Points MLflow at the server, the given URI or the offline store, and returns the URI.

    The returned URI is only for comparisons: never print or log it (it is the server address)."""
    import mlflow

    from .mlops.tracking import offline_store

    prepare_process()  # entry points call it first; repeated here for library callers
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


STANDARD_TAGS = {"git_commit", "env", "data_id"}  # mlops.tracking.standard_tags(); --tag cannot set them


def run_tags(tags: dict | None = None) -> dict[str, str]:
    """The standard tags (git_commit, env) with `tags` on top (they win)."""
    from .mlops.tracking import standard_tags

    return {**standard_tags(), **{k: str(v) for k, v in (tags or {}).items()}}


def dated_name(name: str) -> str:
    """`YYYYMMDD-<name>`, the server's run name rule (shared MLflow server setup document, section 3).
    A name that already starts with a date is kept."""
    from .mlops.tracking import RUN_NAME_DATE

    return name if RUN_NAME_DATE.match(name) else f"{datetime.date.today():%Y%m%d}-{name}"


def close_failed(run_id: str) -> None:
    """Ends a run as FAILED so it is not left RUNNING. MLflow's own output is dropped."""
    import io

    import mlflow
    from mlflow.entities import RunStatus

    failed = RunStatus.to_string(RunStatus.FAILED)
    with contextlib.redirect_stdout(io.StringIO()):
        active = mlflow.active_run()
        if active is not None and active.info.run_id == run_id:
            mlflow.end_run(status=failed)
        client = mlflow.MlflowClient()
        if client.get_run(run_id).info.status == RunStatus.to_string(RunStatus.RUNNING):
            client.set_terminated(run_id, status=failed)


@contextmanager
def start_run(name: str, tags: dict | None = None, **kwargs) -> Iterator:
    """mlflow.start_run with the standard tags and the name `YYYYMMDD-<name>`.

    If the body or ending the run raises, the run is closed as FAILED (never left RUNNING)."""
    import mlflow

    run = mlflow.start_run(run_name=dated_name(name), tags=run_tags(tags), **kwargs)
    run_id = run.info.run_id
    try:
        yield run
    except BaseException:
        close_failed(run_id)
        raise
    try:
        mlflow.end_run()
    except BaseException:
        close_failed(run_id)
        raise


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
