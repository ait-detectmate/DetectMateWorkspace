from pathlib import Path
import time
import json
import signal
import socket
import yaml
import sys
import urllib.error
import urllib.request
from subprocess import Popen, TimeoutExpired


AUDIT_LOG = str(Path(__file__).parent / "audit.log")


def free_port() -> str:
    """Return an OS-assigned free TCP port on localhost.

    Used instead of hardcoded ports so parallel test workers (pytest-
    xdist) don't race to bind the same port.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return str(s.getsockname()[1])


def wait_until_running(url: str, proc: Popen | None = None, timeout: float = 60.0) -> dict:
    """Poll ``{url}/api/v1/status`` until the service reports it is running.

    Polls in-process (no subprocess), so a slow interpreter start under load
    cannot make the probe itself time out. Connection errors, non-200
    responses and invalid JSON count as "not ready yet". Raises RuntimeError
    if ``proc`` exits or the deadline passes.
    """
    deadline = time.monotonic() + timeout
    last_error = "no response yet"
    while True:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f"Service process for {url} exited with code {proc.returncode}")
        try:
            with urllib.request.urlopen(f"{url}/api/v1/status", timeout=2) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read())
                    if data.get("status", {}).get("running"):
                        return data
                    last_error = "service not running yet"
                else:
                    last_error = f"HTTP {resp.status}"
        except (urllib.error.URLError, OSError, ValueError, AttributeError) as e:
            # URLError, ConnectionError, socket timeouts (OSError), invalid JSON (ValueError)
            last_error = repr(e)
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Service at {url} not running within {timeout}s (last error: {last_error})")
        time.sleep(0.5)


def start_service(module_path, settings, config, settings_file, config_file):
    with open(settings_file, "w") as f:
        yaml.dump(settings, f)
    with open(config_file, "w") as f:
        yaml.dump(config, f)
    url = f"http://{settings['http_host']}:{settings['http_port']}"
    proc = Popen([sys.executable, "-m", "service.cli", "--settings",
                 str(settings_file), "--config", str(config_file)], cwd=module_path)

    try:
        wait_until_running(url, proc)
    except RuntimeError:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except TimeoutExpired:
            proc.kill()
            proc.wait()
        raise
    return proc, url


def cleanup_service(module_path, proc, url):
    stop = Popen([sys.executable, "-m", "service.client", "--url", url, "stop"], cwd=module_path)
    try:
        stop.communicate(timeout=5)
    except TimeoutExpired:
        # Slow stop client: reap it and fall through to SIGINT/kill below
        stop.kill()
        stop.wait()
    proc.send_signal(signal.SIGINT)
    try:
        proc.wait(timeout=5)
    except TimeoutExpired:
        # If it doesn't exit, force kill
        proc.kill()
        proc.wait()
    except Exception:  # skip any other exception and continue testing
        pass
