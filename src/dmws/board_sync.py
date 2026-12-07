"""Put open issues and PRs that are missing from the org project board on it.

Issues go to Backlog, PRs to Open PRs.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from dmws.github import BoardInfo, Gh, GhError
from dmws.repos import BOARD_REPOS, ORG

BOARD_NUMBER = 3
_BACKLOG = "Backlog"
_OPEN_PRS = "Open PRs"


class BoardSyncError(RuntimeError):
    """The sync did not finish cleanly; the message lists every failure."""


@dataclass(frozen=True)
class _Candidate:
    node_id: str
    number: int
    project_ids: frozenset[str]


@dataclass(frozen=True)
class _Kind:
    status: str
    read: Callable[[Gh, str], list[_Candidate]]


def _issues(gh: Gh, slug: str) -> list[_Candidate]:
    return [_Candidate(i.node_id, i.number, i.project_ids) for i in gh.open_issues(slug)]


def _human_pulls(gh: Gh, slug: str) -> list[_Candidate]:
    return [_Candidate(p.node_id, p.number, frozenset(i.project_id for i in p.items))
            for p in gh.open_pulls(slug) if not p.by_bot]


_KINDS = (_Kind(_BACKLOG, _issues), _Kind(_OPEN_PRS, _human_pulls))


def _status_option(board: BoardInfo, name: str) -> str:
    option = board.status_options.get(name)
    if option is None:
        names = ", ".join(board.status_options) or "(none)"
        raise BoardSyncError(f'board #{BOARD_NUMBER} has no "{name}" status; its options are: {names}')
    return option


def sync_board(gh: Gh, repos: Sequence[str] = BOARD_REPOS, dry_run: bool = False,
               out: Callable[[str], None] = print) -> list[str]:
    """Add every open issue (Status Backlog) and open human PR (Status Open PRs) in `repos` that has
    no item on the board.

    PRs opened by bots are skipped. Items already on the board (archived ones included), closed
    issues and closed PRs are never touched. Both statuses are checked before anything is read or
    changed. A failure in one repo or one item is collected and the sync goes on; the collected
    failures are raised together at the end. Returns the `slug#number` refs added (or, in a dry
    run, the ones that would be added).
    """
    board = gh.board_info(ORG, BOARD_NUMBER)
    options = {kind.status: _status_option(board, kind.status) for kind in _KINDS}

    added: list[str] = []
    counts = {kind.status: 0 for kind in _KINDS}
    errors: list[str] = []
    for name in repos:
        slug = f"{ORG}/{name}"
        for kind in _KINDS:
            try:
                candidates = kind.read(gh, slug)
            except GhError as exc:
                errors.append(f"{slug}: {exc}")
                continue
            missing = sorted((c for c in candidates if board.project_id not in c.project_ids),
                             key=lambda c: c.number)
            for item in missing:
                ref = f"{slug}#{item.number}"
                if dry_run:
                    out(f"would add {ref} to {kind.status}")
                else:
                    if not _add(gh, board, item, options[kind.status], kind.status, ref, errors):
                        continue
                    out(f"added {ref} to {kind.status}")
                added.append(ref)
                counts[kind.status] += 1

    summary = f"{counts[_BACKLOG]} issue(s), {counts[_OPEN_PRS]} PR(s)"
    if not added:
        out("board-sync: nothing to add")
    elif dry_run:
        out(f"board-sync: dry run, would add {summary}")
    else:
        out(f"board-sync: added {summary}")
    if errors:
        raise BoardSyncError(f"board-sync: {len(errors)} failure(s):\n" + "\n".join(f"  {e}" for e in errors))
    return added


def _add(gh: Gh, board: BoardInfo, item: _Candidate, option: str, status: str, ref: str,
         errors: list[str]) -> bool:
    """Add `item` to the board and set its Status; on failure, record it in `errors` and return False."""
    try:
        item_id = gh.add_to_board(board.project_id, item.node_id)
    except GhError as exc:
        errors.append(f"{ref}: {exc}")
        return False
    try:
        gh.set_single_select(board.project_id, item_id, board.status_field_id, option)
    except GhError as exc:
        errors.append(f"{ref}: added to the board, but setting Status to {status} failed: {exc}")
        return False
    return True
