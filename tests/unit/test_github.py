import json

import pytest
from fakes import FakeGh
from helpers import make_lock

from dmws.github import BoardInfo, GhCli, GhError, OpenIssue, OpenPull, ProjectItem, PullReviews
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


class SeqRunner:
    """Like Runner, but returns its outputs one per call, in order."""

    def __init__(self, outputs: list[str]) -> None:
        self.outputs = list(outputs)
        self.argv: list[list[str]] = []

    def __call__(self, args: list[str]) -> str:
        self.argv.append(args)
        return self.outputs.pop(0)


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


_STATUS = {"id": "F_status", "name": "Status",
           "options": [{"id": "o1", "name": "Backlog"}, {"id": "o2", "name": "Ready"}]}


def _board(status, review):
    # Fields that aren't single-select come back as {}; GitHub errors on field(name:) for a missing one.
    nodes = [{}, *(f for f in (status, review) if f)]
    return json.dumps({"data": {"organization": {"projectV2": {"id": "PVT_1", "fields": {"nodes": nodes}}}}})


def test_board_info_reads_status_field_and_options():
    review = {"id": "F_rev", "name": "Review state", "options": [{"id": "r1", "name": "Draft"}]}
    run = Runner(_board(_STATUS, review))
    info = GhCli(run).board_info("ait-detectmate", 3)
    assert run.argv[0][:2] == ["api", "graphql"]
    assert "org=ait-detectmate" in run.argv[0] and "number=3" in run.argv[0]
    assert "field(name:" not in next(a for a in run.argv[0] if a.startswith("query="))
    assert info == BoardInfo("PVT_1", "F_status", {"Backlog": "o1", "Ready": "o2"}, "F_rev", {"Draft": "r1"},
                             ("Status", "Review state"))


def test_board_info_lists_single_select_fields():
    near_miss = {"id": "F_x", "name": "Review State", "options": []}
    info = GhCli(Runner(_board(_STATUS, near_miss))).board_info("ait-detectmate", 3)
    assert info.review_field_id is None
    assert info.select_fields == ("Status", "Review State")


def test_board_info_without_review_field():
    info = GhCli(Runner(_board(_STATUS, None))).board_info("ait-detectmate", 3)
    assert info.review_field_id is None and info.review_options == {}


def test_board_info_without_status_field_raises():
    with pytest.raises(GhError, match="no Status field"):
        GhCli(Runner(_board(None, None))).board_info("ait-detectmate", 3)


def _issues_page(nodes, has_next, cursor=None):
    return json.dumps({"data": {"repository": {"issues": {
        "pageInfo": {"hasNextPage": has_next, "endCursor": cursor}, "nodes": nodes}}}})


def test_open_issues_follows_pages_and_collects_project_ids():
    n1 = {"id": "I_1", "number": 1, "url": "u1", "projectItems": {"nodes": [{"project": {"id": "PVT_1"}}]}}
    n2 = {"id": "I_2", "number": 2, "url": "u2", "projectItems": {"nodes": []}}
    run = SeqRunner([_issues_page([n1], True, "c1"), _issues_page([n2], False)])
    issues = GhCli(run).open_issues(SLUG)
    assert issues == [OpenIssue("I_1", 1, "u1", frozenset({"PVT_1"})), OpenIssue("I_2", 2, "u2", frozenset())]
    assert "owner=ait-detectmate" in run.argv[0] and "name=DetectMateLibrary" in run.argv[0]
    assert not any(a.startswith("cursor=") for a in run.argv[0])
    assert "cursor=c1" in run.argv[1]


def test_open_issues_query_includes_archived_items():
    run = Runner(_issues_page([], False))
    GhCli(run).open_issues(SLUG)
    query = next(a for a in run.argv[0] if a.startswith("query="))
    assert "states: OPEN" in query and "includeArchived: true" in query


def _pulls_page(nodes, has_next, cursor=None):
    return json.dumps({"data": {"repository": {"pullRequests": {
        "pageInfo": {"hasNextPage": has_next, "endCursor": cursor}, "nodes": nodes}}}})


def _pull_node(n, **overrides):
    node = {"id": f"PR_{n}", "number": n, "url": f"u{n}", "isDraft": False, "reviewDecision": None,
            "author": {"__typename": "User", "login": "lee"},
            "reviewRequests": {"nodes": []}, "latestOpinionatedReviews": {"nodes": []},
            "latestReviews": {"nodes": []}, "projectItems": {"nodes": []}}
    node.update(overrides)
    return node


