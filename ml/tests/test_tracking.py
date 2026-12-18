"""Tracking address: MLFLOW_TRACKING_URI first, and a clear error when the server is down."""

from __future__ import annotations

import http.server
import socket
import threading

import pytest

from volley_ml import tracking


def free_port() -> int:
    """A local port with nothing listening on it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_default_uri_is_the_local_server(monkeypatch):
    monkeypatch.delenv("MLFLOW_TRACKING_URI", raising=False)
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


def test_any_http_answer_counts_as_reachable():
    class Refuse(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(401)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Refuse)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        tracking.check_server(f"http://127.0.0.1:{server.server_port}")
    finally:
        server.shutdown()
        server.server_close()


def test_non_http_uris_are_not_checked():
    tracking.check_server("sqlite:///does/not/matter.db")
