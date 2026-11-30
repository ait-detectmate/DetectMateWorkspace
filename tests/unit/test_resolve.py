import json

from fakes import FakeGh

from dmws.cli import main
from dmws.github import PullInfo
from dmws.lock import dump_lock
from dmws.repos import REPO_NAMES
from dmws.resolve import Resolution, resolve, summary_markdown
from helpers import make_lock, sha

SERVICE = "ait-detectmate/DetectMateService"
WS = "ait-detectmate/DetectMateWorkspace"
DEP = "Depends-On: ait-detectmate/DetectMateService#5"


def test_library_pr_runs_fast_and_service():
    res = resolve(make_lock(), FakeGh(), "DetectMateLibrary", sha("b"), None)
    assert res.shas["DetectMateLibrary"] == sha("b") and res.suites == ["fast", "service"]
    assert res.sources["DetectMateLibrary"] == "pull request head"


def test_depends_on_overrides_named_repo_with_head_or_merge_commit():
    gh = FakeGh(pulls={
        (SERVICE, 5): PullInfo(5, "open", False, sha("c"), None),
        (WS, 6): PullInfo(6, "closed", True, sha("d"), sha("e")),
    })
    body = DEP + "\nDepends-On: ait-detectmate/DetectMateWorkspace#6"
    res = resolve(make_lock(), gh, "DetectMateLibrary", sha("b"), body)
    assert res.shas["DetectMateService"] == sha("c")
    assert res.sources["DetectMateService"] == \
        "Depends-On ait-detectmate/DetectMateService#5 (head)"
    assert res.shas["DetectMateWorkspace"] == sha("e")
    assert res.sources["DetectMateWorkspace"] == \
        "Depends-On ait-detectmate/DetectMateWorkspace#6 (merged)"
    assert res.sources["DetectMatePerformance"] == "lock"
    assert res.shas["DetectMatePerformance"] == sha("a")


def test_merged_depends_on_equal_to_lock_does_not_add_suites():
    gh = FakeGh(pulls={(SERVICE, 5): PullInfo(5, "closed", True, sha("c"), sha("a"))})
    res = resolve(make_lock(), gh, "DetectMateDataset", sha("a"), DEP)
    assert res.shas["DetectMateService"] == sha("a")
    assert res.suites == ["fast"]


def test_no_repo_gives_the_lock_and_fast_only():
    lock = make_lock({"DetectMateLibrary": sha("f")})
    res = resolve(lock, FakeGh())
    assert res.shas == lock.shas() and list(res.shas) == list(REPO_NAMES)
    assert set(res.sources.values()) == {"lock"}
    assert res.suites == ["fast"]


def test_resolution_json_round_trip_is_one_line():
    res = resolve(make_lock(), FakeGh(), "DetectMatePerformance", sha("b"), None)
    text = res.to_json()
    assert "\n" not in text
    assert Resolution.from_json(text) == res
    assert res.suites == ["fast", "library", "service"]


def test_summary_markdown_lists_every_repo_and_suites():
    md = summary_markdown(resolve(make_lock(), FakeGh(), "DetectMateLibrary", sha("b"), None))
    for name in REPO_NAMES:
        assert name in md
    assert "pull request head" in md and "fast, service" in md


def test_cli_writes_github_output_and_exit_2_without_lock(tmp_path, capsys):
    lock_file = tmp_path / "ecosystem.lock"
    lock_file.write_text(dump_lock(make_lock()))
    out, summary = tmp_path / "out", tmp_path / "summary"
    argv = ["resolve", "--repo", "DetectMateLibrary", "--sha", sha("b"),
            "--lock-file", str(lock_file), "--github-output", str(out),
            "--summary", str(summary)]
    assert main(argv, gh=FakeGh()) == 0
    printed = capsys.readouterr().out
    lines = out.read_text().splitlines()
    assert len(lines) == 2
    assert lines[0] == "resolved=" + printed.strip()
    assert lines[1] == "suites=" + json.dumps(["fast", "service"])
    assert "DetectMateLibrary" in summary.read_text()

    assert main(["resolve"], gh=FakeGh()) == 2
    assert capsys.readouterr().err.strip() == \
        "No lock yet: run the advance-lock workflow first."


def test_cli_fetches_lock_and_reads_body_file(tmp_path, capsys):
    gh = FakeGh(files={(WS, "ecosystem.lock", "lock"): dump_lock(make_lock())},
                pulls={(SERVICE, 5): PullInfo(5, "open", False, sha("c"), None)})
    body = tmp_path / "body.txt"
    body.write_text(DEP + "\r\n")
    assert main(["resolve", "--repo", "DetectMateLibrary", "--sha", sha("b"),
                 "--body-file", str(body)], gh=gh) == 0
    assert Resolution.from_json(capsys.readouterr().out).shas["DetectMateService"] == sha("c")


def test_cli_errors_exit_1_and_repo_requires_sha(tmp_path, capsys):
    gh = FakeGh(files={(WS, "ecosystem.lock", "lock"): dump_lock(make_lock())})
    body = tmp_path / "body.txt"
    body.write_text("Depends-On: other/Thing#1")
    assert main(["resolve", "--repo", "DetectMateLibrary", "--sha", sha("b"),
                 "--body-file", str(body)], gh=gh) == 1
    assert capsys.readouterr().err.startswith("error: ")
    try:
        main(["resolve", "--repo", "DetectMateLibrary"], gh=gh)
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("expected SystemExit")
