from dmws.lock import Lock, RepoPin
from dmws.repos import REPOS


def sha(c: str) -> str:
    return c * 40


def make_lock(overrides: dict[str, str] | None = None) -> Lock:
    overrides = overrides or {}
    pins = {
        r.name: RepoPin(
            repo=r.name,
            slug=r.slug,
            branch=r.branch,
            sha=overrides.get(r.name, sha("a")),
            advanced_at="2026-01-01T00:00:00Z",
        )
        for r in REPOS
    }
    return Lock(pins=pins)
