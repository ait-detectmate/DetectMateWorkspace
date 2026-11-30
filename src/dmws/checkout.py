"""Fresh checkouts of the workspace and its child repos at exact commits."""

from collections.abc import Callable, Mapping
from pathlib import Path

from dmws.proc import Cmd, Runner, run, run_checked
from dmws.repos import CHILDREN, WORKSPACE, get_repo


def remote_url(slug: str) -> str:
    return f"https://github.com/{slug}.git"


class CheckoutError(RuntimeError):
    pass


def _fetch(path: Path, slug: str, sha: str, runner: Runner, url: Callable[[str], str]) -> None:
    path.mkdir(parents=True, exist_ok=True)
    for argv in (
        ["git", "init", "-q"],
        ["git", "remote", "add", "origin", url(slug)],
        ["git", "fetch", "-q", "--depth", "1", "origin", sha],
        ["git", "checkout", "-q", "--detach", "FETCH_HEAD"],
    ):
        run_checked(runner, Cmd(argv, cwd=path))


def checkout(root: Path, shas: Mapping[str, str], runner: Runner = run,
             url: Callable[[str], str] = remote_url) -> None:
    """Clone the workspace into `root` and each child into `root/<Repo>`."""
    if root.exists() and any(root.iterdir()):
        raise CheckoutError(f"{root} is not empty; ws checkout only fills a fresh directory")
    _fetch(root, get_repo(WORKSPACE).slug, shas[WORKSPACE], runner, url)
    for name in CHILDREN:
        _fetch(root / name, get_repo(name).slug, shas[name], runner, url)