def _no_reviews(author):
    return PullReviews(author, False, None, frozenset(), False, {}, frozenset())


def test_open_pulls_follows_pages_and_reads_bot_authors():
    item = {"id": "PVTI_1", "isArchived": False, "project": {"id": "PVT_1"}, "fieldValueByName": None}
    n1 = _pull_node(1, author={"__typename": "Bot", "login": "dependabot"}, projectItems={"nodes": [item]})
    n2 = _pull_node(2)
    n3 = _pull_node(3, author=None)
    run = SeqRunner([_pulls_page([n1], True, "c1"), _pulls_page([n2, n3], False)])
    assert GhCli(run).open_pulls(SLUG) == [
        OpenPull("PR_1", 1, "u1", (ProjectItem("PVT_1", "PVTI_1", False, None),), True,
                 _no_reviews("dependabot")),
        OpenPull("PR_2", 2, "u2", (), False, _no_reviews("lee")),
        OpenPull("PR_3", 3, "u3", (), False, _no_reviews(None))]
    assert "owner=ait-detectmate" in run.argv[0] and "name=DetectMateLibrary" in run.argv[0]
    assert "cursor=c1" in run.argv[1]


def _review(state, author, push=True):
    return {"state": state, "author": author, "authorCanPushToRepository": push}


def test_open_pulls_reads_review_data_and_items():
    """Bots, deleted accounts and people without write access don't count as reviewers."""
    ip = {"__typename": "User", "login": "ip"}
    outsider = {"__typename": "User", "login": "out"}
    node = _pull_node(
        1, isDraft=True, reviewDecision="CHANGES_REQUESTED",
        reviewRequests={"nodes": [{"requestedReviewer": {"__typename": "User", "login": "vb"}},
                                  {"requestedReviewer": {"__typename": "Team"}},
                                  {"requestedReviewer": {"__typename": "Bot", "login": "copilot"}},
                                  {"requestedReviewer": None}]},
        latestOpinionatedReviews={"nodes": [_review("CHANGES_REQUESTED", ip), _review("APPROVED", None),
                                            _review("APPROVED", outsider, push=False)]},
        latestReviews={"nodes": [_review("CHANGES_REQUESTED", ip),
                                 _review("COMMENTED", {"__typename": "Bot", "login": "github-code-quality"}),
                                 _review("APPROVED", outsider, push=False)]},
        projectItems={"nodes": [{"id": "PVTI_1", "isArchived": True, "project": {"id": "PVT_1"},
                                 "fieldValueByName": {"name": "Draft"}},
                                {"id": "PVTI_X", "isArchived": False, "project": {"id": "PVT_2"},
                                 "fieldValueByName": None}]})
    [pull] = GhCli(Runner(_pulls_page([node], False))).open_pulls(SLUG)
    assert pull.items == (ProjectItem("PVT_1", "PVTI_1", True, "Draft"),
                          ProjectItem("PVT_2", "PVTI_X", False, None))
    assert pull.reviews == PullReviews("lee", True, "CHANGES_REQUESTED", frozenset({"vb"}), True,
                                       {"ip": "CHANGES_REQUESTED"}, frozenset({"ip"}))


def test_open_pulls_query_reads_open_prs_archived_items_and_author_type():
    run = Runner(_pulls_page([], False))
    GhCli(run).open_pulls(SLUG)
    query = next(a for a in run.argv[0] if a.startswith("query="))
    assert "pullRequests(states: OPEN" in query and "includeArchived: true" in query
    for part in ("author{__typename login}", "isDraft", "reviewDecision", "reviewRequests(",
                 "latestOpinionatedReviews(", "latestReviews(", "authorCanPushToRepository", "isArchived",
                 'fieldValueByName(name: "Review state")'):
        assert part in query, part


def test_add_to_board_and_set_single_select():
    run = Runner(json.dumps({"data": {"addProjectV2ItemById": {"item": {"id": "PVTI_9"}}}}))
    assert GhCli(run).add_to_board("PVT_1", "I_2") == "PVTI_9"
    assert run.argv[0][:2] == ["api", "graphql"]
    assert "project=PVT_1" in run.argv[0] and "content=I_2" in run.argv[0]
    run = Runner(json.dumps({"data": {"updateProjectV2ItemFieldValue": {"projectV2Item": {"id": "PVTI_9"}}}}))
    GhCli(run).set_single_select("PVT_1", "PVTI_9", "F_status", "o1")
    assert {"project=PVT_1", "item=PVTI_9", "field=F_status", "option=o1"} <= set(run.argv[0])
