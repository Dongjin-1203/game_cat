"""Tracking address: MLFLOW_TRACKING_URI first, and a clear error when the server is down.

The pre-check must reach a server exactly as MLflow's own client does (credentials in
the URL, MLflow's TLS settings) and must never print credentials.
"""

from __future__ import annotations

import base64
import datetime
import http.server
import ipaddress
import socket
import ssl
import threading
from contextlib import contextmanager

import pytest

from volley_ml import tracking

# Synthetic credentials, only ever sent to a loopback test server.
USER, PASSWORD = "tester", "synthetic-pw-123"


def free_port() -> int:
    """A local port with nothing listening on it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def loopback_server(status: int = 200, need_auth: bool = False, tls: ssl.SSLContext | None = None,
                    api_drops: bool = False, paths: list[str] | None = None):
    """A loopback HTTP(S) server answering every GET with `status`.

    With need_auth it answers 401 unless the request carries USER:PASSWORD as Basic auth.
    With api_drops it answers /health with 200 and closes the connection on any other path.
    Request paths are appended to `paths` when given.
    Yields (port, list of the Authorization headers it received).
    """
    seen: list[str | None] = []
    expected = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            auth = self.headers.get("Authorization")
            seen.append(auth)
            if paths is not None:
                paths.append(self.path)
            if api_drops:
                if self.path.split("?")[0] != "/health":
                    self.close_connection = True
                    return
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(401 if need_auth and auth != expected else status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    if tls is not None:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port, seen
    finally:
        server.shutdown()
        server.server_close()


def self_signed_cert(tmp_path):
    """A self-signed certificate for 127.0.0.1; returns (cert path, key path)."""
    pytest.importorskip("cryptography")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), True)
        .sign(key, hashes.SHA256())
    )
    cert_path, key_path = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    return cert_path, key_path


@pytest.fixture(autouse=True)
def no_tracking_env(monkeypatch, tmp_path):
    # MLflow also reads Basic credentials from ~/.mlflow/credentials: use an empty home.
    home = tmp_path / "home"
    home.mkdir()
    for var in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(var, str(home))
    monkeypatch.delenv("HOMEDRIVE", raising=False)
    monkeypatch.delenv("HOMEPATH", raising=False)
    for var in ("MLFLOW_TRACKING_URI", "MLFLOW_TRACKING_SERVER_CERT_PATH", "MLFLOW_TRACKING_INSECURE_TLS",
                "MLFLOW_TRACKING_USERNAME", "MLFLOW_TRACKING_PASSWORD", "MLFLOW_TRACKING_TOKEN"):
        monkeypatch.delenv(var, raising=False)


def test_default_uri_is_the_local_server():
    assert tracking.resolve_tracking_uri() == tracking.DEFAULT_TRACKING_URI == "http://127.0.0.1:5000"


def test_env_var_overrides_the_default(monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "HTTP://mlflow.example:8080")
    assert tracking.resolve_tracking_uri() == "http://mlflow.example:8080"


@pytest.mark.parametrize(("raw", "normalized"), [
    ("http://127.0.0.1:5000", "http://127.0.0.1:5000"),
    ("HTTP://127.0.0.1:5000", "http://127.0.0.1:5000"),
    ("hTtPs://Mlflow.Example/base/", "https://Mlflow.Example/base/"),
])
def test_validate_returns_the_normalized_uri(raw, normalized):
    assert tracking.validate_tracking_uri(raw) == normalized


@contextmanager
def restore_mlflow_uri():
    import mlflow

    before = mlflow.get_tracking_uri()
    try:
        yield before
    finally:
        mlflow.set_tracking_uri(before)


@pytest.mark.parametrize("scheme", ["HTTP", "hTtP"])
def test_mlflow_gets_the_normalized_uri_not_the_raw_value(scheme, monkeypatch):
    """Whatever case the user types, MLflow's global URI is the validated, lower-case one."""
    import mlflow

    monkeypatch.setenv("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
    with restore_mlflow_uri(), loopback_server(api_drops=True) as (port, _):
        monkeypatch.setenv("MLFLOW_TRACKING_URI", f"{scheme}://127.0.0.1:{port}")
        with pytest.raises(Exception):  # the test server drops the experiment lookup
            tracking.setup_mlflow("test")
        assert mlflow.get_tracking_uri() == f"http://127.0.0.1:{port}"


@pytest.mark.parametrize("scheme", ["sqlite", "SQLite", "SQLITE"])
def test_local_sqlite_store_is_rejected_before_mlflow(scheme, monkeypatch, tmp_path):
    """Review case: SQLite:/// passed validation and reached SQLAlchemy as typed.

    All runs go to one server, so user configuration cannot pick a local store in any
    case; tests get their SQLite store through conftest's mlflow_tmp instead.
    """
    import mlflow

    db = tmp_path / "local.db"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"{scheme}:///{db.as_posix()}")
    with restore_mlflow_uri() as before:
        with pytest.raises(ValueError) as err:
            tracking.setup_mlflow("review")
        assert type(err.value).__name__ == "UnsupportedTrackingUri"
        assert mlflow.get_tracking_uri() == before
    assert not db.exists()


