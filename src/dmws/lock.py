"""Lock model: the tested combination of child repo commits."""

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime

from dmws.github import Gh
from dmws.repos import REPOS, WORKSPACE, get_repo

LOCK_BRANCH = "lock"
LOCK_PATH = "ecosystem.lock"

_HEADER = ("# Known-good DetectMate commits. Written by `ws advance` on the `lock` branch. "
           "Do not edit by hand.\n")
_SHA_RE = re.compile(r"[0-9a-f]{40}")
_FIELDS = ("slug", "branch", "sha", "advanced_at")


class LockError(ValueError):
    pass


@dataclass(frozen=True)
class RepoPin:
    repo: str
    slug: str
    branch: str
    sha: str
    advanced_at: str


@dataclass(frozen=True)
class Lock:
    pins: dict[str, RepoPin]

    def sha(self, repo: str) -> str:
        return self.pins[repo].sha

    def shas(self) -> dict[str, str]:
        return {name: pin.sha for name, pin in self.pins.items()}

    def with_shas(self, shas: Mapping[str, str], now: str) -> "Lock":
        """New lock; `advanced_at` is bumped only for repos whose SHA changed."""
        pins: dict[str, RepoPin] = {}
        for name, pin in self.pins.items():
            new_sha = shas[name]
            if new_sha == pin.sha:
                pins[name] = pin
            else:
                pins[name] = RepoPin(pin.repo, pin.slug, pin.branch, new_sha, now)
        return Lock(pins=pins)


def now_utc() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def initial_lock(shas: Mapping[str, str], now: str) -> Lock:
    pins = {r.name: RepoPin(r.name, r.slug, r.branch, shas[r.name], now) for r in REPOS}
    return Lock(pins=pins)


def parse_lock(text: str) -> Lock:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise LockError(f"invalid lock file: {exc}") from exc
    pins: dict[str, RepoPin] = {}
    for repo in REPOS:
        table = data.get(repo.name)
        if not isinstance(table, dict):
            raise LockError(f"lock is missing repo {repo.name}")
        for field in _FIELDS:
            if not isinstance(table.get(field), str):
                raise LockError(f"lock entry {repo.name} is missing {field}")
        if not _SHA_RE.fullmatch(table["sha"]):
            raise LockError(f"lock entry {repo.name} has a bad sha: {table['sha']!r}")
        pins[repo.name] = RepoPin(repo.name, table["slug"], table["branch"], table["sha"],
                                  table["advanced_at"])
    return Lock(pins=pins)


def dump_lock(lock: Lock) -> str:
    parts = [_HEADER]
    for repo in REPOS:
        pin = lock.pins[repo.name]
        parts.append(
            f"\n[{pin.repo}]\n"
            f'slug = "{pin.slug}"\n'
            f'branch = "{pin.branch}"\n'
            f'sha = "{pin.sha}"\n'
            f'advanced_at = "{pin.advanced_at}"\n'
        )
    return "".join(parts)


def fetch_lock(gh: Gh) -> Lock | None:
    """The lock from the `lock` branch, or None when the branch or file is missing."""
    text = gh.get_file(get_repo(WORKSPACE).slug, LOCK_PATH, LOCK_BRANCH)
    if text is None:
        return None
    return parse_lock(text)
