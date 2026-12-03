import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "sync-agent-docs.sh"


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                   check=True, capture_output=True)


def run(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(SCRIPT)], cwd=repo, capture_output=True, text=True, check=False)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    (tmp_path / "AGENTS.md").write_text("same\n")
    (tmp_path / "CLAUDE.md").write_text("same\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "init")
    return tmp_path


def test_identical_files_pass(repo):
    result = run(repo)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("edited, other", [("AGENTS.md", "CLAUDE.md"), ("CLAUDE.md", "AGENTS.md")])
def test_edit_to_one_file_is_copied_to_the_other(repo, edited, other):
    (repo / edited).write_text("new rule\n")
    result = run(repo)
    assert result.returncode == 1
    assert (repo / other).read_text() == "new rule\n"
    assert f"copied {edited} to {other}" in result.stderr


def test_both_edited_differently_fails_without_touching_either(repo):
    (repo / "AGENTS.md").write_text("a\n")
    (repo / "CLAUDE.md").write_text("c\n")
    result = run(repo)
    assert result.returncode == 1
    assert "differ" in result.stderr
    assert (repo / "AGENTS.md").read_text() == "a\n"
    assert (repo / "CLAUDE.md").read_text() == "c\n"


def test_drift_already_committed_fails(repo):
    (repo / "CLAUDE.md").write_text("drift\n")
    git(repo, "commit", "-q", "-am", "drift")
    result = run(repo)
    assert result.returncode == 1
    assert "differ" in result.stderr
    assert (repo / "AGENTS.md").read_text() == "same\n"


def test_missing_file_fails(repo):
    (repo / "CLAUDE.md").unlink()
    result = run(repo)
    assert result.returncode == 1
    assert "CLAUDE.md is missing" in result.stderr
