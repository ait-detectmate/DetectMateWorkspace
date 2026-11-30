"""Build the Performance C++ extension, with a per-commit cache."""

import shutil
from pathlib import Path

from dmws.proc import Cmd, Runner, capture, run, run_checked
from dmws.repos import PYTHON


def so_name(python: str = PYTHON) -> str:
    suffix = capture(Cmd([
        "uv", "run", "--no-project", "--python", python, "python", "-c",
        "import sysconfig; print(sysconfig.get_config_var('EXT_SUFFIX'))",
    ]))
    return "bind_class" + suffix


def build_performance(root: Path, cache_dir: Path | None, runner: Runner = run,
                      so: str | None = None) -> Path:
    """Install the compiled extension into the checkout and return its path."""
    perf = root / "DetectMatePerformance"
    sha = capture(Cmd(["git", "-C", str(perf), "rev-parse", "HEAD"]))
    so = so or so_name()
    dest = perf / "src/detectmateperformance/lib" / so
    cached = cache_dir / sha / so if cache_dir is not None else None
    if cached is not None and cached.exists():
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(cached, dest)
        return dest
    venv = root / ".ws-venvs" / "performance"
    run_checked(runner, Cmd(["uv", "sync", "--python", PYTHON], cwd=perf,
                            env={"UV_PROJECT_ENVIRONMENT": str(venv)}))
    run_checked(runner, Cmd(["sh", "compile.sh"], cwd=perf, env={"VIRTUAL_ENV": str(venv)}))
    if cached is not None:
        cached.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dest, cached)
    return dest
