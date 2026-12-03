import pytest
from fakes import FakeGh

from dmws.board_sync import BoardSyncError, sync_board
from dmws.cli import main
from dmws.github import BoardInfo, OpenIssue
from dmws.repos import BOARD_REPOS

BOARD = BoardInfo("PVT_1", "F_status", {"Backlog": "o_backlog", "Ready": "o_ready"})
LIB = "ait-detectmate/DetectMateLibrary"
SVC = "ait-detectmate/DetectMateService"


def issue(n, *projects):
    return OpenIssue(f"I_{n}", n, f"https://github.com/x/issues/{n}", frozenset(projects))


def test_adds_only_issues_missing_from_the_board_and_sets_backlog():
    gh = FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(3, "PVT_other"), issue(1, "PVT_1"), issue(2)]})
    lines: list[str] = []
    assert sync_board(gh, repos=("DetectMateLibrary",), out=lines.append) == [f"{LIB}#2", f"{LIB}#3"]
    assert gh.calls == [("add", "PVT_1", "I_2"), ("set", "PVT_1", "item-I_2", "F_status", "o_backlog"),
                        ("add", "PVT_1", "I_3"), ("set", "PVT_1", "item-I_3", "F_status", "o_backlog")]
    assert lines == [f"added {LIB}#2", f"added {LIB}#3", "board-sync: added 2 issue(s)"]


def test_dry_run_changes_nothing():
    gh = FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(2)]})
    lines: list[str] = []
    sync_board(gh, repos=("DetectMateLibrary",), dry_run=True, out=lines.append)
    assert gh.calls == []
    assert lines == [f"would add {LIB}#2", "board-sync: dry run, would add 1 issue(s)"]


def test_nothing_missing():
    lines: list[str] = []
    sync_board(FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(1, "PVT_1")]}),
               repos=("DetectMateLibrary",), out=lines.append)
    assert lines == ["board-sync: nothing to add"]


def test_missing_backlog_option_fails_before_any_change():
    gh = FakeGh(board_meta=BoardInfo("PVT_1", "F", {"Todo": "o"}), open_by_repo={LIB: [issue(2)]})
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


def test_cli_board_sync(capsys):
    assert main(["board-sync", "--dry-run"], gh=FakeGh(board_meta=BOARD)) == 0
    assert "board-sync: nothing to add" in capsys.readouterr().out
    assert main(["board-sync"], gh=FakeGh(board_meta=BoardInfo("PVT_1", "F", {}))) == 1
    assert capsys.readouterr().err.startswith("error: ")
