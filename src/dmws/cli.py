"""Command line entry point for the ``ws`` tool."""
import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

from dmws.advance import AdvanceError, advance_command, make_run_candidate
from dmws.board_sync import BoardSyncError, sync_board
from dmws.depends_on import DependsOnError
from dmws.github import Gh, GhCli, GhError
from dmws.checkout import CheckoutError, checkout, remote_url
from dmws.lock import LockError, fetch_lock, parse_lock
from dmws.merge_pair import MergePairError, merge_pair
from dmws.performance import build_performance
from dmws.proc import CommandError
from dmws.repos import ORG, WORKSPACE
from dmws.resolve import Resolution, resolve, summary_markdown
from dmws.suites import SUITES, run_suite

NO_LOCK = "No lock yet: run the advance-lock workflow first."


def _abs_path(value: str) -> Path:
    """argparse type: resolve once at the CLI boundary, so a cwd change later cannot double it."""
    return Path(value).resolve()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ws", description="DetectMate workspace tool")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("resolve", help="compute the commits and suites a PR check tests")
    p.add_argument("--repo")
    p.add_argument("--sha")
    p.add_argument("--body-file")
    p.add_argument("--lock-file")
    p.add_argument("--github-output")
    p.add_argument("--summary")

    p = sub.add_parser("checkout", help="fill an empty directory with the resolved commits")
    p.add_argument("--root", type=_abs_path, default=".")
    p.add_argument("--resolved", required=True)
    p.add_argument("--workspace-remote", help="URL to fetch the workspace repo from")

    p = sub.add_parser("build-performance", help="compile the Performance extension")
    p.add_argument("--root", type=_abs_path, default=".")
    p.add_argument("--cache-dir")

    p = sub.add_parser("suite", help="run a test suite")
    p.add_argument("name", metavar="NAME", choices=SUITES)
    p.add_argument("--root", type=_abs_path, default=".")

    p = sub.add_parser("advance", help="test the branch tips and advance the lock")
    p.add_argument("--lock-file", required=True)
    p.add_argument("--workdir", type=_abs_path, required=True)
    p.add_argument("--cache-dir")
    p.add_argument("--run-url", default="")
    p.add_argument("--retry", action="store_true")
    p.add_argument("--github-output")

    p = sub.add_parser("merge-pair", help="merge dependent PRs in order, then advance the lock")
    p.add_argument("urls", nargs="+", metavar="URL")
    p.add_argument("--method", choices=("merge", "squash", "rebase"), default="merge")
    p.add_argument("--dry-run", action="store_true")

    p = sub.add_parser("board-sync", help="add open issues (to Backlog) and open PRs missing from the "
                                          "project board, and keep each open PR's Review state current")
    p.add_argument("--dry-run", action="store_true", help="only print what would change")
    return parser


def _cmd_resolve(args: argparse.Namespace, get_gh: Callable[[], Gh]) -> int:
    if args.lock_file:
        lock = parse_lock(Path(args.lock_file).read_text())
    else:
        fetched = fetch_lock(get_gh())
        if fetched is None:
            print(NO_LOCK, file=sys.stderr)
            return 2
        lock = fetched
    body = Path(args.body_file).read_text() if args.body_file else None
    res = resolve(lock, get_gh(), args.repo, args.sha, body)
    text = res.to_json()
    print(text)
    if args.github_output:
        with open(args.github_output, "a") as fh:
            fh.write(f"resolved={text}\nsuites={json.dumps(res.suites)}\n")
    if args.summary:
        with open(args.summary, "a") as fh:
            fh.write(summary_markdown(res))
    return 0


def _cmd_checkout(args: argparse.Namespace, get_gh: Callable[[], Gh]) -> int:
    res = Resolution.from_json(Path(args.resolved).read_text())
    workspace_slug = f"{ORG}/{WORKSPACE}"

    def url(slug: str) -> str:
        if slug == workspace_slug and args.workspace_remote:
            return str(args.workspace_remote)
        return remote_url(slug)

    checkout(args.root, res.shas, url=url)
    return 0


def _cmd_build_performance(args: argparse.Namespace, get_gh: Callable[[], Gh]) -> int:
    cache = Path(args.cache_dir) if args.cache_dir else None
    print(build_performance(args.root, cache))
    return 0


def _cmd_suite(args: argparse.Namespace, get_gh: Callable[[], Gh]) -> int:
    return run_suite(args.name, args.root)


def _cmd_advance(args: argparse.Namespace, get_gh: Callable[[], Gh]) -> int:
    cache = Path(args.cache_dir) if args.cache_dir else None
    lock_file = Path(args.lock_file)
    before = lock_file.read_text() if lock_file.exists() else None
    outcome = advance_command(lock_file, get_gh(), make_run_candidate(args.workdir, cache),
                              args.run_url, args.retry)
    after = lock_file.read_text() if lock_file.exists() else None
    changed = str(before != after).lower()
    print(f"status={outcome.status} lock_changed={changed}")
    if args.github_output:
        with open(args.github_output, "a") as fh:
            fh.write(f"status={outcome.status}\nlock_changed={changed}\n")
    return 0


def _cmd_merge_pair(args: argparse.Namespace, get_gh: Callable[[], Gh]) -> int:
    merge_pair(get_gh(), args.urls, args.method, args.dry_run)
    return 0


def _cmd_board_sync(args: argparse.Namespace, get_gh: Callable[[], Gh]) -> int:
    sync_board(get_gh(), dry_run=args.dry_run)
    return 0


_COMMANDS: dict[str, Callable[[argparse.Namespace, Callable[[], Gh]], int]] = {
    "resolve": _cmd_resolve,
    "checkout": _cmd_checkout,
    "build-performance": _cmd_build_performance,
    "suite": _cmd_suite,
    "advance": _cmd_advance,
    "merge-pair": _cmd_merge_pair,
    "board-sync": _cmd_board_sync,
}


def main(argv: list[str] | None = None, gh: Gh | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "resolve" and (args.repo is None) != (args.sha is None):
        parser.error("--repo and --sha must be given together")

    client = gh

    def get_gh() -> Gh:
        nonlocal client
        if client is None:
            client = GhCli()
        return client

    try:
        return _COMMANDS[args.command](args, get_gh)
    except (DependsOnError, LockError, GhError, CheckoutError, CommandError, AdvanceError,
            MergePairError, BoardSyncError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
