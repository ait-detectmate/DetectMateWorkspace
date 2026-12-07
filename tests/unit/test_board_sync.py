import pytest
from fakes import FakeGh

from dmws.board_sync import BoardSyncError, sync_board
from dmws.cli import main
from dmws.github import BoardInfo, OpenIssue, OpenPull, ProjectItem, PullReviews
from dmws.repos import BOARD_REPOS

BOARD = BoardInfo("PVT_1", "F_status", {"Backlog": "o_backlog", "Ready": "o_ready", "Open PRs": "o_prs"},
                  None, {})
LIB = "ait-detectmate/DetectMateLibrary"
SVC = "ait-detectmate/DetectMateService"


def issue(n, *projects):
    return OpenIssue(f"I_{n}", n, f"https://github.com/x/issues/{n}", frozenset(projects))


def pr(n, *projects, bot=False):
    items = tuple(ProjectItem(p, f"PVTI_{n}", False, None) for p in projects)
    reviews = PullReviews("lee", False, None, frozenset(), False, {}, frozenset())
    return OpenPull(f"PR_{n}", n, f"https://github.com/x/pull/{n}", items, bot, reviews)


def test_adds_only_issues_missing_from_the_board_and_sets_backlog():
    gh = FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(3, "PVT_other"), issue(1, "PVT_1"), issue(2)]})
    lines: list[str] = []
    assert sync_board(gh, repos=("DetectMateLibrary",), out=lines.append) == [f"{LIB}#2", f"{LIB}#3"]
    assert gh.calls == [("add", "PVT_1", "I_2"), ("set", "PVT_1", "item-I_2", "F_status", "o_backlog"),
                        ("add", "PVT_1", "I_3"), ("set", "PVT_1", "item-I_3", "F_status", "o_backlog")]
    assert lines == [f"added {LIB}#2 to Backlog", f"added {LIB}#3 to Backlog",
                     "board-sync: added 2 issue(s), 0 PR(s)"]


def test_dry_run_changes_nothing():
    gh = FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(2)]})
    lines: list[str] = []
    sync_board(gh, repos=("DetectMateLibrary",), dry_run=True, out=lines.append)
    assert gh.calls == []
    assert lines == [f"would add {LIB}#2 to Backlog", "board-sync: dry run, would add 1 issue(s), 0 PR(s)"]


def test_nothing_missing():
    lines: list[str] = []
    sync_board(FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(1, "PVT_1")]}),
               repos=("DetectMateLibrary",), out=lines.append)
    assert lines == ["board-sync: nothing to add"]


def test_missing_backlog_option_fails_before_any_change():
    gh = FakeGh(board_meta=BoardInfo("PVT_1", "F", {"Todo": "o"}, None, {}), open_by_repo={LIB: [issue(2)]})
    with pytest.raises(BoardSyncError, match='no "Backlog" status.*Todo'):
        sync_board(gh, repos=("DetectMateLibrary",), out=lambda _: None)
    assert gh.calls == [] and gh.opened == []


def test_unreachable_repo_does_not_stop_the_others():
    gh = FakeGh(board_meta=BOARD, open_by_repo={SVC: [issue(5)]}, fail_open={LIB})
    with pytest.raises(BoardSyncError) as e:
        sync_board(gh, repos=("DetectMateLibrary", "DetectMateService"), out=lambda _: None)
    assert ("add", "PVT_1", "I_5") in gh.calls
    assert LIB in str(e.value)


def test_failed_status_update_is_reported_and_the_rest_continue():
    gh = FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(2), issue(3)]}, fail_set={"item-I_2"})
    with pytest.raises(BoardSyncError, match=f"{LIB}#2"):
        sync_board(gh, repos=("DetectMateLibrary",), out=lambda _: None)
    assert ("set", "PVT_1", "item-I_3", "F_status", "o_backlog") in gh.calls


def test_default_repos_are_the_board_repos():
    gh = FakeGh(board_meta=BOARD)
    sync_board(gh, out=lambda _: None)
    assert gh.opened == [f"ait-detectmate/{name}" for name in BOARD_REPOS]
    assert gh.pulls_read == gh.opened


def test_cli_board_sync(capsys):
    assert main(["board-sync", "--dry-run"], gh=FakeGh(board_meta=BOARD)) == 0
    assert "board-sync: nothing to add" in capsys.readouterr().out
    assert main(["board-sync"], gh=FakeGh(board_meta=BoardInfo("PVT_1", "F", {}, None, {}))) == 1
    assert capsys.readouterr().err.startswith("error: ")


def test_adds_missing_prs_to_open_prs():
    gh = FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(2)]},
                open_pulls_by_repo={LIB: [pr(5, "PVT_1"), pr(4), pr(6, "PVT_other")]})
    lines: list[str] = []
    added = sync_board(gh, repos=("DetectMateLibrary",), out=lines.append)
    assert added == [f"{LIB}#2", f"{LIB}#4", f"{LIB}#6"]
    assert gh.calls == [("add", "PVT_1", "I_2"), ("set", "PVT_1", "item-I_2", "F_status", "o_backlog"),
                        ("add", "PVT_1", "PR_4"), ("set", "PVT_1", "item-PR_4", "F_status", "o_prs"),
                        ("add", "PVT_1", "PR_6"), ("set", "PVT_1", "item-PR_6", "F_status", "o_prs")]
    assert lines[-1] == "board-sync: added 1 issue(s), 2 PR(s)"
    assert f"added {LIB}#4 to Open PRs" in lines


def test_skips_bot_prs():
    gh = FakeGh(board_meta=BOARD, open_pulls_by_repo={LIB: [pr(7, bot=True)]})
    sync_board(gh, repos=("DetectMateLibrary",), out=lambda _: None)
    assert gh.calls == []


def test_dry_run_lists_prs_and_changes_nothing():
    gh = FakeGh(board_meta=BOARD, open_pulls_by_repo={LIB: [pr(4)]})
    lines: list[str] = []
    sync_board(gh, repos=("DetectMateLibrary",), dry_run=True, out=lines.append)
    assert gh.calls == []
    assert lines == [f"would add {LIB}#4 to Open PRs", "board-sync: dry run, would add 0 issue(s), 1 PR(s)"]


def test_missing_open_prs_option_fails_before_any_change():
    gh = FakeGh(board_meta=BoardInfo("PVT_1", "F", {"Backlog": "o"}, None, {}),
                open_by_repo={LIB: [issue(2)]})
    with pytest.raises(BoardSyncError, match='no "Open PRs" status.*Backlog'):
        sync_board(gh, repos=("DetectMateLibrary",), out=lambda _: None)
    assert gh.calls == [] and gh.opened == [] and gh.pulls_read == []


def test_unreadable_prs_do_not_stop_issues():
    gh = FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(2)]},
                open_pulls_by_repo={SVC: [pr(9)]}, fail_pulls={LIB})
    with pytest.raises(BoardSyncError) as e:
        sync_board(gh, repos=("DetectMateLibrary", "DetectMateService"), out=lambda _: None)
    assert ("add", "PVT_1", "I_2") in gh.calls and ("add", "PVT_1", "PR_9") in gh.calls
    assert LIB in str(e.value)


def test_failed_pr_status_update_names_the_status():
    gh = FakeGh(board_meta=BOARD, open_pulls_by_repo={LIB: [pr(4)]}, fail_set={"item-PR_4"})
    expected = f"{LIB}#4: added to the board, but setting Status to Open PRs failed"
    with pytest.raises(BoardSyncError, match=expected):
        sync_board(gh, repos=("DetectMateLibrary",), out=lambda _: None)
