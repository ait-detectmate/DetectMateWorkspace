import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check-denylist.sh"


def run(denylist: Path, *files: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "DENYLIST_FILE": str(denylist)}
    return subprocess.run(
        [str(SCRIPT), *map(str, files)], env=env, capture_output=True, text=True, check=False
    )


def test_match_fails_and_names_file_and_line(tmp_path):
    deny = tmp_path / "deny.txt"
    deny.write_text("secretname\n")
    f = tmp_path / "f.md"
    f.write_text("clean\nhas secretname here\n")
    result = run(deny, f)
    assert result.returncode == 1
    assert "f.md:2" in result.stdout


def test_case_insensitive(tmp_path):
    deny = tmp_path / "deny.txt"
    deny.write_text("secretname\n")
    f = tmp_path / "f.md"
    f.write_text("SecretName\n")
    assert run(deny, f).returncode == 1


def test_blank_lines_in_denylist_do_not_match_everything(tmp_path):
    deny = tmp_path / "deny.txt"
    deny.write_text("foo\n\n")
    f = tmp_path / "f.md"
    f.write_text("bar\n")
    assert run(deny, f).returncode == 0


def test_missing_denylist_passes(tmp_path):
    f = tmp_path / "f.md"
    f.write_text("anything\n")
    result = run(tmp_path / "absent.txt", f)
    assert result.returncode == 0
    assert result.stderr
