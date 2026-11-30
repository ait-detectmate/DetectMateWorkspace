"""`ws advance`: move the lock to the newest tested combination of branch tips."""

import hashlib
import json
import shutil
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dmws.checkout import checkout
from dmws.github import Gh
from dmws.lock import Lock, dump_lock, initial_lock, now_utc, parse_lock
from dmws.performance import build_performance
from dmws.proc import CommandError
from dmws.repos import REPOS, WORKSPACE, advance_suites, get_repo
from dmws.suites import SUITES, run_suite

ISSUE_LABEL = "lock-advance"
ISSUE_TITLE = "Lock advance blocked"

_MARKER_PREFIX = "<!-- dmws-attempt: "
_MARKER_SUFFIX = " -->"
_RETRY_LINE = "Close this issue or dispatch advance-lock with retry to test again."
_TABLE_HEAD = ("| Repo | Tip | Failed suites |", "| --- | --- | --- |")


@dataclass(frozen=True)
class CandidateResult:
    passed: bool
    failed_suites: list[str]


RunCandidate = Callable[[dict[str, str], list[str]], CandidateResult]


@dataclass(frozen=True)
class AdvanceOutcome:
    status: Literal["noop", "skipped", "advanced", "partial", "blocked"]
    lock: Lock | None
    failures: dict[str, list[str]]


class AdvanceError(RuntimeError):
    pass


def current_tips(gh: Gh, lock: Lock | None) -> dict[str, str]:
    tips: dict[str, str] = {}
    for repo in REPOS:
        tip = gh.branch_sha(repo.slug, repo.branch)
        if tip is None:
            if lock is None:
                raise AdvanceError(f"branch {repo.branch} of {repo.name} not found")
            tip = lock.sha(repo.name)
        tips[repo.name] = tip
    return tips


def advance(lock: Lock | None, tips: dict[str, str], run_candidate: RunCandidate,
            now: str) -> AdvanceOutcome:
    if lock is None:
        r = run_candidate(tips, list(SUITES))
        if r.passed:
            return AdvanceOutcome("advanced", initial_lock(tips, now), {})
        return AdvanceOutcome("blocked", None, {name: r.failed_suites for name in tips})
    changed = [r.name for r in REPOS if tips[r.name] != lock.sha(r.name)]
    if not changed:
        return AdvanceOutcome("noop", lock, {})
    result = run_candidate(tips, advance_suites(set(changed)))
    if result.passed:
        return AdvanceOutcome("advanced", lock.with_shas(tips, now), {})
    if len(changed) == 1:
        return AdvanceOutcome("blocked", lock, {changed[0]: result.failed_suites})
    cur = lock
    failures: dict[str, list[str]] = {}
    for repo in changed:  # dependency order; accumulate so the written lock was tested whole
        cand = {**cur.shas(), repo: tips[repo]}
        r = run_candidate(cand, advance_suites({repo}))
        if r.passed:
            cur = cur.with_shas(cand, now)
        else:
            failures[repo] = r.failed_suites
    if cur != lock:
        return AdvanceOutcome("partial", cur, failures)
    return AdvanceOutcome("blocked", lock, failures)


def attempt_marker(tips: Mapping[str, str]) -> str:
    return f"{_MARKER_PREFIX}{json.dumps(dict(tips), sort_keys=True)}{_MARKER_SUFFIX}"


def read_marker(body: str) -> dict[str, str] | None:
    lines = body.strip().splitlines()
    if not lines:
        return None
    last = lines[-1].strip()
    if not (last.startswith(_MARKER_PREFIX) and last.endswith(_MARKER_SUFFIX)):
        return None
    try:
        data = json.loads(last[len(_MARKER_PREFIX):-len(_MARKER_SUFFIX)])
    except ValueError:
        return None
    if not isinstance(data, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in data.items()):
        return None
    return data


def _table_rows(outcome: AdvanceOutcome, tips: Mapping[str, str]) -> list[str]:
    rows = []
    for repo in REPOS:
        if repo.name in outcome.failures:
            tip = tips[repo.name]
            link = f"[{tip[:7]}](https://github.com/{repo.slug}/commit/{tip})"
            rows.append(f"| {repo.name} | {link} | {', '.join(outcome.failures[repo.name])} |")
    return rows


def _body(rows: list[str], tips: Mapping[str, str], run_url: str) -> str:
    lines = [*_TABLE_HEAD, *rows, "", f"Run: {run_url}", "", _RETRY_LINE, "", attempt_marker(tips)]
    return "\n".join(lines)


def _body_rows(body: str) -> list[str]:
    return [line for line in body.splitlines()
            if line.startswith("| ") and line not in _TABLE_HEAD]


def report(gh: Gh, outcome: AdvanceOutcome, tips: Mapping[str, str], run_url: str) -> None:
    if outcome.status in ("noop", "skipped"):
        return
    slug = get_repo(WORKSPACE).slug
    issue = gh.find_open_issue(slug, ISSUE_LABEL)
    if outcome.status == "advanced":
        if issue is not None:
            gh.close_issue(slug, issue.number, f"Lock advanced. {run_url}")
        return
    rows = _table_rows(outcome, tips)
    body = _body(rows, tips, run_url)
    if issue is None:
        gh.create_issue(slug, ISSUE_TITLE, body, ISSUE_LABEL)
        return
    table_changed = _body_rows(issue.body) != rows
    if table_changed or read_marker(issue.body) != dict(tips):
        gh.edit_issue_body(slug, issue.number, body)
    if table_changed:
        gh.comment_issue(slug, issue.number, f"Still blocked, failures changed. {run_url}")


def make_run_candidate(workdir: Path, cache_dir: Path | None) -> RunCandidate:
    def run_candidate(shas: dict[str, str], suites: list[str]) -> CandidateResult:
        digest = hashlib.sha256(json.dumps(sorted(shas.items())).encode()).hexdigest()[:12]
        root = workdir / digest
        shutil.rmtree(root, ignore_errors=True)
        try:
            try:
                checkout(root, shas)
                build_performance(root, cache_dir)
            except Exception as exc:  # any setup failure blocks the candidate
                print(f"setup failed: {exc}", file=sys.stderr)
                return CandidateResult(False, ["setup"])
            failed = []
            for name in suites:
                try:
                    code = run_suite(name, root)
                except (CommandError, OSError) as exc:
                    print(f"suite {name} failed: {exc}", file=sys.stderr)
                    code = 1
                if code != 0:
                    failed.append(name)
            return CandidateResult(not failed, failed)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    return run_candidate


def advance_command(lock_file: Path, gh: Gh, run_candidate: RunCandidate, run_url: str,
                    retry: bool) -> AdvanceOutcome:
    lock = parse_lock(lock_file.read_text()) if lock_file.exists() else None
    tips = current_tips(gh, lock)
    if not retry:
        issue = gh.find_open_issue(get_repo(WORKSPACE).slug, ISSUE_LABEL)
        if issue is not None and read_marker(issue.body) == tips:
            return AdvanceOutcome("skipped", lock, {})
    outcome = advance(lock, tips, run_candidate, now_utc())
    report(gh, outcome, tips, run_url)
    if outcome.lock is not None and outcome.lock != lock:
        lock_file.write_text(dump_lock(outcome.lock))
    return outcome
