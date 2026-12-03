"""Repo registry, dependency order and suite rules."""

from dataclasses import dataclass

ORG = "ait-detectmate"
WORKSPACE = "DetectMateWorkspace"
PYTHON = "3.12"


@dataclass(frozen=True)
class Repo:
    name: str
    branch: str

    @property
    def slug(self) -> str:
        return f"{ORG}/{self.name}"


REPOS: tuple[Repo, ...] = (
    Repo("DetectMatePerformance", "development"),
    Repo("DetectMateLibrary", "development"),
    Repo("DetectMateService", "development"),
    Repo("DetectMateDataset", "development"),
    Repo(WORKSPACE, "main"),
)
REPO_NAMES: tuple[str, ...] = tuple(r.name for r in REPOS)
CHILDREN: tuple[str, ...] = tuple(n for n in REPO_NAMES if n != WORKSPACE)

# Repos whose open issues `ws board-sync` puts on the org project board. Separate from REPOS
# (the lock set). The board's GitHub App must be installed on each; that is how it reads private ones.
BOARD_REPOS: tuple[str, ...] = (
    "DetectMateLibrary",
    "DetectMateService",
    "DetectMatePerformance",
    "DetectMateDataset",
    WORKSPACE,
    "fluent-plugin-nng",
    "fluent-plugin-detectmate",
    "DetectMateWebsite",
)

_PERFORMANCE = "DetectMatePerformance"
_LIBRARY = "DetectMateLibrary"
_SERVICE = "DetectMateService"


def get_repo(name: str) -> Repo:
    for repo in REPOS:
        if repo.name == name:
            return repo
    raise ValueError(f"unknown repo {name!r}")


def pr_suites(changed: set[str]) -> list[str]:
    """Suites a PR check runs: the changed repos' downstream suites."""
    suites = ["fast"]
    if _PERFORMANCE in changed:
        suites += ["library", "service"]
    elif _LIBRARY in changed:
        suites.append("service")
    return suites


def advance_suites(changed: set[str]) -> list[str]:
    """Suites whose inputs changed, for `ws advance`."""
    suites = ["fast"]
    if changed & {_PERFORMANCE, _LIBRARY}:
        suites.append("library")
    if changed & {_PERFORMANCE, _LIBRARY, _SERVICE}:
        suites.append("service")
    return suites
