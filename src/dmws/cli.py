"""Command line entry point for the ``ws`` tool."""
import argparse
from typing import Any


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ws", description="DetectMate workspace tool")
    parser.add_subparsers(dest="command", required=True)
    return parser


def main(argv: list[str] | None = None, gh: Any = None) -> int:
    args = build_parser().parse_args(argv)
    raise SystemExit(f"unknown command: {args.command}")
