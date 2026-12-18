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


def redact_uri(uri: str) -> str:
    """uri with any user:password@ replaced by ***@, safe to print."""
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(uri)
    if "@" not in parts.netloc:
        return uri
    return urlunsplit(parts._replace(netloc="***@" + parts.netloc.rpartition("@")[2]))


def _scrub(text: str, uri: str) -> str:
    """text with every user:password@ in a URL and the password of uri removed."""
    import re
    from urllib.parse import unquote, urlsplit

    text = re.sub(r"(\w[\w+.-]*://)[^/\s@]+@", r"\1***@", text)
    password = urlsplit(uri).password
    for secret in {password, unquote(password or "")}:
        if secret:
            text = text.replace(secret, "***")
    return text


GATEWAY_ERRORS = frozenset({502, 503, 504})


def check_server(uri: str, timeout: float = 5.0) -> None:
    """Raise TrackingServerUnavailable unless an http(s) MLflow server answers at uri.

    The request goes through MLflow's own HTTP client with the same host credentials
    (user:password in the URL, MLFLOW_TRACKING_USERNAME/TOKEN) and TLS settings
    (MLFLOW_TRACKING_SERVER_CERT_PATH, MLFLOW_TRACKING_INSECURE_TLS) as every later call.
    Any answer counts except a gateway error (502-504, e.g. a proxy in front of a stopped
    server); 401/403 mean an auth layer answered and MLflow reports them itself.
    Other URI schemes (a sqlite file in tests) are not checked. Messages never contain
    the credentials of uri.
    """
    if not uri.startswith(("http://", "https://")):
        return
    from mlflow.tracking._tracking_service.utils import get_default_host_creds
    from mlflow.utils.rest_utils import http_request

    try:
        response = http_request(get_default_host_creds(uri), "/health", "GET", max_retries=0,
                                timeout=timeout, raise_on_status=False)
    except Exception as err:  # connection refused, DNS, TLS: MLflow wraps them in MlflowException
        reason = _scrub(str(err), uri)
    else:
        if response.status_code not in GATEWAY_ERRORS:
            return
        reason = f"HTTP {response.status_code}"
    raise TrackingServerUnavailable(
        f"MLflow tracking server not reachable at {redact_uri(uri)} ({reason}). {START_HINT}"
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
