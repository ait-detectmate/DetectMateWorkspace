"""CLI boundary: --root and --workdir reach the tools as absolute paths."""
from pathlib import Path
from typing import Any

import pytest

from dmws import cli
from dmws.advance import AdvanceOutcome
from dmws.resolve import Resolution


@pytest.fixture(autouse=True)
def in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)


def test_suite_root_is_absolute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Path] = []

    def fake(name: str, root: Path) -> int:
        seen.append(root)
        return 0

    monkeypatch.setattr(cli, "run_suite", fake)
    assert cli.main(["suite", "fast", "--root", "rel/dir"]) == 0
    assert seen == [tmp_path / "rel/dir"]
    assert seen[0].is_absolute()


def test_build_performance_root_is_absolute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Path] = []

    def fake(root: Path, cache: Path | None) -> Path:
        seen.append(root)
        return root / "x.so"

    monkeypatch.setattr(cli, "build_performance", fake)
    assert cli.main(["build-performance", "--root", "rel/dir"]) == 0
    assert seen == [tmp_path / "rel/dir"]
    assert seen[0].is_absolute()


def test_checkout_root_is_absolute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Path] = []

    def fake(root: Path, shas: Any, url: Any = None) -> None:
        seen.append(root)

    resolved = tmp_path / "resolved.json"
    resolved.write_text(Resolution(shas={}, sources={}, suites=[]).to_json())
    monkeypatch.setattr(cli, "checkout", fake)
    assert cli.main(["checkout", "--root", "rel/dir", "--resolved", str(resolved)]) == 0
    assert seen == [tmp_path / "rel/dir"]
    assert seen[0].is_absolute()


def test_advance_workdir_is_absolute(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Path] = []

    def fake_make(workdir: Path, cache: Path | None) -> Any:
        seen.append(workdir)
        return None

    def fake_advance(*args: Any) -> AdvanceOutcome:
        return AdvanceOutcome("noop", None, {})

    monkeypatch.setattr(cli, "make_run_candidate", fake_make)
    monkeypatch.setattr(cli, "advance_command", fake_advance)
    fake_gh: Any = object()
    assert cli.main(["advance", "--lock-file", "l.txt", "--workdir", "rel/w"], gh=fake_gh) == 0
    assert seen == [tmp_path / "rel/w"]
    assert seen[0].is_absolute()
