import subprocess
from pathlib import Path

import pytest

from dmws.checkout import CheckoutError, checkout, remote_url
from dmws.proc import Cmd
from dmws.repos import REPO_NAMES, WORKSPACE


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
        cwd=cwd, check=True, capture_output=True, text=True,
    ).stdout.strip()


def make_remotes(tmp_path: Path) -> dict[str, str]:
    shas = {}
    for name in REPO_NAMES:
        bare = tmp_path / "remotes" / "ait-detectmate" / name
        bare.mkdir(parents=True)
        git(bare, "init", "-q", "--bare")
        git(bare, "config", "uploadpack.allowAnySHA1InWant", "true")
        work = tmp_path / "work" / name
        work.mkdir(parents=True)
        git(work, "init", "-q")
        (work / "f.txt").write_text(name)
        git(work, "add", "f.txt")
        git(work, "commit", "-q", "-m", "one")
        (work / "f.txt").write_text(name + "2")
        git(work, "commit", "-q", "-am", "two")
        git(work, "push", "-q", str(bare), "HEAD:refs/heads/main")
        shas[name] = git(work, "rev-parse", "HEAD")
    return shas


def local_url(tmp_path: Path):
    return lambda s: str(tmp_path / "remotes" / s)


def test_remote_url():
    assert remote_url("ait-detectmate/X") == "https://github.com/ait-detectmate/X.git"


def test_checkout_places_each_repo_at_its_sha(tmp_path):
    shas = make_remotes(tmp_path)
    root = tmp_path / "root"
    checkout(root, shas, url=local_url(tmp_path))
    assert git(root, "rev-parse", "HEAD") == shas[WORKSPACE]
    for name in REPO_NAMES:
        if name != WORKSPACE:
            assert git(root / name, "rev-parse", "HEAD") == shas[name]


def test_checkout_into_existing_empty_dir(tmp_path):
    shas = make_remotes(tmp_path)
    (tmp_path / "root").mkdir()
    checkout(tmp_path / "root", shas, url=local_url(tmp_path))
    assert git(tmp_path / "root", "rev-parse", "HEAD") == shas[WORKSPACE]


def test_checkout_refuses_non_empty_root(tmp_path):
    shas = make_remotes(tmp_path)
    (tmp_path / "root").mkdir()
    (tmp_path / "root" / "DetectMateLibrary").mkdir()
    with pytest.raises(CheckoutError, match="not empty"):
        checkout(tmp_path / "root", shas, url=local_url(tmp_path))


def test_checkout_runs_the_git_sequence(tmp_path):
    seen: list[Cmd] = []

    def fake(cmd: Cmd) -> int:
        seen.append(cmd)
        return 0

    shas = {n: n[-1] * 40 for n in REPO_NAMES}
    checkout(tmp_path / "root", shas, runner=fake, url=lambda s: f"U/{s}")
    first = [c.argv for c in seen[:4]]
    assert first == [
        ["git", "init", "-q"],
        ["git", "remote", "add", "origin", f"U/ait-detectmate/{WORKSPACE}"],
        ["git", "fetch", "-q", "--depth", "1", "origin", shas[WORKSPACE]],
        ["git", "checkout", "-q", "--detach", "FETCH_HEAD"],
    ]
    assert seen[0].cwd == tmp_path / "root"
    assert len(seen) == 4 * len(REPO_NAMES)
