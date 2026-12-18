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


class UnsupportedTrackingUri(ValueError):
    """MLFLOW_TRACKING_URI is not a bare http(s) server address."""


HTTP_SCHEMES = frozenset({"http", "https"})
CREDENTIALS_HINT = (
    "Use the bare server address (http(s)://host:port) and put credentials in "
    "MLFLOW_TRACKING_USERNAME and MLFLOW_TRACKING_PASSWORD, or MLFLOW_TRACKING_TOKEN (see README, MLflow)."
)


def _invalid() -> UnsupportedTrackingUri:
    return UnsupportedTrackingUri(f"MLFLOW_TRACKING_URI is not a valid server address. {CREDENTIALS_HINT}")


def validate_tracking_uri(uri: str) -> str:
    """Return uri normalized (lower-case scheme), or raise UnsupportedTrackingUri.

    Every run goes to one MLflow tracking server, so only a bare http(s)://host[:port][/path]
    is accepted; a local store (sqlite:, file:, a path) or any other scheme is refused.
    user:password@, a query string or a fragment is refused too: MLflow prints the tracking
    URI in run links and error messages, so a secret in it would end up in logs.
    Credentials go in MLFLOW_TRACKING_USERNAME/PASSWORD or MLFLOW_TRACKING_TOKEN instead,
    which MLflow sends as headers. Messages never repeat the rejected parts.
    """
    from urllib.parse import urlsplit

    try:
        parts = urlsplit(uri)
        scheme = parts.scheme.lower()
        host = parts.netloc.rpartition("@")[2]
        _ = parts.port  # raises ValueError for a malformed port
    except ValueError:
        raise _invalid() from None
    if scheme not in HTTP_SCHEMES:
        raise UnsupportedTrackingUri(
            f"MLFLOW_TRACKING_URI scheme {scheme or '(none)'!r} is not supported: every run goes to "
            "one MLflow server, so use its http(s)://host:port address (see README, MLflow)."
        )
    if not parts.hostname:
        raise _invalid()
    found = [name for name, present in (("user:password@", "@" in parts.netloc),
                                         ("a query string (?...)", "?" in uri),
                                         ("a fragment (#...)", "#" in uri)) if present]
    if found:
        raise UnsupportedTrackingUri(
            f"MLFLOW_TRACKING_URI for {scheme}://{host}{parts.path} contains {' and '.join(found)}, "
            f"which MLflow would print in run links and errors. {CREDENTIALS_HINT}"
        )
    return f"{scheme}://{host}{parts.path}"


def resolve_tracking_uri() -> str:
    """The validated, normalized address: MLFLOW_TRACKING_URI, else DEFAULT_TRACKING_URI."""
    return validate_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI") or DEFAULT_TRACKING_URI)


GATEWAY_ERRORS = frozenset({502, 503, 504})


def check_server(uri: str, timeout: float = 5.0) -> None:
    """Raise TrackingServerUnavailable unless an MLflow server answers at uri.

    uri is validated (and normalized) first, so it holds no secret and can be printed.
    The request goes through MLflow's own HTTP client with the same credentials
    (MLFLOW_TRACKING_USERNAME/PASSWORD, MLFLOW_TRACKING_TOKEN) and TLS settings
    (MLFLOW_TRACKING_SERVER_CERT_PATH, MLFLOW_TRACKING_INSECURE_TLS) as every later call.
    Any answer counts except a gateway error (502-504, e.g. a proxy in front of a stopped
    server); 401/403 mean an auth layer answered and MLflow reports them itself.
    """
    uri = validate_tracking_uri(uri)
    from mlflow.tracking._tracking_service.utils import get_default_host_creds
    from mlflow.utils.rest_utils import http_request

    try:
        response = http_request(get_default_host_creds(uri), "/health", "GET", max_retries=0,
                                timeout=timeout, raise_on_status=False)
    except Exception as err:  # connection refused, DNS, TLS: MLflow wraps them in MlflowException
        reason = str(err)
    else:
        if response.status_code not in GATEWAY_ERRORS:
            return
        reason = f"HTTP {response.status_code}"
    raise TrackingServerUnavailable(
        f"MLflow tracking server not reachable at {uri} ({reason}). {START_HINT}"
    ) from None


def connect_tracking() -> str:
    """The one place that decides the URI handed to MLflow: validated, normalized, answering.

    Tests replace this function (see tests/conftest.py) to use a temporary SQLite store;
    user configuration cannot select a local store.
    """
    uri = resolve_tracking_uri()
    check_server(uri)
    return uri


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

    # Only connect_tracking()'s return value reaches MLflow: never the raw environment value.
    mlflow.set_tracking_uri(connect_tracking())
    if mlflow.get_experiment_by_name(experiment) is None:
        mlflow.create_experiment(experiment)  # the server's default: mlflow-artifacts:/...
    mlflow.set_experiment(experiment)
