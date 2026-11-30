import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPOS = [
    "DetectMatePerformance",
    "DetectMateLibrary",
    "DetectMateService",
    "DetectMateDataset",
]


def git(*args: str, cwd: Path) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


def make_bare_repos(base: Path) -> Path:
    remotes = base / "remotes"
    remotes.mkdir()
    for name in REPOS:
        seed = base / "seed" / name
        seed.mkdir(parents=True)
        git("init", "-q", "-b", "main", cwd=seed)
        git("config", "user.email", "t@example.com", cwd=seed)
        git("config", "user.name", "t", cwd=seed)
        (seed / "f.txt").write_text(name)
        git("add", "f.txt", cwd=seed)
        git("commit", "-q", "-m", "init", cwd=seed)
        git("branch", "development", cwd=seed)
        subprocess.run(
            ["git", "clone", "-q", "--bare", str(seed), str(remotes / f"{name}.git")],
            check=True,
        )
    return remotes


def run_bootstrap(workspace: Path, remotes: Path) -> subprocess.CompletedProcess[str]:
    shutil.copy(ROOT / "bootstrap.sh", workspace / "bootstrap.sh")
    env = {**os.environ, "DMWS_REMOTE_BASE": f"file://{remotes}"}
    # The remotes are bare repos named <Repo>.git; clone resolves the .git suffix.
    return subprocess.run(
        ["sh", "bootstrap.sh", "--no-sync"],
        cwd=workspace,
        env=env,
        capture_output=True,
        text=True,
    )


def test_clones_missing_repos_on_development(tmp_path: Path):
    remotes = make_bare_repos(tmp_path)
    workspace = tmp_path / "ws"
    workspace.mkdir()
    result = run_bootstrap(workspace, remotes)
    assert result.returncode == 0, result.stderr
    for name in REPOS:
        assert (workspace / name).is_dir()
        assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=workspace / name) == "development"
    assert "WARN" not in result.stdout


def test_leaves_existing_clone_untouched_and_warns(tmp_path: Path):
    remotes = make_bare_repos(tmp_path)
    workspace = tmp_path / "ws"
    workspace.mkdir()
    existing = workspace / "DetectMateLibrary"
    subprocess.run(
        ["git", "clone", "-q", str(remotes / "DetectMateLibrary.git"), str(existing)],
        check=True,
    )
    git("checkout", "-q", "main", cwd=existing)
    (existing / "mine.txt").write_text("uncommitted")
    result = run_bootstrap(workspace, remotes)
    assert result.returncode == 0, result.stderr
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=existing) == "main"
    assert (existing / "mine.txt").read_text() == "uncommitted"
    assert "WARN DetectMateLibrary is on main, expected development" in result.stdout
    assert (workspace / "DetectMateService").is_dir()
