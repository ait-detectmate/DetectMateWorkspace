"""Merge dependent PRs in dependency order, then advance the lock."""

import re
from collections.abc import Callable

from dmws.depends_on import PrRef
from dmws.github import Gh, GhError
from dmws.repos import ORG, REPO_NAMES, WORKSPACE, get_repo

_URL_RE = re.compile(rf"https://github\.com/{re.escape(ORG)}/([\w.-]+)/pull/(\d+)")
WORKFLOW = "advance-lock.yml"
NEXT_STEP = f"merge the rest by hand, then run: gh workflow run {WORKFLOW} -R {ORG}/{WORKSPACE}"


class MergePairError(RuntimeError):
    pass


def parse_pr_url(url: str) -> PrRef:
    found = _URL_RE.fullmatch(url)
    if not found or found.group(1) not in REPO_NAMES:
        raise MergePairError(f"not a DetectMate pull request URL: {url!r}")
    return PrRef(found.group(1), int(found.group(2)))


def _problems(gh: Gh, ref: PrRef, url: str) -> list[str]:
    try:
        st = gh.pr_status(get_repo(ref.repo).slug, ref.number)
    except GhError as exc:
        return [f"{url}: could not read status: {exc}"]
    found = []
    if st.state != "OPEN":
        found.append(f"{url}: state is {st.state}")
    if st.review_decision != "APPROVED":
        found.append(f"{url}: not approved (review decision: {st.review_decision or 'none'})")
    if not st.ecosystem_conclusion:
        found.append(f"{url}: ecosystem check has no result yet")
    elif st.ecosystem_conclusion != "SUCCESS":
        found.append(f"{url}: ecosystem check is {st.ecosystem_conclusion}")
    return found


def merge_pair(gh: Gh, urls: list[str], method: str = "merge", dry_run: bool = False,
               out: Callable[[str], None] = print) -> None:
    refs = {url: parse_pr_url(url) for url in urls}
    if len(urls) < 2:
        raise MergePairError("need at least 2 pull request URLs")
    if len({r.repo for r in refs.values()}) != len(refs):
        raise MergePairError("two URLs for the same repo: " + ", ".join(urls))
    ordered = sorted(refs.items(), key=lambda item: REPO_NAMES.index(item[1].repo))

    problems = [p for url, ref in ordered for p in _problems(gh, ref, url)]
    if problems:
        raise MergePairError("not ready, nothing merged:\n" + "\n".join(f"  {p}" for p in problems))
    if dry_run:
        out("ready")
        return

    merged: list[str] = []
    for i, (url, ref) in enumerate(ordered):
        try:
            gh.merge_pull(get_repo(ref.repo).slug, ref.number, method)
        except GhError as exc:
            left = ", ".join(u for u, _ in ordered[i:])
            raise MergePairError(f"merge of {url} failed: {exc}\n"
                                 f"merged: {', '.join(merged) or 'none'}\n"
                                 f"not merged: {left}\n{NEXT_STEP}") from exc
        merged.append(url)
        out(f"merged {url}")

    ws = get_repo(WORKSPACE)
    try:
        gh.dispatch_workflow(ws.slug, WORKFLOW, ws.branch)
    except GhError as exc:
        raise MergePairError(f"all PRs merged but dispatching {WORKFLOW} failed: {exc}\n"
                             f"{NEXT_STEP}") from exc
    out(f"dispatched {WORKFLOW}: https://github.com/{ws.slug}/actions/workflows/{WORKFLOW}")
