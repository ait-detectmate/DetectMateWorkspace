import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_root_pyproject_has_no_tables_children_would_inherit():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert "uv" not in data.get("tool", {})
    assert "pytest" not in data.get("tool", {})
    assert data["project"]["scripts"]["ws"] == "dmws.cli:main"


def test_no_root_files_children_would_inherit():
    assert not (ROOT / "conftest.py").exists()
    assert not (ROOT / ".python-version").exists()
