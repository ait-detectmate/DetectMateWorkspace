"""Which commit of each repo a PR check tests, and which suites it runs."""

import json
from dataclasses import dataclass

from dmws.depends_on import parse_depends_on, resolve_pr_sha
from dmws.github import Gh
from dmws.lock import Lock
from dmws.repos import ORG, REPO_NAMES, pr_suites


@dataclass(frozen=True)
class Resolution:
    shas: dict[str, str]
    sources: dict[str, str]
    suites: list[str]

    def to_json(self) -> str:
        return json.dumps({"shas": self.shas, "sources": self.sources, "suites": self.suites})

    @classmethod
    def from_json(cls, text: str) -> "Resolution":
        data = json.loads(text)
        return cls(shas=data["shas"], sources=data["sources"], suites=data["suites"])


def resolve(lock: Lock, gh: Gh, repo: str | None = None, sha: str | None = None,
            body: str | None = None) -> Resolution:
    shas = {name: lock.sha(name) for name in REPO_NAMES}
    sources = dict.fromkeys(REPO_NAMES, "lock")
    if repo is not None and sha is not None:
        shas[repo] = sha
        sources[repo] = "pull request head"
    for ref in parse_depends_on(body, repo):
        shas[ref.repo], kind = resolve_pr_sha(gh, ref)
        sources[ref.repo] = f"Depends-On {ORG}/{ref.repo}#{ref.number} ({kind})"
    changed = {name for name in REPO_NAMES if shas[name] != lock.sha(name)}
    return Resolution(shas=shas, sources=sources, suites=pr_suites(changed))


def summary_markdown(res: Resolution) -> str:
    rows = ["| Repo | SHA | Source |", "|---|---|---|"]
    for name in REPO_NAMES:
        rows.append(f"| {name} | `{res.shas[name][:12]}` | {res.sources[name]} |")
    return "\n".join(rows) + f"\n\nSuites: {', '.join(res.suites)}\n"
