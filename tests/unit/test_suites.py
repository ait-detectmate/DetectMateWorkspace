from pathlib import Path

import pytest

from dmws.proc import Cmd
from dmws.suites import run_suite, suite_commands


def test_fast_commands(tmp_path):
    sync, test = suite_commands("fast", tmp_path)
    assert sync.argv == ["uv", "sync", "--project", str(tmp_path / "env"), "--python", "3.12"]
    assert test.argv[-7:] == [str(tmp_path / "tests/fast"), "-n", "4", "--timeout", "300",
                              "-p", "no:cacheprovider"]
    assert sync.cwd == tmp_path and test.cwd == tmp_path


def _fake(codes: list[int], seen: list[Cmd]):
    def runner(cmd: Cmd) -> int:
        seen.append(cmd)
        return codes[len(seen) - 1]
    return runner


def test_fast_suite_returns_pytest_exit_code(tmp_path):
    seen: list[Cmd] = []
    assert run_suite("fast", tmp_path, _fake([0, 1], seen)) == 1
    assert len(seen) == 2


def test_fast_suite_stops_after_failed_sync(tmp_path):
    seen: list[Cmd] = []
    assert run_suite("fast", tmp_path, _fake([2, 0], seen)) == 2
    assert len(seen) == 1


def test_unknown_suite_raises(tmp_path: Path):
    with pytest.raises(ValueError):
        suite_commands("nope", tmp_path)
    with pytest.raises(ValueError):
        run_suite("nope", tmp_path)


@pytest.mark.parametrize("name", ["library", "service"])
def test_later_suites_not_implemented(name, tmp_path):
    with pytest.raises(NotImplementedError):
        suite_commands(name, tmp_path)
