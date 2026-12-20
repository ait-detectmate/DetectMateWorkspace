"""Keep open issues and PRs on the org project board.

Issues missing from the board go to Backlog. PRs get a Review state, which every run corrects.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

from dmws.github import BoardInfo, Gh, GhError, OpenPull, ProjectItem
from dmws.repos import BOARD_REPOS, ORG
from dmws.review_state import REVIEW_STATES, review_state

BOARD_NUMBER = 3
_BACKLOG = "Backlog"


class BoardSyncError(RuntimeError):
    """The sync did not finish cleanly; the message lists every failure."""


@dataclass(frozen=True)
class SyncResult:
    """What a sync changed, or in a dry run would change, as `slug#number` refs."""

    added: list[str] = field(default_factory=list)  # per repo, issues then PRs
    moved: list[str] = field(default_factory=list)  # PRs on the board whose Review state was changed


@dataclass
class _Run:
    gh: Gh
    board: BoardInfo
    backlog: str
    review_field: str
    review_options: Mapping[str, str]
    dry_run: bool
    out: Callable[[str], None]
    result: SyncResult = field(default_factory=SyncResult)
    issues_added: int = 0
    errors: list[str] = field(default_factory=list)


def _status_option(board: BoardInfo, name: str) -> str:
    option = board.status_options.get(name)
    if option is None:
        names = ", ".join(board.status_options) or "(none)"
        raise BoardSyncError(f'board #{BOARD_NUMBER} has no "{name}" status; its options are: {names}')
    return option


def _review_field(board: BoardInfo) -> str:
    if board.review_field_id is None:
        names = ", ".join(board.select_fields) or "(none)"
        raise BoardSyncError(f'board #{BOARD_NUMBER} has no "Review state" field; '
                             f'its single-select fields are: {names}')
    for name in REVIEW_STATES:
        if name not in board.review_options:
            names = ", ".join(board.review_options) or "(none)"
            raise BoardSyncError(f'board #{BOARD_NUMBER}\'s "Review state" field has no "{name}" option; '
                                 f'its options are: {names}')
    return board.review_field_id


def sync_board(gh: Gh, repos: Sequence[str] = BOARD_REPOS, dry_run: bool = False,
               out: Callable[[str], None] = print) -> SyncResult:
    """Add every open issue in `repos` that has no item on the board, with Status Backlog, and keep
    every open human PR on the board with the Review state its reviews call for.

    A PR not on the board is added and given its Review state; a PR on the board whose Review state
    differs (empty or set by hand included) is moved. PRs opened by bots, archived items, closed
    issues and closed PRs are never touched, and issues already on the board are left alone. The
    Backlog status and the Review state field with all its options are checked before anything is
    read or changed. A failure in one repo or one item is collected and the sync goes on; the
    collected failures are raised together at the end.
    """
    board = gh.board_info(ORG, BOARD_NUMBER)
    run = _Run(gh, board, _status_option(board, _BACKLOG), _review_field(board), board.review_options,
               dry_run, out)
    for name in repos:
        slug = f"{ORG}/{name}"
        _sync_issues(run, slug)
        _sync_pulls(run, slug)

    added, moved = run.result.added, run.result.moved
    prs_added = len(added) - run.issues_added
    # A run with failures may have missed changes, so it never claims there were none.
    if not added and not moved and not run.errors:
        out("board-sync: nothing to change")
    elif dry_run:
        out(f"board-sync: dry run, would add {run.issues_added} issue(s), {prs_added} PR(s); "
            f"would move {len(moved)} PR(s)")
    else:
        out(f"board-sync: added {run.issues_added} issue(s), {prs_added} PR(s); moved {len(moved)} PR(s)")
    if run.errors:
        raise BoardSyncError(f"board-sync: {len(run.errors)} failure(s):\n"
                             + "\n".join(f"  {e}" for e in run.errors))
    return run.result


def _sync_issues(run: _Run, slug: str) -> None:
    try:
        issues = run.gh.open_issues(slug)
    except GhError as exc:
        run.errors.append(f"{slug}: {exc}")
        return
    for issue in sorted(issues, key=lambda i: i.number):
        if run.board.project_id in issue.project_ids:
            continue
        ref = f"{slug}#{issue.number}"
        if run.dry_run:
            run.out(f"would add {ref} to {_BACKLOG}")
        else:
            if not _add(run, issue.node_id, run.board.status_field_id, run.backlog, "Status", _BACKLOG, ref):
                continue
            run.out(f"added {ref} to {_BACKLOG}")
        run.result.added.append(ref)
        run.issues_added += 1


def _sync_pulls(run: _Run, slug: str) -> None:
    try:
        pulls = run.gh.open_pulls(slug)
    except GhError as exc:
        run.errors.append(f"{slug}: {exc}")
        return
    for pull in sorted((p for p in pulls if not p.by_bot), key=lambda p: p.number):
        ref = f"{slug}#{pull.number}"
        state = review_state(pull.reviews)
        item = _board_item(run.board, pull)
        if item is None:
            if run.dry_run:
                run.out(f"would add {ref} as {state}")
            else:
                if not _add(run, pull.node_id, run.review_field, run.review_options[state], "Review state",
                            state, ref):
                    continue
                run.out(f"added {ref} as {state}")
            run.result.added.append(ref)
        elif not item.archived and item.review_state != state:
            move = f"{ref} from {item.review_state or '(none)'} to {state}"
            if run.dry_run:
                run.out(f"would move {move}")
            else:
                try:
                    run.gh.set_single_select(run.board.project_id, item.item_id, run.review_field,
                                             run.review_options[state])
                except GhError as exc:
                    run.errors.append(f"{ref}: setting Review state to {state} failed: {exc}")
                    continue
                run.out(f"moved {move}")
            run.result.moved.append(ref)


def _board_item(board: BoardInfo, pull: OpenPull) -> ProjectItem | None:
    return next((i for i in pull.items if i.project_id == board.project_id), None)


def _add(run: _Run, node_id: str, field_id: str, option: str, field_name: str, value: str, ref: str) -> bool:
    """Add the issue or PR to the board and set one field; on failure, record it and return False."""
    try:
        item_id = run.gh.add_to_board(run.board.project_id, node_id)
    except GhError as exc:
        run.errors.append(f"{ref}: {exc}")
        return False
    try:
        run.gh.set_single_select(run.board.project_id, item_id, field_id, option)
    except GhError as exc:
        run.errors.append(f"{ref}: added to the board, but setting {field_name} to {value} failed: {exc}")
        return False
    return True
