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


def test_service_suite_installs_upstream_checkouts_over_its_own_lock(tmp_path):
    sync, install, test = suite_commands("service", tmp_path)
    assert sync.env == {"UV_PROJECT_ENVIRONMENT": str(tmp_path / ".ws-venvs/service")}
    assert sync.cwd == tmp_path / "DetectMateService"
    assert sync.argv[-2:] == ["--python", "3.12"]
    assert "--ignore=tests/library_integration" in test.argv
    assert test.argv[0] == str(tmp_path / ".ws-venvs/service/bin/python")
    assert install.argv.count("--reinstall-package") == 2
    assert ["-e", str(tmp_path / "DetectMateLibrary")] == install.argv[-2:]


def test_service_suite_stops_at_first_failure(tmp_path):
    seen: list[Cmd] = []
    assert run_suite("service", tmp_path, _fake([0, 3, 0], seen)) == 3
    assert len(seen) == 2


def _is_ping(cmd: Cmd) -> bool:
    return "ping" in " ".join(cmd.argv) and "exec" in cmd.argv


def _lib_runner(seen: list[Cmd], pytest_code=0, ping_code=0, up_code=0):
    def runner(cmd: Cmd) -> int:
        seen.append(cmd)
        if "up" in cmd.argv and "compose" in cmd.argv:
            return up_code
        if _is_ping(cmd):
            return ping_code
        if "pytest" in cmd.argv:
            return pytest_code
        return 0
    return runner


def _is_down(cmd: Cmd) -> bool:
    return cmd.argv[:2] == ["docker", "compose"] and cmd.argv[-1] == "down"


def test_library_suite_stops_containers_even_when_tests_fail(tmp_path):
    seen: list[Cmd] = []
    assert run_suite("library", tmp_path, _lib_runner(seen, pytest_code=1), sleep=lambda s: None) == 1
    assert _is_down(seen[-1])
    assert any("pytest" in c.argv for c in seen)


def test_library_suite_passes_and_runs_down(tmp_path):
    seen: list[Cmd] = []
    assert run_suite("library", tmp_path, _lib_runner(seen), sleep=lambda s: None) == 0
    assert _is_down(seen[-1])
    pytest_cmd = next(c for c in seen if "pytest" in c.argv)
    assert pytest_cmd.cwd == tmp_path / "DetectMateLibrary"
    assert {"--run-ignored", "--run-ignored-mongo", "--run-ignored-redis"} <= set(pytest_cmd.argv)


def test_library_suite_fails_when_mongo_never_answers(tmp_path):
    seen: list[Cmd] = []
    sleeps: list[float] = []
    assert run_suite("library", tmp_path, _lib_runner(seen, ping_code=7), sleep=sleeps.append) == 7
    assert not any("pytest" in c.argv for c in seen)
    assert _is_down(seen[-1])
    assert sum(1 for c in seen if _is_ping(c)) == 30
    assert len(sleeps) == 29


def test_library_suite_runs_down_when_up_fails(tmp_path):
    seen: list[Cmd] = []
    assert run_suite("library", tmp_path, _lib_runner(seen, up_code=4), sleep=lambda s: None) == 4
    assert _is_down(seen[-1])
    assert not any(_is_ping(c) for c in seen)


def test_library_suite_skips_down_when_install_fails(tmp_path):
    seen: list[Cmd] = []
    assert run_suite("library", tmp_path, _fake([0, 5], seen)) == 5
    assert len(seen) == 2
    assert not any("compose" in c.argv for c in seen)


def test_library_suite_runs_down_on_exception(tmp_path):
    seen: list[Cmd] = []

    def runner(cmd: Cmd) -> int:
        seen.append(cmd)
        if _is_ping(cmd):
            raise RuntimeError("boom")
        return 0

    with pytest.raises(RuntimeError):
        run_suite("library", tmp_path, runner, sleep=lambda s: None)
    assert _is_down(seen[-1])


_OLD_COMPOSE = "tests/test_schemas/compose.yaml"
_NEW_COMPOSE = "tests/unit/test_schemas/compose.yaml"


@pytest.mark.parametrize("present, used", [
    pytest.param([_OLD_COMPOSE], _OLD_COMPOSE, id="old"),
    pytest.param([_NEW_COMPOSE], _NEW_COMPOSE, id="new"),
    pytest.param([_OLD_COMPOSE, _NEW_COMPOSE], _NEW_COMPOSE, id="both"),
    pytest.param([], _NEW_COMPOSE, id="neither"),
])
def test_library_suite_picks_the_compose_file(present, used, tmp_path):
    library = tmp_path / "DetectMateLibrary"
    for path in present:
        (library / path).parent.mkdir(parents=True)
        (library / path).touch()
    seen: list[Cmd] = []
    assert run_suite("library", tmp_path, _lib_runner(seen), sleep=lambda s: None) == 0
    assert {c.argv[3] for c in seen if c.argv[0] == "docker"} == {str(library / used)}


@pytest.mark.parametrize("name", ["library", "service"])
def test_pytest_step_has_suite_venv_on_path(name, tmp_path):
    test = next(c for c in suite_commands(name, tmp_path) if "pytest" in c.argv)
    venv = tmp_path / ".ws-venvs" / name
    assert test.env is not None
    assert test.env["VIRTUAL_ENV"] == str(venv)
    assert test.env["PATH"].startswith(f"{venv}/bin:")
