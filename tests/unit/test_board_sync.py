import pytest
from fakes import FakeGh

from dmws.board_sync import BoardSyncError, sync_board
from dmws.cli import main
from dmws.github import BoardInfo, OpenIssue, OpenPull, ProjectItem, PullReviews
from dmws.repos import BOARD_REPOS

REVIEW = {"Draft": "r_draft", "No reviewer": "r_none", "Review requested": "r_req",
          "Changes requested": "r_changes", "Approved": "r_ok"}
BOARD = BoardInfo("PVT_1", "F_status", {"Backlog": "o_backlog", "Ready": "o_ready"}, "F_review", REVIEW)
NO_REVIEWS = PullReviews("lee", False, None, frozenset(), False, {}, frozenset())
DRAFT = PullReviews("lee", True, None, frozenset(), False, {}, frozenset())
LIB = "ait-detectmate/DetectMateLibrary"
SVC = "ait-detectmate/DetectMateService"


def issue(n, *projects):
    return OpenIssue(f"I_{n}", n, f"https://github.com/x/issues/{n}", frozenset(projects))


def pr(n, *projects, bot=False, reviews=NO_REVIEWS, state=None, archived=False):
    items = tuple(ProjectItem(p, f"PVTI_{n}", archived, state) if p == "PVT_1"
                  else ProjectItem(p, f"X_{n}", False, None) for p in projects)
    return OpenPull(f"PR_{n}", n, f"https://github.com/x/pull/{n}", items, bot, reviews)


def test_adds_only_issues_missing_from_the_board_and_sets_backlog():
    gh = FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(3, "PVT_other"), issue(1, "PVT_1"), issue(2)]})
    lines: list[str] = []
    assert sync_board(gh, repos=("DetectMateLibrary",), out=lines.append).added == [f"{LIB}#2", f"{LIB}#3"]
    assert gh.calls == [("add", "PVT_1", "I_2"), ("set", "PVT_1", "item-I_2", "F_status", "o_backlog"),
                        ("add", "PVT_1", "I_3"), ("set", "PVT_1", "item-I_3", "F_status", "o_backlog")]
    assert lines == [f"added {LIB}#2 to Backlog", f"added {LIB}#3 to Backlog",
                     "board-sync: added 2 issue(s), 0 PR(s); moved 0 PR(s)"]


def test_dry_run_changes_nothing():
    gh = FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(2)]})
    lines: list[str] = []
    sync_board(gh, repos=("DetectMateLibrary",), dry_run=True, out=lines.append)
    assert gh.calls == []
    assert lines == [f"would add {LIB}#2 to Backlog",
                     "board-sync: dry run, would add 1 issue(s), 0 PR(s); would move 0 PR(s)"]


def test_nothing_missing():
    lines: list[str] = []
    sync_board(FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(1, "PVT_1")]}),
               repos=("DetectMateLibrary",), out=lines.append)
    assert lines == ["board-sync: nothing to change"]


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


@pytest.mark.parametrize("dry_run, summary", [
    (False, "board-sync: added 0 issue(s), 0 PR(s); moved 0 PR(s)"),
    (True, "board-sync: dry run, would add 0 issue(s), 0 PR(s); would move 0 PR(s)"),
])
def test_a_failed_run_never_says_nothing_to_change(dry_run, summary):
    gh = FakeGh(board_meta=BOARD, fail_open={LIB})
    lines: list[str] = []
    with pytest.raises(BoardSyncError):
        sync_board(gh, repos=("DetectMateLibrary",), dry_run=dry_run, out=lines.append)
    assert lines == [summary]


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
    assert "board-sync: nothing to change" in capsys.readouterr().out
    assert main(["board-sync"], gh=FakeGh(board_meta=BoardInfo("PVT_1", "F", {}, None, {}))) == 1
    assert capsys.readouterr().err.startswith("error: ")


def test_unreadable_prs_do_not_stop_issues():
    gh = FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(2)]},
                open_pulls_by_repo={SVC: [pr(9)]}, fail_pulls={LIB})
    with pytest.raises(BoardSyncError) as e:
        sync_board(gh, repos=("DetectMateLibrary", "DetectMateService"), out=lambda _: None)
    assert ("add", "PVT_1", "I_2") in gh.calls and ("add", "PVT_1", "PR_9") in gh.calls
    assert LIB in str(e.value)


def run(gh, dry_run=False):
    lines: list[str] = []
    result = sync_board(gh, repos=("DetectMateLibrary",), dry_run=dry_run, out=lines.append)
    return result, lines


def test_adds_missing_prs_with_their_review_state():
    gh = FakeGh(board_meta=BOARD, open_by_repo={LIB: [issue(2)]},
                open_pulls_by_repo={LIB: [pr(5, "PVT_1", state="No reviewer"), pr(4),
                                          pr(6, "PVT_other", reviews=DRAFT)]})
    result, lines = run(gh)
    assert result.added == [f"{LIB}#2", f"{LIB}#4", f"{LIB}#6"]
    assert gh.calls == [("add", "PVT_1", "I_2"), ("set", "PVT_1", "item-I_2", "F_status", "o_backlog"),
                        ("add", "PVT_1", "PR_4"), ("set", "PVT_1", "item-PR_4", "F_review", "r_none"),
                        ("add", "PVT_1", "PR_6"), ("set", "PVT_1", "item-PR_6", "F_review", "r_draft")]
    assert f"added {LIB}#4 as No reviewer" in lines
    assert lines[-1] == "board-sync: added 1 issue(s), 2 PR(s); moved 0 PR(s)"


