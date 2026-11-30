"""GitHub access through the `gh` CLI."""

import json
import re
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

_HTTP_RE = re.compile(r"\(HTTP (\d{3})\)")
_ECOSYSTEM_CHECK = "ecosystem-result"


class GhError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class PullInfo:
    number: int
    state: str
    merged: bool
    head_sha: str
    merge_commit_sha: str | None


@dataclass(frozen=True)
class PrStatus:
    state: str
    review_decision: str
    head_sha: str
    ecosystem_conclusion: str | None


@dataclass(frozen=True)
class Issue:
    number: int
    body: str


class Gh(Protocol):
    def get_file(self, slug: str, path: str, ref: str) -> str | None: ...
    def branch_sha(self, slug: str, branch: str) -> str | None: ...
    def pull(self, slug: str, number: int) -> PullInfo: ...
    def pr_status(self, slug: str, number: int) -> PrStatus: ...
    def merge_pull(self, slug: str, number: int, method: str) -> None: ...
    def dispatch_workflow(self, slug: str, workflow: str, ref: str,
                          inputs: Mapping[str, str] | None = None) -> None: ...

    def find_open_issue(self, slug: str, label: str) -> Issue | None: ...
    def create_issue(self, slug: str, title: str, body: str, label: str) -> int: ...
    def edit_issue_body(self, slug: str, number: int, body: str) -> None: ...
    def comment_issue(self, slug: str, number: int, body: str) -> None: ...
    def close_issue(self, slug: str, number: int, comment: str) -> None: ...


def run_gh(args: list[str]) -> str:
    """Run `gh` and return stdout; raise GhError on a non-zero exit."""
    try:
        proc = subprocess.run(["gh", *args], capture_output=True, text=True, check=False)
    except FileNotFoundError as exc:
        raise GhError("the gh CLI is not installed") from exc
    if proc.returncode != 0:
        match = _HTTP_RE.search(proc.stderr)
        status = int(match.group(1)) if match else None
        raise GhError(f"gh {' '.join(args)} failed: {proc.stderr.strip()}", status=status)
    return proc.stdout


class GhCli:
    def __init__(self, run: Callable[[list[str]], str] = run_gh) -> None:
        self._run = run

    def _json(self, args: list[str]) -> Any:
        return json.loads(self._run(args))

    def get_file(self, slug: str, path: str, ref: str) -> str | None:
        try:
            return self._run(["api", f"repos/{slug}/contents/{path}?ref={ref}",
                              "-H", "Accept: application/vnd.github.raw"])
        except GhError as exc:
            if exc.status == 404:
                return None
            raise

    def branch_sha(self, slug: str, branch: str) -> str | None:
        try:
            return self._run(["api", f"repos/{slug}/branches/{branch}",
                              "--jq", ".commit.sha"]).strip()
        except GhError as exc:
            if exc.status == 404:
                return None
            raise

    def pull(self, slug: str, number: int) -> PullInfo:
        data = self._json(["api", f"repos/{slug}/pulls/{number}"])
        return PullInfo(number=data["number"], state=data["state"], merged=bool(data["merged"]),
                        head_sha=data["head"]["sha"],
                        merge_commit_sha=data.get("merge_commit_sha"))

    def pr_status(self, slug: str, number: int) -> PrStatus:
        data = self._json(["pr", "view", str(number), "-R", slug, "--json",
                           "state,reviewDecision,headRefOid,statusCheckRollup"])
        conclusion: str | None = None
        for check in data.get("statusCheckRollup") or []:
            if str(check.get("name", "")).endswith(_ECOSYSTEM_CHECK):
                conclusion = check.get("conclusion")
        return PrStatus(state=data["state"], review_decision=data.get("reviewDecision") or "",
                        head_sha=data["headRefOid"], ecosystem_conclusion=conclusion)

    def merge_pull(self, slug: str, number: int, method: str) -> None:
        self._run(["pr", "merge", str(number), "-R", slug, f"--{method}"])

    def dispatch_workflow(self, slug: str, workflow: str, ref: str,
                          inputs: Mapping[str, str] | None = None) -> None:
        args = ["workflow", "run", workflow, "-R", slug, "--ref", ref]
        for key, value in (inputs or {}).items():
            args += ["-f", f"{key}={value}"]
        self._run(args)

    def find_open_issue(self, slug: str, label: str) -> Issue | None:
        items = self._json(["issue", "list", "-R", slug, "--label", label, "--state", "open",
                            "--json", "number,body", "--limit", "1"])
        if not items:
            return None
        return Issue(number=items[0]["number"], body=items[0]["body"] or "")

    def create_issue(self, slug: str, title: str, body: str, label: str) -> int:
        out = self._run(["issue", "create", "-R", slug, "--title", title, "--body", body,
                         "--label", label])
        match = re.search(r"/issues/(\d+)\s*$", out)
        if not match:
            raise GhError(f"cannot read issue number from {out!r}")
        return int(match.group(1))

    def edit_issue_body(self, slug: str, number: int, body: str) -> None:
        self._run(["issue", "edit", str(number), "-R", slug, "--body", body])

    def comment_issue(self, slug: str, number: int, body: str) -> None:
        self._run(["issue", "comment", str(number), "-R", slug, "--body", body])

    def close_issue(self, slug: str, number: int, comment: str) -> None:
        self._run(["issue", "close", str(number), "-R", slug, "--comment", comment])
