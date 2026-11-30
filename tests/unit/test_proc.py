import sys

import pytest

from dmws.proc import Cmd, CommandError, capture, run, run_checked


def test_run_drops_virtual_env(monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", "/somewhere")
    probe = [sys.executable, "-c", "import os,sys; sys.exit(1 if 'VIRTUAL_ENV' in os.environ else 0)"]
    assert run(Cmd(probe)) == 0
    assert run(Cmd(probe, env={"VIRTUAL_ENV": "/x"})) == 1


def test_run_layers_env_and_cwd(tmp_path):
    code = (
        "import os,sys; "
        "sys.exit(0 if os.environ['WS_X'] == '1' and os.getcwd() == sys.argv[1] else 1)"
    )
    probe = [sys.executable, "-c", code, str(tmp_path.resolve())]
    assert run(Cmd(probe, cwd=tmp_path, env={"WS_X": "1"})) == 0


def test_run_checked_raises_with_code():
    cmd = Cmd([sys.executable, "-c", "import sys; sys.exit(3)"])
    with pytest.raises(CommandError) as err:
        run_checked(run, cmd)
    assert err.value.code == 3
    assert err.value.cmd == cmd
    assert "exit 3" in str(err.value)


def test_capture_returns_stripped_stdout_and_raises(monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", "/somewhere")
    ok = Cmd([sys.executable, "-c", "import os; print('v' if 'VIRTUAL_ENV' in os.environ else 'none')"])
    assert capture(ok) == "none"
    with pytest.raises(CommandError):
        capture(Cmd([sys.executable, "-c", "import sys; sys.exit(2)"]))