def test_moves_a_pr_whose_review_state_is_wrong():
    gh = FakeGh(board_meta=BOARD,
                open_pulls_by_repo={LIB: [pr(5, "PVT_1", state="Review requested", reviews=DRAFT)]})
    result, lines = run(gh)
    assert gh.calls == [("set", "PVT_1", "PVTI_5", "F_review", "r_draft")]
    assert result.moved == [f"{LIB}#5"]
    assert lines == [f"moved {LIB}#5 from Review requested to Draft",
                     "board-sync: added 0 issue(s), 0 PR(s); moved 1 PR(s)"]


def test_sets_an_empty_review_state():
    _, lines = run(FakeGh(board_meta=BOARD, open_pulls_by_repo={LIB: [pr(5, "PVT_1")]}))
    assert f"moved {LIB}#5 from (none) to No reviewer" in lines


def test_overwrites_a_state_set_by_hand():
    _, lines = run(FakeGh(board_meta=BOARD, open_pulls_by_repo={LIB: [pr(5, "PVT_1", state="Blocked")]}))
    assert f"moved {LIB}#5 from Blocked to No reviewer" in lines


def test_leaves_a_correct_review_state_alone():
    gh = FakeGh(board_meta=BOARD, open_pulls_by_repo={LIB: [pr(5, "PVT_1", state="No reviewer")]})
    _, lines = run(gh)
    assert gh.calls == []
    assert lines == ["board-sync: nothing to change"]


def test_archived_pr_item_is_untouched():
    gh = FakeGh(board_meta=BOARD, open_pulls_by_repo={LIB: [pr(5, "PVT_1", state="Draft", archived=True)]})
    run(gh)
    assert gh.calls == []


def test_skips_bot_prs():
    gh = FakeGh(board_meta=BOARD,
                open_pulls_by_repo={LIB: [pr(7, bot=True), pr(8, "PVT_1", bot=True, state="Draft")]})
    run(gh)
    assert gh.calls == []


def test_dry_run_lists_adds_and_moves_and_changes_nothing():
    gh = FakeGh(board_meta=BOARD, open_pulls_by_repo={LIB: [pr(4), pr(5, "PVT_1", state="Draft")]})
    _, lines = run(gh, dry_run=True)
    assert gh.calls == []
    assert lines == [f"would add {LIB}#4 as No reviewer", f"would move {LIB}#5 from Draft to No reviewer",
                     "board-sync: dry run, would add 0 issue(s), 1 PR(s); would move 1 PR(s)"]


def test_missing_review_field_fails_before_any_change():
    gh = FakeGh(board_meta=BoardInfo("PVT_1", "F", {"Backlog": "o"}, None, {}),
                open_by_repo={LIB: [issue(2)]}, open_pulls_by_repo={LIB: [pr(4)]})
    with pytest.raises(BoardSyncError, match='no "Review state" field'):
        run(gh)
    assert gh.calls == [] and gh.opened == [] and gh.pulls_read == []


def test_missing_review_field_lists_the_fields_there_are():
    board = BoardInfo("PVT_1", "F", {"Backlog": "o"}, None, {}, ("Status", "Review State"))
    expected = 'no "Review state" field; its single-select fields are: Status, Review State'
    with pytest.raises(BoardSyncError, match=expected):
        run(FakeGh(board_meta=board))


def test_missing_review_option_fails_before_any_change():
    options = {name: option for name, option in REVIEW.items() if name != "Approved"} | {"Blocked": "r_x"}
    gh = FakeGh(board_meta=BoardInfo("PVT_1", "F", {"Backlog": "o"}, "F_review", options),
                open_by_repo={LIB: [issue(2)]}, open_pulls_by_repo={LIB: [pr(4)]})
    with pytest.raises(BoardSyncError, match='"Review state" field has no "Approved" option.*Blocked'):
        run(gh)
    assert gh.calls == [] and gh.opened == [] and gh.pulls_read == []


def test_failed_review_state_after_add_names_the_field():
    gh = FakeGh(board_meta=BOARD, open_pulls_by_repo={LIB: [pr(4)]}, fail_set={"item-PR_4"})
    with pytest.raises(BoardSyncError,
                       match=f"{LIB}#4: added to the board, but setting Review state to No reviewer failed"):
        run(gh)


def test_failed_move_is_reported_and_the_rest_continue():
    gh = FakeGh(board_meta=BOARD, open_pulls_by_repo={LIB: [pr(5, "PVT_1", state="Draft"),
                                                            pr(6, "PVT_1", state="Draft")]},
                fail_set={"PVTI_5"})
    with pytest.raises(BoardSyncError, match=f"{LIB}#5: setting Review state to No reviewer failed"):
        run(gh)
    assert ("set", "PVT_1", "PVTI_6", "F_review", "r_none") in gh.calls
