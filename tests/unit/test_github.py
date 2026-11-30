import json

import pytest
from fakes import FakeGh
from helpers import make_lock

from dmws.github import GhCli, GhError
from dmws.lock import LOCK_BRANCH, LOCK_PATH, dump_lock, fetch_lock
from dmws.repos import get_repo, WORKSPACE

SLUG = "ait-detectmate/DetectMateLibrary"


class Runner:
    def __init__(self, output: str = "", error: GhError | None = None) -> None:
        self.output = output
        self.error = error
        self.argv: list[list[str]] = []

    def __call__(self, args: list[str]) -> str:
        self.argv.append(args)
        if self.error:
            raise self.error
        return self.output


def test_get_file_uses_raw_accept_header_and_returns_none_on_404():
    run = Runner("content")
    assert GhCli(run).get_file(SLUG, "a/b.txt", "lock") == "content"
    assert run.argv == [["api", f"repos/{SLUG}/contents/a/b.txt?ref=lock",
                         "-H", "Accept: application/vnd.github.raw"]]
    assert GhCli(Runner(error=GhError("nf", status=404))).get_file(SLUG, "x", "lock") is None


def test_branch_sha_none_on_404_but_other_errors_raise():
    run = Runner("abc\n")
    assert GhCli(run).branch_sha(SLUG, "development") == "abc"
    assert run.argv == [["api", f"repos/{SLUG}/branches/development", "--jq", ".commit.sha"]]
    assert GhCli(Runner(error=GhError("nf", status=404))).branch_sha(SLUG, "x") is None
    with pytest.raises(GhError):
        GhCli(Runner(error=GhError("boom", status=500))).branch_sha(SLUG, "x")


def test_pull_parses_merged_and_open():
    merged = json.dumps({"number": 5, "state": "closed", "merged": True,
                         "head": {"sha": "h1"}, "merge_commit_sha": "m1"})
    opened = json.dumps({"number": 6, "state": "open", "merged": False,
                         "head": {"sha": "h2"}, "merge_commit_sha": None})
    run = Runner(merged)
    info = GhCli(run).pull(SLUG, 5)
    assert run.argv == [["api", f"repos/{SLUG}/pulls/5"]]
    assert (info.number, info.state, info.merged, info.head_sha, info.merge_commit_sha) == (
        5, "closed", True, "h1", "m1")
    info = GhCli(Runner(opened)).pull(SLUG, 6)
    assert (info.state, info.merged, info.merge_commit_sha) == ("open", False, None)


def test_pr_status_picks_the_ecosystem_result_check():
    out = json.dumps({"state": "OPEN", "reviewDecision": "APPROVED", "headRefOid": "h",
                      "statusCheckRollup": [
                          {"name": "build", "conclusion": "FAILURE"},
                          {"name": "ecosystem / ecosystem-result", "conclusion": "SUCCESS"}]})
    run = Runner(out)
    status = GhCli(run).pr_status(SLUG, 3)
    assert run.argv == [["pr", "view", "3", "-R", SLUG, "--json",
                         "state,reviewDecision,headRefOid,statusCheckRollup"]]
    assert (status.state, status.review_decision, status.head_sha,
            status.ecosystem_conclusion) == ("OPEN", "APPROVED", "h", "SUCCESS")
    none = json.dumps({"state": "OPEN", "reviewDecision": "", "headRefOid": "h",
                       "statusCheckRollup": [{"name": "build", "conclusion": "SUCCESS"}]})
    assert GhCli(Runner(none)).pr_status(SLUG, 3).ecosystem_conclusion is None


def test_create_issue_returns_number_from_url():
    run = Runner("https://github.com/ait-detectmate/X/issues/17\n")
    assert GhCli(run).create_issue(SLUG, "t", "b", "lbl") == 17
    assert run.argv == [["issue", "create", "-R", SLUG, "--title", "t", "--body", "b",
                         "--label", "lbl"]]


def test_side_effect_argv():
    run = Runner()
    gh = GhCli(run)
    gh.merge_pull(SLUG, 4, "squash")
    gh.dispatch_workflow(SLUG, "w.yml", "main", {"k": "v"})
    gh.edit_issue_body(SLUG, 2, "b")
    gh.comment_issue(SLUG, 2, "c")
    gh.close_issue(SLUG, 2, "d")
    assert run.argv == [
        ["pr", "merge", "4", "-R", SLUG, "--squash"],
        ["workflow", "run", "w.yml", "-R", SLUG, "--ref", "main", "-f", "k=v"],
        ["issue", "edit", "2", "-R", SLUG, "--body", "b"],
        ["issue", "comment", "2", "-R", SLUG, "--body", "c"],
        ["issue", "close", "2", "-R", SLUG, "--comment", "d"],
    ]


def test_find_open_issue():
    run = Runner(json.dumps([{"number": 9, "body": "x"}]))
    issue = GhCli(run).find_open_issue(SLUG, "lbl")
    assert run.argv == [["issue", "list", "-R", SLUG, "--label", "lbl", "--state", "open",
                         "--json", "number,body", "--limit", "1"]]
    assert issue is not None and (issue.number, issue.body) == (9, "x")
    assert GhCli(Runner("[]")).find_open_issue(SLUG, "lbl") is None


def test_fetch_lock_none_when_branch_or_file_missing():
    assert fetch_lock(FakeGh()) is None
    lock = make_lock()
    gh = FakeGh(files={(get_repo(WORKSPACE).slug, LOCK_PATH, LOCK_BRANCH): dump_lock(lock)})
    assert fetch_lock(gh) == lock
