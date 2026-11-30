"""Subprocess helpers shared by checkout, build and suite commands."""

import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Cmd:
    argv: list[str]
    cwd: Path | None = None
    env: dict[str, str] | None = None  # extra variables layered on os.environ


Runner = Callable[[Cmd], int]


class CommandError(RuntimeError):
    def __init__(self, cmd: Cmd, code: int) -> None:
        super().__init__(f"command failed (exit {code}): {' '.join(cmd.argv)}")
        self.cmd = cmd
        self.code = code


def _environment(cmd: Cmd) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    env.update(cmd.env or {})
    return env


def run(cmd: Cmd) -> int:
    """Run `cmd`, streaming its output, and return the exit code."""
    return subprocess.run(cmd.argv, cwd=cmd.cwd, env=_environment(cmd)).returncode


def capture(cmd: Cmd) -> str:
    """Run `cmd` and return its stripped stdout; raise CommandError on failure."""
    proc = subprocess.run(cmd.argv, cwd=cmd.cwd, env=_environment(cmd),
                          stdout=subprocess.PIPE, text=True)
    if proc.returncode != 0:
        raise CommandError(cmd, proc.returncode)
    return proc.stdout.strip()


def run_checked(runner: Runner, cmd: Cmd) -> None:
    code = runner(cmd)
    if code != 0:
        raise CommandError(cmd, code)
