import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_env_project_installs_children_editable_and_overrides_pins():
    data = tomllib.loads((ROOT / "env/pyproject.toml").read_text())
    assert data["project"]["requires-python"] == "==3.12.*"
    assert set(data["tool"]["uv"]["override-dependencies"]) == {
        "detectmatelibrary", "detectmateperformance"}
    for name in ("detectmateperformance", "detectmatelibrary", "detectmateservice", "detectmatedataset"):
        assert data["tool"]["uv"]["sources"][name]["editable"] is True
