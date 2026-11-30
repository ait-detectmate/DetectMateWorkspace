"""`Depends-On:` lines in a PR body, and the commit each one points at."""

import re
from dataclasses import dataclass

from dmws.github import Gh
from dmws.repos import ORG, REPO_NAMES, get_repo

_LINE_RE = re.compile(r"^[ \t]*Depends-On:(.*)$", re.IGNORECASE | re.MULTILINE)
_SHORT_RE = re.compile(rf"{re.escape(ORG)}/([\w.-]+)#(\d+)")
_URL_RE = re.compile(rf"https://github\.com/{re.escape(ORG)}/([\w.-]+)/pull/(\d+)")


@dataclass(frozen=True)
class PrRef:
    repo: str
    number: int


class DependsOnError(ValueError):
    pass


def parse_depends_on(body: str | None, own_repo: str | None) -> list[PrRef]:
    refs: list[PrRef] = []
    seen: set[str] = set()
    for match in _LINE_RE.finditer(body or ""):
        value = match.group(1).strip()
        found = _SHORT_RE.fullmatch(value) or _URL_RE.fullmatch(value)
        if not found:
            raise DependsOnError(f"cannot read Depends-On line: {value!r}")
        repo, number = found.group(1), int(found.group(2))
        if repo not in REPO_NAMES:
            raise DependsOnError(f"Depends-On names an unknown repo: {value!r}")
        if repo == own_repo:
            raise DependsOnError(f"Depends-On points at the PR's own repo: {value!r}")
        if repo in seen:
            raise DependsOnError(f"two Depends-On lines for {repo}: {value!r}")
        seen.add(repo)
        refs.append(PrRef(repo, number))
    return refs


def resolve_pr_sha(gh: Gh, ref: PrRef) -> tuple[str, str]:
    """The commit to test for a dependency: `(sha, "head" | "merged")`."""
    label = f"{ORG}/{ref.repo}#{ref.number}"
    pull = gh.pull(get_repo(ref.repo).slug, ref.number)
    if pull.merged:
        if not pull.merge_commit_sha:
            raise DependsOnError(f"{label} is merged but has no merge commit")
        return pull.merge_commit_sha, "merged"
    if pull.state != "open":
        raise DependsOnError(f"{label} was closed without merging")
    return pull.head_sha, "head"
