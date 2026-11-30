"""In-memory Gh for unit tests."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from dmws.github import GhError, Issue, PrStatus, PullInfo


@dataclass
class FakeGh:
    files: dict[tuple[str, str, str], str] = field(default_factory=dict)
    branches: dict[tuple[str, str], str] = field(default_factory=dict)
    pulls: dict[tuple[str, int], PullInfo] = field(default_factory=dict)
    statuses: dict[tuple[str, int], PrStatus] = field(default_factory=dict)
    issues: dict[int, dict[str, Any]] = field(default_factory=dict)
    fail_merge: set[tuple[str, int]] = field(default_factory=set)
    fail_dispatch: bool = False
    calls: list[tuple[Any, ...]] = field(default_factory=list)

    def get_file(self, slug: str, path: str, ref: str) -> str | None:
        return self.files.get((slug, path, ref))

    def branch_sha(self, slug: str, branch: str) -> str | None:
        return self.branches.get((slug, branch))

    def pull(self, slug: str, number: int) -> PullInfo:
        try:
            return self.pulls[(slug, number)]
        except KeyError:
            raise GhError(f"no pull {slug}#{number}", status=404) from None

    def pr_status(self, slug: str, number: int) -> PrStatus:
        try:
            return self.statuses[(slug, number)]
        except KeyError:
            raise GhError(f"no pr {slug}#{number}", status=404) from None

    def merge_pull(self, slug: str, number: int, method: str) -> None:
        if (slug, number) in self.fail_merge:
            raise GhError(f"merge refused for {slug}#{number}")
        self.calls.append(("merge", slug, number, method))

    def dispatch_workflow(self, slug: str, workflow: str, ref: str,
                          inputs: Mapping[str, str] | None = None) -> None:
        if self.fail_dispatch:
            raise GhError(f"dispatch refused for {slug}")
        self.calls.append(("dispatch", slug, workflow, ref))

    def find_open_issue(self, slug: str, label: str) -> Issue | None:
        for number in sorted(self.issues):
            issue = self.issues[number]
            if issue["open"] and issue["label"] == label:
                return Issue(number, issue["body"])
        return None

    def create_issue(self, slug: str, title: str, body: str, label: str) -> int:
        number = max(self.issues, default=0) + 1
        self.issues[number] = {"title": title, "body": body, "label": label, "open": True}
        self.calls.append(("create", number))
        return number

    def edit_issue_body(self, slug: str, number: int, body: str) -> None:
        self.issues[number]["body"] = body
        self.calls.append(("edit", number, body))

    def comment_issue(self, slug: str, number: int, body: str) -> None:
        self.calls.append(("comment", number, body))

    def close_issue(self, slug: str, number: int, comment: str) -> None:
        self.issues[number]["open"] = False
        self.calls.append(("close", number, comment))