@pytest.mark.parametrize("uri", ["http://", "https://", "http:///runs", "http://:5000"])
def test_uri_without_host_is_a_config_error(uri):
    with pytest.raises(tracking.UnsupportedTrackingUri):
        tracking.check_server(uri)


def test_down_server_raises_with_start_hint(monkeypatch, tmp_path):
    uri = f"http://127.0.0.1:{free_port()}"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    with pytest.raises(tracking.TrackingServerUnavailable) as err:
        tracking.setup_mlflow("test")
    assert uri in str(err.value)
    assert "docker compose up -d" in str(err.value)
    # Nothing was logged to a local fallback store.
    assert list(work.iterdir()) == []


@pytest.mark.parametrize("status", [200, 401, 403, 404])
def test_any_non_gateway_answer_counts_as_reachable(status):
    # 401/403: an auth layer answered, so the server is up; MLflow reports the auth error itself.
    with loopback_server(status) as (port, _):
        tracking.check_server(f"http://127.0.0.1:{port}")


@pytest.mark.parametrize("status", [502, 503, 504])
def test_gateway_errors_raise_with_start_hint(status):
    # A proxy in front of a stopped server (e.g. a tunnel to Cloud Run) answers 502-504.
    with loopback_server(status) as (port, _):
        with pytest.raises(tracking.TrackingServerUnavailable) as err:
            tracking.check_server(f"http://127.0.0.1:{port}")
    assert str(status) in str(err.value)
    assert "docker compose up -d" in str(err.value)


SECRET_URIS = [
    # Review cases: Basic credentials in the userinfo, a token in the query string,
    # and the same with an upper- or mixed-case scheme (MLflow treats schemes case-insensitively).
    "http://{user}:{password}@127.0.0.1:{port}",
    "http://127.0.0.1:{port}?token={password}",
    "http://127.0.0.1:{port}/?access_token={password}",
    "http://127.0.0.1:{port}#{password}",
    "HTTP://{user}:{password}@127.0.0.1:{port}",
    "hTtP://127.0.0.1:{port}?token={password}",
    "HTTPS://127.0.0.1:{port}#{password}",
]


