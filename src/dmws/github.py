"""GitHub access through the `gh` CLI."""

import json
import re
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Protocol

_HTTP_RE = re.compile(r"\(HTTP (\d{3})\)")
_ECOSYSTEM_CHECK = "ecosystem-result"

REVIEW_FIELD = "Review state"
# All fields, not field(name:): GitHub answers that with an error when the board has no such field.
_BOARD_INFO_QUERY = (
    "query($org:String!,$number:Int!){organization(login:$org){projectV2(number:$number){id "
    "fields(first: 50){nodes{... on ProjectV2SingleSelectField{id name options{id name}}}}}}}"
)
_OPEN_ISSUES_QUERY = (
    "query($owner:String!,$name:String!,$cursor:String){repository(owner:$owner,name:$name){"
    "issues(states: OPEN, first: 100, after: $cursor){pageInfo{hasNextPage endCursor} "
    "nodes{id number url projectItems(first: 50, includeArchived: true){nodes{project{id}}}}}}}"
)
_OPEN_PULLS_QUERY = (
    "query($owner:String!,$name:String!,$cursor:String){repository(owner:$owner,name:$name){"
    "pullRequests(states: OPEN, first: 100, after: $cursor){pageInfo{hasNextPage endCursor} "
    "nodes{id number url isDraft reviewDecision author{__typename login} "
    "reviewRequests(first: 50){nodes{requestedReviewer{__typename "
    "... on User{login} ... on Bot{login} ... on Mannequin{login}}}} "
    "latestOpinionatedReviews(first: 50){nodes{state authorCanPushToRepository author{__typename login}}} "
    "latestReviews(first: 50){nodes{state authorCanPushToRepository author{__typename login}}} "
    "projectItems(first: 50, includeArchived: true){nodes{id isArchived project{id} "
    f'fieldValueByName(name: "{REVIEW_FIELD}")'
    "{... on ProjectV2ItemFieldSingleSelectValue{name}}}}}}}}"
)
_ADD_TO_BOARD_MUTATION = (
    "mutation($project:ID!,$content:ID!){addProjectV2ItemById("
    "input:{projectId:$project,contentId:$content}){item{id}}}"
)
_SET_SINGLE_SELECT_MUTATION = (
    "mutation($project:ID!,$item:ID!,$field:ID!,$option:String!){updateProjectV2ItemFieldValue("
    "input:{projectId:$project,itemId:$item,fieldId:$field,value:{singleSelectOptionId:$option}})"
    "{projectV2Item{id}}}"
)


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


@dataclass(frozen=True)
class BoardInfo:
    project_id: str
    status_field_id: str
    status_options: Mapping[str, str]  # option name -> option id
    review_field_id: str | None        # None if the board has no "Review state" single-select field
    review_options: Mapping[str, str]  # option name -> option id; empty without the field
    select_fields: tuple[str, ...] = ()  # names of all the board's single-select fields


@dataclass(frozen=True)
class OpenIssue:
    node_id: str
    number: int
    url: str
    project_ids: frozenset[str]  # includes projects where the issue's item is archived


@dataclass(frozen=True)
class PullReviews:
    """What a PR's review column on the board is decided from."""

    author: str | None               # PR author's login; None for a deleted account
    draft: bool
    decision: str | None             # reviewDecision: APPROVED, CHANGES_REQUESTED, REVIEW_REQUIRED or None
    requested_users: frozenset[str]  # logins with a pending review request; bots excluded
    team_requested: bool             # some team has a pending review request
    opinions: Mapping[str, str]      # human login -> latest opinionated review state
    reviewers: frozenset[str]        # human logins with any latest review, any state


@dataclass(frozen=True)
class ProjectItem:
    project_id: str
    item_id: str
    archived: bool
    review_state: str | None  # its "Review state" option name; None if unset or the project has no such field


