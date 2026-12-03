"""Put open issues that are missing from the org project board into Backlog."""

from collections.abc import Callable, Sequence

from dmws.github import Gh, GhError
from dmws.repos import BOARD_REPOS, ORG

BOARD_NUMBER = 3
_BACKLOG = "Backlog"


class BoardSyncError(RuntimeError):
    """The sync did not finish cleanly; the message lists every failure."""


def sync_board(gh: Gh, repos: Sequence[str] = BOARD_REPOS, dry_run: bool = False,
               out: Callable[[str], None] = print) -> list[str]:
    """Add every open issue in `repos` that has no item on the board, with Status Backlog.

    Items already on the board (archived ones included) and closed issues are never touched.
    A failure in one repo or one issue is collected and the sync goes on; the collected
    failures are raised together at the end. Returns the `slug#number` refs added (or, in a
    dry run, the ones that would be added).
    """
    board = gh.board_info(ORG, BOARD_NUMBER)
    backlog = board.status_options.get(_BACKLOG)
    if backlog is None:
        names = ", ".join(board.status_options) or "(none)"
        raise BoardSyncError(f'board #{BOARD_NUMBER} has no "{_BACKLOG}" status; its options are: {names}')

    added: list[str] = []
    errors: list[str] = []
    for name in repos:
        slug = f"{ORG}/{name}"
        try:
            issues = gh.open_issues(slug)
        except GhError as exc:
            errors.append(f"{slug}: {exc}")
            continue
        missing = sorted((i for i in issues if board.project_id not in i.project_ids), key=lambda i: i.number)
        for issue in missing:
            ref = f"{slug}#{issue.number}"
            if dry_run:
                out(f"would add {ref}")
                added.append(ref)
                continue
            try:
                item_id = gh.add_to_board(board.project_id, issue.node_id)
            except GhError as exc:
                errors.append(f"{ref}: {exc}")
                continue
            try:
                gh.set_single_select(board.project_id, item_id, board.status_field_id, backlog)
            except GhError as exc:
                errors.append(f"{ref}: added to the board, but setting Status to {_BACKLOG} failed: {exc}")
                continue
            out(f"added {ref}")
            added.append(ref)

    if not added:
        out("board-sync: nothing to add")
    elif dry_run:
        out(f"board-sync: dry run, would add {len(added)} issue(s)")
    else:
        out(f"board-sync: added {len(added)} issue(s)")
    if errors:
        raise BoardSyncError(f"board-sync: {len(errors)} failure(s):\n" + "\n".join(f"  {e}" for e in errors))
    return added
