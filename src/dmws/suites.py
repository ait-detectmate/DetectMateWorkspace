"""Test suites: the commands each one runs, and a runner that stops at the first failure."""
from pathlib import Path

from dmws.proc import Cmd, Runner, run
from dmws.repos import PYTHON

SUITES = ("fast", "library", "service")


def suite_commands(name: str, root: Path) -> list[Cmd]:
    if name not in SUITES:
        raise ValueError(f"unknown suite {name!r}; expected one of {SUITES}")
    if name != "fast":
        raise NotImplementedError(f"suite {name!r} is not implemented yet")
    env = str(root / "env")
    return [
        Cmd(["uv", "sync", "--project", env, "--python", PYTHON], cwd=root),
        Cmd(["uv", "run", "--project", env, "--no-sync", "python", "-m", "pytest",
             str(root / "tests/fast"), "-n", "4", "--timeout", "300", "-p", "no:cacheprovider"],
            cwd=root),
    ]


def run_suite(name: str, root: Path, runner: Runner = run) -> int:
    code = 0
    for cmd in suite_commands(name, root):
        code = runner(cmd)
        if code != 0:
            return code
    return code