@pytest.mark.parametrize("template", SECRET_URIS)
def test_uri_with_secrets_is_rejected_before_any_request(template, monkeypatch, capsys, caplog):
    """Credentials only go through MLFLOW_TRACKING_USERNAME/PASSWORD or TOKEN, never the URI.

    The server answers /health and closes the connection on every MLflow API call (and a
    real server would print the URI in its "View run" links), so any request made with
    the URI would leak it; the URI must be refused before one is sent or MLflow is set up.
    """
    import mlflow

    caplog.set_level("DEBUG")
    with loopback_server(status=503, api_drops=True) as (port, seen):
        uri = template.format(user=USER, password=PASSWORD, port=port)
        monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
        monkeypatch.setenv("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
        before = mlflow.get_tracking_uri()
        with pytest.raises(Exception) as err:
            tracking.setup_mlflow("test")
        with pytest.raises(Exception) as direct:
            tracking.check_server(uri)
    message = str(err.value)
    assert PASSWORD not in message
    assert PASSWORD not in str(direct.value)
    assert seen == []
    assert mlflow.get_tracking_uri() == before
    assert isinstance(err.value, ValueError) and type(err.value).__name__ == "UnsupportedTrackingUri"
    assert isinstance(direct.value, ValueError)
    assert "MLFLOW_TRACKING_USERNAME" in message and "MLFLOW_TRACKING_TOKEN" in message
    assert err.value.__cause__ is None
    out = capsys.readouterr()
    assert PASSWORD not in out.out + out.err + caplog.text


@pytest.mark.parametrize("scheme", ["http", "HTTP", "hTtP"])
def test_scheme_case_does_not_skip_the_pre_check(scheme, monkeypatch):
    """Review case: HTTP://... must go through /health first, like http://..."""
    paths: list[str] = []
    with loopback_server(api_drops=True, paths=paths) as (port, _):
        uri = f"{scheme}://127.0.0.1:{port}"
        tracking.check_server(uri)
        assert paths == ["/health"]
    with pytest.raises(tracking.TrackingServerUnavailable):
        tracking.check_server(f"{scheme}://127.0.0.1:{free_port()}")


@pytest.mark.parametrize("uri", ["ftp://127.0.0.1:5000", "postgresql://db/mlflow", "databricks", "mlruns",
                                 "C:/mlflow/mlruns", "file:///tmp/mlruns"])
def test_unsupported_schemes_are_rejected(uri, monkeypatch):
    import mlflow

    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    before = mlflow.get_tracking_uri()
    with pytest.raises(ValueError) as err:
        tracking.setup_mlflow("test")
    assert type(err.value).__name__ == "UnsupportedTrackingUri"
    assert mlflow.get_tracking_uri() == before


def test_unparsable_uri_is_a_config_error_without_its_input():
    with pytest.raises(ValueError) as err:
        tracking.check_server(f"http://[{PASSWORD}]:17017")
    assert type(err.value).__name__ == "UnsupportedTrackingUri"
    assert PASSWORD not in str(err.value)
    assert err.value.__cause__ is None and err.value.__suppress_context__


def test_basic_auth_comes_from_mlflow_env_vars(monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_USERNAME", USER)
    monkeypatch.setenv("MLFLOW_TRACKING_PASSWORD", PASSWORD)
    with loopback_server(need_auth=True) as (port, seen):
        tracking.check_server(f"http://127.0.0.1:{port}")
    assert seen == ["Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()]


def test_bearer_token_comes_from_mlflow_env_var(monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_TOKEN", PASSWORD)
    with loopback_server() as (port, seen):
        tracking.check_server(f"http://127.0.0.1:{port}")
    assert seen == [f"Bearer {PASSWORD}"]


def test_https_uses_mlflow_server_cert_path(monkeypatch, tmp_path):
    cert, key = self_signed_cert(tmp_path)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert, key)
    with loopback_server(tls=tls) as (port, _):
        uri = f"https://127.0.0.1:{port}"
        # Without MLflow's CA setting the certificate is not trusted ...
        with pytest.raises(tracking.TrackingServerUnavailable):
            tracking.check_server(uri)
        # ... and with it the pre-check trusts it, as MLflow's client does.
        monkeypatch.setenv("MLFLOW_TRACKING_SERVER_CERT_PATH", str(cert))
        tracking.check_server(uri)


def test_connect_tracking_is_the_single_source_of_the_uri(monkeypatch):
    calls = []
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "HTTP://127.0.0.1:1")
    monkeypatch.setattr(tracking, "check_server", lambda uri: calls.append(uri))
    assert tracking.connect_tracking() == "http://127.0.0.1:1"
    assert calls == ["http://127.0.0.1:1"]
