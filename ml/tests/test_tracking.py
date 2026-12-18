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
def loopback_server(status: int = 200, need_auth: bool = False, tls: ssl.SSLContext | None = None):
    """A loopback HTTP(S) server answering every GET with `status`.

    With need_auth it answers 401 unless the request carries USER:PASSWORD as Basic auth.
    Yields (port, list of the Authorization headers it received).
    """
    seen: list[str | None] = []
    expected = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            auth = self.headers.get("Authorization")
            seen.append(auth)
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
def no_tracking_env(monkeypatch):
    for var in ("MLFLOW_TRACKING_URI", "MLFLOW_TRACKING_SERVER_CERT_PATH", "MLFLOW_TRACKING_INSECURE_TLS",
                "MLFLOW_TRACKING_USERNAME", "MLFLOW_TRACKING_PASSWORD", "MLFLOW_TRACKING_TOKEN"):
        monkeypatch.delenv(var, raising=False)


def test_default_uri_is_the_local_server():
    assert tracking.tracking_uri() == tracking.DEFAULT_TRACKING_URI == "http://127.0.0.1:5000"


def test_env_var_overrides_the_default(monkeypatch):
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://mlflow.example:8080")
    assert tracking.tracking_uri() == "http://mlflow.example:8080"


def test_down_server_raises_with_start_hint(monkeypatch, tmp_path):
    uri = f"http://127.0.0.1:{free_port()}"
    monkeypatch.setenv("MLFLOW_TRACKING_URI", uri)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(tracking.TrackingServerUnavailable) as err:
        tracking.setup_mlflow("test")
    assert uri in str(err.value)
    assert "docker compose up -d" in str(err.value)
    # Nothing was logged to a local fallback store.
    assert list(tmp_path.iterdir()) == []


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


def test_credentials_in_url_are_sent_like_mlflow_does():
    with loopback_server(need_auth=True) as (port, seen):
        tracking.check_server(f"http://{USER}:{PASSWORD}@127.0.0.1:{port}")
    assert seen and seen[-1] == "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()


def test_credentials_in_url_never_appear_in_the_error(monkeypatch, capsys, caplog):
    caplog.set_level("DEBUG")
    port = free_port()
    monkeypatch.setenv("MLFLOW_TRACKING_URI", f"http://{USER}:{PASSWORD}@127.0.0.1:{port}")
    with pytest.raises(tracking.TrackingServerUnavailable) as err:
        tracking.setup_mlflow("test")
    message = str(err.value)
    assert PASSWORD not in message
    assert f"http://***@127.0.0.1:{port}" in message
    assert err.value.__cause__ is None and err.value.__suppress_context__
    out = capsys.readouterr()
    assert PASSWORD not in out.out + out.err + caplog.text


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


def test_redact_uri():
    assert tracking.redact_uri("http://u:p@host:5000/x") == "http://***@host:5000/x"
    assert tracking.redact_uri("http://host:5000") == "http://host:5000"
    assert tracking._scrub("GET https://u:p%40ss@h/x failed (p@ss)", "https://u:p%40ss@h") == "GET https://***@h/x failed (***)"


def test_non_http_uris_are_not_checked():
    tracking.check_server("sqlite:///does/not/matter.db")
