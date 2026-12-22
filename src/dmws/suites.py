"""Test suites: the commands each one runs, and a runner that stops at the first failure."""
import os
import time
from collections.abc import Callable
from pathlib import Path

from dmws.proc import Cmd, Runner, run
from dmws.repos import PYTHON

SUITES = ("fast", "library", "service")


PING_TRIES = 30
# The second path is for Library commits whose tests aren't under tests/unit yet.
_COMPOSE_FILES = ("tests/unit/test_schemas/compose.yaml", "tests/test_schemas/compose.yaml")


def _fast(root: Path) -> list[Cmd]:
    env = str(root / "env")
    return [
        Cmd(["uv", "sync", "--project", env, "--python", PYTHON], cwd=root),
        Cmd(["uv", "run", "--project", env, "--no-sync", "python", "-m", "pytest",
             str(root / "tests/fast"), "-n", "4", "--timeout", "300", "-p", "no:cacheprovider"],
            cwd=root),
    ]


def _venv_env(venv: Path) -> dict[str, str]:
    """Activate a suite venv for a test run: some tests start its console scripts by name."""
    return {"VIRTUAL_ENV": str(venv), "PATH": f"{venv / 'bin'}{os.pathsep}{os.environ.get('PATH', '')}"}


def _sync(venv: Path, cwd: Path) -> Cmd:
    return Cmd(["uv", "sync", "--dev", "--python", PYTHON], cwd=cwd,
               env={"UV_PROJECT_ENVIRONMENT": str(venv)})


def _service(root: Path) -> list[Cmd]:
    venv, cwd = root / ".ws-venvs/service", root / "DetectMateService"
    # Without --reinstall-package uv keeps the PyPI copies of the upstream packages.
    install = Cmd(["uv", "pip", "install", "--python", str(venv / "bin/python"),
                   "--reinstall-package", "detectmatelibrary",
                   "--reinstall-package", "detectmateperformance",
                   "-e", str(root / "DetectMatePerformance"), "-e", str(root / "DetectMateLibrary")],
                  cwd=cwd)
    test = Cmd([str(venv / "bin/python"), "-m", "pytest", "-q", "-n", "4", "-p", "no:cacheprovider",
                "--ignore=tests/library_integration"], cwd=cwd, env=_venv_env(venv))
    return [_sync(venv, cwd), install, test]


def _library_setup(root: Path) -> list[Cmd]:
    venv, cwd = root / ".ws-venvs/library", root / "DetectMateLibrary"
    install = Cmd(["uv", "pip", "install", "--python", str(venv / "bin/python"),
                   "--reinstall-package", "detectmateperformance",
                   "-e", str(root / "DetectMatePerformance")], cwd=cwd)
    return [_sync(venv, cwd), install]


def _compose(root: Path, *args: str) -> Cmd:
    cwd = root / "DetectMateLibrary"
    path = next((p for p in _COMPOSE_FILES if (cwd / p).exists()), _COMPOSE_FILES[0])
    return Cmd(["docker", "compose", "-f", str(cwd / path), *args], cwd=cwd)


def _library_pings(root: Path) -> list[Cmd]:
    return [
        _compose(root, "exec", "-T", "mongo", "mongosh", "--quiet", "--eval",
                 'db.adminCommand("ping")'),
        _compose(root, "exec", "-T", "redis", "redis-cli", "ping"),
    ]


def _library_pytest(root: Path) -> Cmd:
    venv, cwd = root / ".ws-venvs/library", root / "DetectMateLibrary"
    return Cmd([str(venv / "bin/python"), "-m", "pytest", "-q", "--run-ignored",
                "--run-ignored-mongo", "--run-ignored-redis", "-p", "no:cacheprovider"], cwd=cwd,
               env=_venv_env(venv))


def suite_commands(name: str, root: Path) -> list[Cmd]:
    """The commands of a suite. For `library` the pings are each retried by run_suite."""
    if name == "fast":
        return _fast(root)
    if name == "service":
        return _service(root)
    if name == "library":
        return [*_library_setup(root), _compose(root, "up", "-d"), *_library_pings(root),
                _library_pytest(root), _compose(root, "down")]
    raise ValueError(f"unknown suite {name!r}; expected one of {SUITES}")


def _wait_for(cmd: Cmd, runner: Runner, sleep: Callable[[float], None]) -> int:
    code = 1
    for attempt in range(PING_TRIES):
        code = runner(cmd)
        if code == 0:
            return 0
        if attempt < PING_TRIES - 1:
            sleep(1)
    return code


def _run_library(root: Path, runner: Runner, sleep: Callable[[float], None]) -> int:
    for cmd in _library_setup(root):
        code = runner(cmd)
        if code != 0:
            return code
    try:
        code = runner(_compose(root, "up", "-d"))
        if code != 0:
            return code
        for ping in _library_pings(root):
            code = _wait_for(ping, runner, sleep)
            if code != 0:
                return code
        return runner(_library_pytest(root))
    finally:
        runner(_compose(root, "down"))


def run_suite(name: str, root: Path, runner: Runner = run,
              sleep: Callable[[float], None] = time.sleep) -> int:
    if name == "library":
        return _run_library(root, runner, sleep)
    code = 0
    for cmd in suite_commands(name, root):
        code = runner(cmd)
        if code != 0:
            return code
    return code
