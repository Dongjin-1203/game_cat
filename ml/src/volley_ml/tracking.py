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


class UnsupportedTrackingUri(ValueError):
    """MLFLOW_TRACKING_URI carries credentials or other values that must not be printed."""


HTTP_SCHEMES = frozenset({"http", "https"})
# An explicit local SQLite store (tests, or reading an old worktree's mlflow.db on purpose).
LOCAL_SCHEMES = frozenset({"sqlite"})
CREDENTIALS_HINT = (
    "Use the bare server address (http(s)://host:port) and put credentials in "
    "MLFLOW_TRACKING_USERNAME and MLFLOW_TRACKING_PASSWORD, or MLFLOW_TRACKING_TOKEN (see README, MLflow)."
)


def uri_scheme(uri: str) -> str:
    """The lower-cased scheme of uri; MLflow compares schemes case-insensitively."""
    from urllib.parse import urlsplit

    try:
        return urlsplit(uri).scheme.lower()
    except ValueError:
        raise UnsupportedTrackingUri(f"MLFLOW_TRACKING_URI is not a valid URI. {CREDENTIALS_HINT}") from None


def validate_tracking_uri(uri: str) -> str:
    """Return the lower-cased scheme of uri, or raise UnsupportedTrackingUri.

    Only http(s) servers (and an explicit sqlite: store) are supported. An http(s) URI
    with user:password@, a query string or a fragment is refused: MLflow prints the
    tracking URI in run links and error messages, so a secret in it would end up in
    logs. Credentials go in MLFLOW_TRACKING_USERNAME/PASSWORD or MLFLOW_TRACKING_TOKEN
    instead, which MLflow sends as headers. Messages never repeat the rejected parts.
    """
    from urllib.parse import urlsplit

    scheme = uri_scheme(uri)
    if scheme in LOCAL_SCHEMES:
        return scheme
    if scheme not in HTTP_SCHEMES:
        raise UnsupportedTrackingUri(
            f"MLFLOW_TRACKING_URI scheme {scheme or '(none)'!r} is not supported: use the MLflow "
            "server's http(s)://host:port address (see README, MLflow)."
        )
    try:
        parts = urlsplit(uri)
        host = parts.netloc.rpartition("@")[2]
        _ = parts.port  # raises ValueError for a malformed port
    except ValueError:
        raise UnsupportedTrackingUri(f"MLFLOW_TRACKING_URI is not a valid URI. {CREDENTIALS_HINT}") from None
    found = [name for name, present in (("user:password@", "@" in parts.netloc),
                                         ("a query string (?...)", "?" in uri),
                                         ("a fragment (#...)", "#" in uri)) if present]
    if found:
        raise UnsupportedTrackingUri(
            f"MLFLOW_TRACKING_URI for {scheme}://{host}{parts.path} contains {' and '.join(found)}, "
            f"which MLflow would print in run links and errors. {CREDENTIALS_HINT}"
        )
    return scheme


GATEWAY_ERRORS = frozenset({502, 503, 504})


def check_server(uri: str, timeout: float = 5.0) -> None:
    """Raise TrackingServerUnavailable unless an http(s) MLflow server answers at uri.

    uri is first checked with validate_tracking_uri(), so it holds no secret and can be
    printed. The request goes through MLflow's own HTTP client with the same credentials
    (MLFLOW_TRACKING_USERNAME/PASSWORD, MLFLOW_TRACKING_TOKEN) and TLS settings
    (MLFLOW_TRACKING_SERVER_CERT_PATH, MLFLOW_TRACKING_INSECURE_TLS) as every later call.
    Any answer counts except a gateway error (502-504, e.g. a proxy in front of a stopped
    server); 401/403 mean an auth layer answered and MLflow reports them itself.
    A sqlite: store (tests) is not checked; any other scheme is refused.
    """
    if validate_tracking_uri(uri) not in HTTP_SCHEMES:
        return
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
    check_server(uri)  # validates uri first: nothing secret reaches mlflow.set_tracking_uri
    mlflow.set_tracking_uri(uri)
    if mlflow.get_experiment_by_name(experiment) is None:
        artifact_location = None
        if uri_scheme(uri) in LOCAL_SCHEMES:
            artifact_location = (ML_DIR / "mlartifacts").resolve().as_uri()
        mlflow.create_experiment(experiment, artifact_location=artifact_location)
    mlflow.set_experiment(experiment)
