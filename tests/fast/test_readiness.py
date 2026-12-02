"""Regression tests for wait_until_running (service readiness polling)."""
import json
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from subprocess import Popen

import pytest

from library_integration_base import wait_until_running

RUNNING = {"status": {"running": True}}


def _make_server(port: int, bodies: list) -> ThreadingHTTPServer:
    """Serve bodies in order on /api/v1/status, repeating the last one."""
    seen: list = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(self.path)
            body = bodies[min(len(seen), len(bodies)) - 1]
            payload = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.seen = seen  # type: ignore[attr-defined]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_returns_once_running() -> None:
    server = _make_server(
        0, [{"status": {"running": False}}, {"status": {"running": False}}, RUNNING])
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}"
        assert wait_until_running(url, timeout=30) == RUNNING
        assert len(server.seen) >= 3  # type: ignore[attr-defined]
    finally:
        server.shutdown()
        server.server_close()


def test_tolerates_refused_connection_until_server_starts() -> None:
    port = _free_port()
    started: list = []
    timer = threading.Timer(1.0, lambda: started.append(_make_server(port, [RUNNING])))
    timer.start()
    try:
        assert wait_until_running(f"http://127.0.0.1:{port}", timeout=30) == RUNNING
    finally:
        timer.cancel()
        for server in started:
            server.shutdown()
            server.server_close()


def test_raises_when_process_exited() -> None:
    proc = Popen([sys.executable, "-c", "pass"])
    proc.wait()
    start = time.monotonic()
    with pytest.raises(RuntimeError, match=str(proc.returncode)):
        wait_until_running(f"http://127.0.0.1:{_free_port()}", proc, timeout=30)
    assert time.monotonic() - start < 5


def test_raises_at_deadline() -> None:
    start = time.monotonic()
    with pytest.raises(RuntimeError, match="not running within"):
        wait_until_running(f"http://127.0.0.1:{_free_port()}", timeout=1.0)
    assert time.monotonic() - start < 4
