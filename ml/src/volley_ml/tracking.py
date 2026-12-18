"""MLflow setup. Every run is logged to one MLflow tracking server.

The address is MLFLOW_TRACKING_URI, or DEFAULT_TRACKING_URI when it is unset: the
local server from ml/compose.yaml, or the remote server tunnelled to the same port.
If an http(s) server does not answer, setup fails instead of logging elsewhere."""

from __future__ import annotations

import os
from pathlib import Path

ML_DIR = Path(__file__).resolve().parents[2]
EXPERIMENT = "volley-dqn"
# One experiment per algorithm by default; pass --experiment to volley-train to
# put DQN and PPO runs of one comparison side by side.
EXPERIMENTS = {"dqn": EXPERIMENT, "ppo": "volley-ppo"}
REGISTERED_MODEL = "volley-agent"
DEFAULT_TRACKING_URI = "http://127.0.0.1:5000"
START_HINT = (
    "Start the local server with `cd ml && docker compose up -d`, or open the tunnel to "
    "the remote one, or point MLFLOW_TRACKING_URI at a running server (see README, MLflow)."
)


class TrackingServerUnavailable(RuntimeError):
    """The MLflow tracking server at the configured address did not answer."""


def tracking_uri() -> str:
    return os.environ.get("MLFLOW_TRACKING_URI") or DEFAULT_TRACKING_URI


def check_server(uri: str, timeout: float = 5.0) -> None:
    """Raise TrackingServerUnavailable unless an http(s) server answers at uri.

    Any HTTP answer counts (an auth proxy may refuse /health); only a failed
    connection is an error. Other URI schemes (a sqlite file in tests) are not checked.
    """
    import urllib.error
    import urllib.request

    if not uri.startswith(("http://", "https://")):
        return
    try:
        urllib.request.urlopen(f"{uri.rstrip('/')}/health", timeout=timeout).close()
    except urllib.error.HTTPError:
        return
    except (urllib.error.URLError, OSError) as err:
        reason = getattr(err, "reason", err)
        raise TrackingServerUnavailable(
            f"MLflow tracking server not reachable at {uri} ({reason}). {START_HINT}"
        ) from None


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

    uri = tracking_uri()
    check_server(uri)
    mlflow.set_tracking_uri(uri)
    if mlflow.get_experiment_by_name(experiment) is None:
        artifact_location = None
        if uri.startswith("sqlite"):
            artifact_location = (ML_DIR / "mlartifacts").resolve().as_uri()
        mlflow.create_experiment(experiment, artifact_location=artifact_location)
    mlflow.set_experiment(experiment)