@dataclass(frozen=True)
class OpenPull:
    node_id: str
    number: int
    url: str
    items: tuple[ProjectItem, ...]  # the PR's project items, archived ones included
    by_bot: bool  # the author is a GitHub App or other bot account
    reviews: PullReviews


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

    def board_info(self, owner: str, number: int) -> BoardInfo: ...
    def open_issues(self, slug: str) -> list[OpenIssue]: ...
    def open_pulls(self, slug: str) -> list[OpenPull]: ...
    def add_to_board(self, project_id: str, content_id: str) -> str: ...
    def set_single_select(self, project_id: str, item_id: str, field_id: str, option_id: str) -> None: ...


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

    def _graphql(self, query: str, fields: Mapping[str, str],
                 int_fields: Mapping[str, int] | None = None) -> Any:
        args = ["api", "graphql", "-f", f"query={query}"]
        for key, value in fields.items():
            args += ["-f", f"{key}={value}"]
        for key, number in (int_fields or {}).items():
            args += ["-F", f"{key}={number}"]
        return self._json(args)["data"]

    def board_info(self, owner: str, number: int) -> BoardInfo:
        data = self._graphql(_BOARD_INFO_QUERY, {"org": owner}, {"number": number})
        project = data["organization"]["projectV2"]
        # Fields that aren't single-select come back as empty objects.
        selects = {f["name"]: f for f in project["fields"]["nodes"] if "id" in f}
        status = selects.get("Status")
        if status is None:
            raise GhError(f"project {owner}#{number} has no Status field")
        review = selects.get(REVIEW_FIELD)
        return BoardInfo(project_id=project["id"], status_field_id=status["id"],
                         status_options=self._options(status),
                         review_field_id=review["id"] if review else None,
                         review_options=self._options(review) if review else {},
                         select_fields=tuple(selects))

    @staticmethod
    def _options(field: Any) -> dict[str, str]:
        return {option["name"]: option["id"] for option in field["options"]}

    def _paged_nodes(self, query: str, connection: str, slug: str) -> list[Any]:
        """Every node of `repository.<connection>`, following the cursor across pages."""
        owner, name = slug.split("/", 1)
        nodes: list[Any] = []
        cursor: str | None = None
        while True:
            fields = {"owner": owner, "name": name}
            if cursor is not None:
                fields["cursor"] = cursor
            page = self._graphql(query, fields)["repository"][connection]
            nodes.extend(page["nodes"])
            if not page["pageInfo"]["hasNextPage"]:
                return nodes
            cursor = page["pageInfo"]["endCursor"]

    @staticmethod
    def _project_ids(node: Any) -> frozenset[str]:
        return frozenset(item["project"]["id"] for item in node["projectItems"]["nodes"])

    def open_issues(self, slug: str) -> list[OpenIssue]:
        return [OpenIssue(node_id=node["id"], number=node["number"], url=node["url"],
                          project_ids=self._project_ids(node))
                for node in self._paged_nodes(_OPEN_ISSUES_QUERY, "issues", slug)]

    def open_pulls(self, slug: str) -> list[OpenPull]:
        # A deleted author's account comes back as null; that PR counts as a human one.
        return [OpenPull(node_id=node["id"], number=node["number"], url=node["url"],
                         items=self._items(node),
                         by_bot=(node["author"] or {}).get("__typename") == "Bot",
                         reviews=self._reviews(node))
                for node in self._paged_nodes(_OPEN_PULLS_QUERY, "pullRequests", slug)]

    @staticmethod
    def _items(node: Any) -> tuple[ProjectItem, ...]:
        return tuple(ProjectItem(project_id=item["project"]["id"], item_id=item["id"],
                                 archived=bool(item["isArchived"]),
                                 review_state=(item.get("fieldValueByName") or {}).get("name"))
                     for item in node["projectItems"]["nodes"])

    @staticmethod
    def _reviews(node: Any) -> PullReviews:
        """Review data of one PR node. Bots, deleted accounts (null) and people without write access
        don't count as reviewers; a requested reviewer counts either way."""
        requested: set[str] = set()
        team_requested = False
        for request in node["reviewRequests"]["nodes"]:
            reviewer = request["requestedReviewer"]
            if reviewer is None or reviewer["__typename"] == "Bot":
                continue
            if reviewer["__typename"] == "Team":
                team_requested = True
            elif reviewer.get("login"):
                requested.add(reviewer["login"])

        def human(reviews: Any) -> list[tuple[str, str]]:
            return [(r["author"]["login"], r["state"]) for r in reviews["nodes"]
                    if r["author"] is not None and r["author"]["__typename"] != "Bot"
                    and r["authorCanPushToRepository"]]

        return PullReviews(author=(node["author"] or {}).get("login"), draft=bool(node["isDraft"]),
                           decision=node["reviewDecision"], requested_users=frozenset(requested),
                           team_requested=team_requested,
                           opinions=dict(human(node["latestOpinionatedReviews"])),
                           reviewers=frozenset(login for login, _ in human(node["latestReviews"])))

    def add_to_board(self, project_id: str, content_id: str) -> str:
        data = self._graphql(_ADD_TO_BOARD_MUTATION, {"project": project_id, "content": content_id})
        return str(data["addProjectV2ItemById"]["item"]["id"])

    def set_single_select(self, project_id: str, item_id: str, field_id: str, option_id: str) -> None:
        self._graphql(_SET_SINGLE_SELECT_MUTATION,
                      {"project": project_id, "item": item_id, "field": field_id, "option": option_id})
