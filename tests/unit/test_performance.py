import subprocess
from pathlib import Path

import pytest

from dmws.performance import build_performance
from dmws.proc import Cmd, CommandError

SO = "bind_class.cpython-312-x86_64-linux-gnu.so"


def make_root(tmp_path: Path) -> tuple[Path, str]:
    root = tmp_path / "root"
    perf = root / "DetectMatePerformance"
    perf.mkdir(parents=True)
    g = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
    subprocess.run([*g, "init", "-q"], cwd=perf, check=True)
    (perf / "a").write_text("a")
    subprocess.run([*g, "add", "a"], cwd=perf, check=True)
    subprocess.run([*g, "commit", "-q", "-m", "x"], cwd=perf, check=True)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=perf, check=True,
                         capture_output=True, text=True).stdout.strip()
    return root, sha


def dest_of(root: Path) -> Path:
    return root / "DetectMatePerformance/src/detectmateperformance/lib" / SO


def test_cache_hit_copies_without_compiling(tmp_path):
    root, sha = make_root(tmp_path)
    cache = tmp_path / "cache"
    (cache / sha).mkdir(parents=True)
    (cache / sha / SO).write_text("cached")
    seen: list[Cmd] = []

    def fake(cmd: Cmd) -> int:
        seen.append(cmd)
        return 0

    out = build_performance(root, cache, runner=fake, so=SO)
    assert out == dest_of(root)
    assert out.read_text() == "cached"
    assert seen == []


def test_cache_miss_compiles_with_venv_and_stores(tmp_path):
    root, sha = make_root(tmp_path)
    cache = tmp_path / "cache"
    seen: list[Cmd] = []

    def fake(cmd: Cmd) -> int:
        seen.append(cmd)
        if cmd.argv == ["sh", "compile.sh"]:
            dest_of(root).parent.mkdir(parents=True, exist_ok=True)
            dest_of(root).write_text("built")
        return 0

    out = build_performance(root, cache, runner=fake, so=SO)
    assert out == dest_of(root)
    assert [c.argv for c in seen] == [["uv", "sync", "--python", "3.12"], ["sh", "compile.sh"]]
    perf = root / "DetectMatePerformance"
    assert all(c.cwd == perf for c in seen)
    venv = str(root / ".ws-venvs" / "performance")
    assert seen[0].env == {"UV_PROJECT_ENVIRONMENT": venv}
    assert seen[1].env is not None and seen[1].env["VIRTUAL_ENV"].endswith(".ws-venvs/performance")
    assert (cache / sha / SO).read_text() == "built"


def test_no_cache_dir_compiles_and_stores_nothing(tmp_path):
    root, _ = make_root(tmp_path)

    def fake(cmd: Cmd) -> int:
        if cmd.argv == ["sh", "compile.sh"]:
            dest_of(root).parent.mkdir(parents=True, exist_ok=True)
            dest_of(root).write_text("built")
        return 0

    assert build_performance(root, None, runner=fake, so=SO) == dest_of(root)


def test_compile_failure_raises_and_caches_nothing(tmp_path):
    root, sha = make_root(tmp_path)
    cache = tmp_path / "cache"

    def fake(cmd: Cmd) -> int:
        return 1 if cmd.argv == ["sh", "compile.sh"] else 0

    with pytest.raises(CommandError):
        build_performance(root, cache, runner=fake, so=SO)
    assert not (cache / sha).exists()
