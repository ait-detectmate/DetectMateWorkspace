"""Command line entry point for the ``ws`` tool."""
import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

from dmws.depends_on import DependsOnError
from dmws.github import Gh, GhCli, GhError
from dmws.lock import LockError, fetch_lock, parse_lock
from dmws.resolve import resolve, summary_markdown

NO_LOCK = "No lock yet: run the advance-lock workflow first."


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


_COMMANDS: dict[str, Callable[[argparse.Namespace, Callable[[], Gh]], int]] = {
    "resolve": _cmd_resolve,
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
    except (DependsOnError, LockError, GhError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
