# DetectMate Workspace, Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn `~/projects/DM` into the public `ait-detectmate/DetectMateWorkspace` repo. It holds a known-good lock of all DetectMate repos, the cross-repo fast tests, a reusable PR check the child repos call (not yet required), and a scheduled job that moves the lock forward.

**Architecture:** A small stdlib-only Python package `dmws` (CLI `ws`) does lock I/O, `Depends-On` resolution, checkouts, the Performance build, suite runs, lock advancing and paired merges. GitHub is reached only through the `gh` CLI. The cross-repo test environment is a separate uv project in `env/` that installs the four child checkouts editable. Downstream suites run in each child repo's own locked environment with the upstream checkouts installed over it. Workflows and the `ws` tool always come from workspace `main`. Tests (`tests/fast/`) and `env/` come from the workspace commit being tested.

**Tech Stack:** Python 3.12, uv, prek, pytest, pytest-xdist, pytest-timeout, git, `gh` CLI, GitHub Actions (`workflow_call`, `schedule`), Docker Compose (Library's Mongo/Redis).

**Spec:** `docs/superpowers/specs/2026-11-30-detectmate-workspace-design.md`

**Scope:** rollout steps 1–2 of the spec. Later plans cover:
- **Phase 2 (cutover):** delete Service `tests/library_integration/`; replace `change_toml.sh` with lock-based pinning that honours `Depends-On`; remove the dead Library step and change the docs bot; make the check required.
- **Phase 3:** slow tests, nightly, publish gates, release docs.

**Deviations from the spec layout (both proven by a spike on 2026-11-30):**
- **The cross-repo test env lives in `env/`, not the root `pyproject.toml`.** The child repos are subfolders of the workspace. Service's `pyproject.toml` has no `[tool.uv]` or `[tool.pytest.ini_options]` table, so uv and pytest keep walking up to the workspace root. A root `override-dependencies` silently turned `uv pip install -e ../DetectMateLibrary` into a PyPI install of 0.7.2. The root `pyproject.toml` is only the `dmws` tooling package.
- **Lock tooling lives in `src/dmws/`, not `scripts/`.** `scripts/` keeps only `merge-pair.sh` and `check-denylist.sh`.

**Spike facts the tasks rely on:**
- Fast tests: 31 passed in about 2 min with `-n 4`.
- Service suite against the checkouts: 169 passed in about 15 s.
- Performance builds from source in about 1 min.

## Global Constraints

- Python `3.12` for every test environment (the Performance `.so` is ABI-specific). Pass `--python 3.12` explicitly; never rely on a `.python-version` (Service's says `3.14`).
- Org `ait-detectmate`; workspace repo `ait-detectmate/DetectMateWorkspace`, public.
- Tracked branches: DetectMatePerformance, DetectMateLibrary, DetectMateService and DetectMateDataset use `development`; DetectMateWorkspace uses `main`.
- The lock is `ecosystem.lock` on the branch `lock` of the workspace repo. Only `ws advance` writes it.
- `Depends-On` syntax: `Depends-On: ait-detectmate/<Repo>#<number>` (a full PR URL is also accepted).
- Downstream suites on PR checks:
  - Performance PR → `library` + `service`
  - Library PR → `service`
  - Service, Dataset or Workspace PR → none
  - `fast` always runs.
- The workspace root must have **no** `[tool.uv]` table, no `[tool.pytest.ini_options]` table, no `conftest.py` and no `.python-version`. The child repos would inherit them.
- Every subprocess `ws` starts drops `VIRTUAL_ENV` from its environment, unless the command sets it explicitly. `uv run ws` sets it to the tooling venv.
- `ws` never touches a developer's own child venvs. Child-repo suite envs go to `<root>/.ws-venvs/<suite>` via `UV_PROJECT_ENVIRONMENT`.
- Nothing from `project_work/` may appear in the public repo, including names of outside projects. This plan and every committed file must name no outside project.
- PR checks target about 10 minutes wall-clock, with suites running as parallel jobs.
- Runner: `ubuntu-24.04`.
- Actions: `actions/checkout@v4`, `actions/cache@v4`, `astral-sh/setup-uv@v6`.
- Library repo rules: read `DetectMateLibrary/AGENTS.md` before changing it. No `Co-Authored-By` lines in Library commits. Never commit `docs/design/` there.
- Outward-facing steps need the user's go-ahead when they are reached, even with the plan approved: creating the GitHub repo, pushing, labels, dispatching workflows, opening PRs in child repos.

## Review Focus

1. **Odd `Depends-On` input.** PR bodies arrive with `\r\n` line endings, as `null` when empty, with another org, an unknown repo, the PR's own repo, two PRs for one repo, or a closed-unmerged PR. Expect: CRLF and null work. Every bad line fails the check with a message quoting the line. Nothing is silently ignored, since ignoring a line would test the wrong combination and pass. (Task 5)
2. **A tracked branch that briefly doesn't exist.** `recreate-development-branch.yml` in every child repo deletes and recreates `development` from `main`. Expect: `ws advance` treats a missing branch as unchanged and carries on, with no crash and no issue. (Task 9)
3. **The same failing combination every 10 minutes.** Expect: no re-test and no new issue comment until a tip changes, the issue is closed, or the run is dispatched with `retry`. (Task 9)
4. **`merge-pair` fails halfway.** The first PR merges and the second merge is refused. Expect: stop, name what merged and what didn't, don't dispatch, exit non-zero. (Task 10)
5. **`ws checkout` pointed at a developer's real clones.** Expect: refusal, because it only fills an empty directory. (Task 6)

---

## File Structure

```
.gitignore
.pre-commit-config.yaml
CLAUDE.md                       public: repos, chain, commands, cross-repo workflow, generic project_work rule
README.md
bootstrap.sh                    clone missing child repos on their tracked branch, sync both uv projects
pyproject.toml, uv.lock         `dmws` tooling package only (CLI `ws`)
src/dmws/
  __init__.py
  repos.py                      repo registry, dependency order, suite rules
  lock.py                       RepoPin / Lock, parse + dump, fetch from the lock branch
  github.py                     Gh protocol, GhCli (gh subprocess), GhError, data classes
  depends_on.py                 PrRef, parse_depends_on, resolve_pr_sha
  resolve.py                    Resolution, resolve(), summary_markdown()
  proc.py                       Cmd, run(), run_checked(), CommandError
  checkout.py                   checkout() into a fresh root
  performance.py                so_name(), build_performance() with a per-SHA cache
  suites.py                     suite_commands(), run_suite()
  advance.py                    current_tips(), advance(), issue marker + report(), make_run_candidate()
  merge_pair.py                 parse_pr_url(), merge_pair()
  cli.py                        argparse `ws` with subcommands resolve, checkout, build-performance, suite, advance, merge-pair
env/pyproject.toml, env/uv.lock cross-repo test env: editable path sources + override-dependencies
tests/unit/                     tooling tests (helpers.py, fakes.py, test_*.py)
tests/fast/                     moved from DetectMateService/tests/library_integration/
scripts/merge-pair.sh, scripts/check-denylist.sh
.github/workflows/ecosystem-check.yml, advance-lock.yml, ci.yml
docs/superpowers/specs/, docs/superpowers/plans/
gitignored: DetectMate{Performance,Library,Service,Dataset}/ project_work/ .candidate/ .cache/ .ws-venvs/
```

Run the tooling tests with `uv run pytest tests/unit`. Run the fast tests with `uv run ws suite fast`. Never run bare `pytest tests/`, because `tests/fast` needs the `env/` environment.

---

### Task 1: Repo skeleton, public-safety guards, CLAUDE.md split

**Files:**
- Create: `.gitignore`, `pyproject.toml`, `src/dmws/__init__.py`, `src/dmws/cli.py`, `scripts/check-denylist.sh`, `.pre-commit-config.yaml`, `tests/unit/test_layout.py`, `tests/unit/test_denylist.py`
- Create (gitignored, local only): `project_work/CLAUDE.md`, `project_work/denylist.txt`
- Modify: `CLAUDE.md`

**Interfaces:**
- Produces: `dmws.cli.main(argv: list[str] | None = None, gh: Gh | None = None) -> int`. This task registers no subcommands; later tasks each add one. The console script is `ws = "dmws.cli:main"`.
- Produces: `scripts/check-denylist.sh FILE...`. It reads `${DENYLIST_FILE:-project_work/denylist.txt}`. If that file is missing it exits 0 with a note on stderr.

- [ ] **Step 1: Initialise the repo without committing anything**

Run `git init -b main` in the workspace folder. Write `.gitignore` with:
- `/DetectMatePerformance/`, `/DetectMateLibrary/`, `/DetectMateService/`, `/DetectMateDataset/`, `/project_work/`
- `/.candidate/`, `/.cache/`, `/.ws-venvs/`
- `.venv/`, `__pycache__/`, `*.egg-info/`, `.pytest_cache/`

Check: `git status --short` must list no child repo and nothing under `project_work/`.

- [ ] **Step 2: Write the failing guard tests**

```python
# tests/unit/test_layout.py
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

def test_root_pyproject_has_no_tables_children_would_inherit():
    data = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert "uv" not in data.get("tool", {})
    assert "pytest" not in data.get("tool", {})
    assert data["project"]["scripts"]["ws"] == "dmws.cli:main"

def test_no_root_files_children_would_inherit():
    assert not (ROOT / "conftest.py").exists()
    assert not (ROOT / ".python-version").exists()
```

```python
# tests/unit/test_denylist.py  (runs scripts/check-denylist.sh via subprocess with DENYLIST_FILE set)
def test_match_fails_and_names_file_and_line(tmp_path): ...       # exit 1, stdout contains "f.md:2"
def test_case_insensitive(tmp_path): ...                           # "SecretName" matches "secretname"
def test_blank_lines_in_denylist_do_not_match_everything(tmp_path): ...  # list "foo\n\n" vs "bar" → exit 0
def test_missing_denylist_passes(tmp_path): ...                    # exit 0
```

- [ ] **Step 3: Run them to make sure they fail**

Run: `uv run pytest tests/unit -q`. Expected: FAIL. `pyproject.toml` and the script don't exist yet.

- [ ] **Step 4: Implement**

**`pyproject.toml`:**
- project `detectmate-workspace`, version `0.1.0`, `requires-python = ">=3.12"`, no runtime dependencies.
- script `ws`.
- dev group `pytest>=9.1.0`, `prek>=0.4.11`.
- setuptools build with `packages.find where = ["src"]`.

**`src/dmws/cli.py`:** an argparse parser `prog="ws"` with `add_subparsers(dest="command", required=True)`.

**`scripts/check-denylist.sh`:** POSIX sh, executable. Strip blank lines from the list first, because `grep -F -f` with an empty pattern matches everything. Then run `grep -n -i -F` per file and print `file:line:text`.

**`.pre-commit-config.yaml`:**
- From Library's config: `pre-commit-hooks` v5.0.0 (trailing-whitespace, end-of-file-fixer, check-yaml, check-toml, check-added-large-files, check-merge-conflict, check-executables-have-shebangs).
- From Library's config: flake8 7.3.0 with `--max-line-length=110`, and mypy `--strict` on `^src/`.
- New: `check-github-workflows` from `python-jsonschema/check-jsonschema` at its latest tag.
- New: a local hook `project-work-denylist` (`entry: scripts/check-denylist.sh`, `language: script`, `types: [text]`).

- [ ] **Step 5: Split CLAUDE.md**

Move the current root `CLAUDE.md` section "project_work/ (keep separate)" and the `project_work/` command line from its Commands section verbatim into `project_work/CLAUDE.md`. Write `project_work/denylist.txt` with one entry per line: the outside project names and folder names from that file's table. Skip entries short or common enough to match ordinary words; the hook must still pass on the spec and this plan.

Rewrite the root `CLAUDE.md` so it contains:
- this folder is the `DetectMateWorkspace` repo with the child repos gitignored inside it
- the repos table, now including DetectMateDataset, with every child on `development`
- the dependency chain Performance → Library → Service, and Dataset → Performance
- the commands, plus `uv run pytest tests/unit` and `uv run ws suite fast`
- a "Cross-repo workflow" section with three short bullets: the lock, `Depends-On:` lines, and `scripts/merge-pair.sh` (README has details)
- the Library AGENTS.md rule
- the generic rule, verbatim: "`project_work/` is local-only material for outside projects; nothing from it flows into DetectMate repos."

- [ ] **Step 6: Run tests and hooks**

Run: `uv run pytest tests/unit -q && uv run prek run -a`. Expected: all pass. The denylist hook finds nothing in `CLAUDE.md`, the spec or this plan.

- [ ] **Step 7: Commit**

`git add .gitignore .pre-commit-config.yaml pyproject.toml uv.lock src tests scripts CLAUDE.md docs`, then `git commit -m "chore: workspace skeleton, guards, public CLAUDE.md"`. Check `git show --stat HEAD`: no `project_work/` paths.

---

### Task 2: bootstrap.sh

**Files:**
- Create: `bootstrap.sh`, `tests/unit/test_bootstrap.py`

**Interfaces:**
- Produces: `./bootstrap.sh [--ssh] [--no-sync]`.
  - The clone base comes from `${DMWS_REMOTE_BASE:-https://github.com/ait-detectmate}`; with `--ssh` it is `git@github.com:ait-detectmate`.
  - Clones each missing child on `development` into `./<Repo>`. Leaves existing clones alone, but prints `WARN <Repo> is on <branch>, expected development`.
  - Unless `--no-sync`, finishes with `uv sync` and `uv sync --project env`. Then it prints the next steps: `uv run ws build-performance` (needs cmake and a C++ compiler; it rewrites the tracked `.so` in your Performance clone) and `uv run ws suite fast`.

- [ ] **Step 1: Write the failing tests.** They build bare repos in `tmp_path` with a `development` branch, copy `bootstrap.sh` into a temp workspace and run it with `DMWS_REMOTE_BASE=file://...` and `--no-sync`.
  - `test_clones_missing_repos_on_development`: all four folders exist, and `git rev-parse --abbrev-ref HEAD` gives `development`.
  - `test_leaves_existing_clone_untouched_and_warns`: a pre-existing clone on `main` with an uncommitted file is still on `main`, the file is still there, and stdout contains `WARN DetectMateLibrary is on main, expected development`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_bootstrap.py -q`. Expected: FAIL (no script).
- [ ] **Step 3: Implement `bootstrap.sh`** (POSIX sh, `set -eu`, executable, repo list in dependency order).
- [ ] **Step 4: Run** the same command. Expected: PASS. Then run `./bootstrap.sh --no-sync` in the real workspace. Expected: one WARN for DetectMatePerformance (its local clone is on `main`), and no other changes.
- [ ] **Step 5: Commit** `feat: bootstrap.sh`.

---

### Task 3: Repo registry and lock model

**Files:**
- Create: `src/dmws/repos.py`, `src/dmws/lock.py`, `tests/unit/helpers.py`, `tests/unit/test_repos.py`, `tests/unit/test_lock.py`

**Interfaces:**
- Produces in `repos.py`:
  - `ORG = "ait-detectmate"`, `WORKSPACE = "DetectMateWorkspace"`, `PYTHON = "3.12"`
  - `@dataclass(frozen=True) class Repo: name: str; branch: str`, with a `slug` property giving `f"{ORG}/{name}"`
  - `REPOS: tuple[Repo, ...]` in dependency order: Performance, Library, Service, Dataset, Workspace
  - `REPO_NAMES: tuple[str, ...]`, `CHILDREN: tuple[str, ...]` (every name except Workspace)
  - `get_repo(name: str) -> Repo`, which raises `ValueError("unknown repo ...")`
  - `pr_suites(changed: set[str]) -> list[str]` and `advance_suites(changed: set[str]) -> list[str]`, both ordered `fast`, `library`, `service`
- Produces in `lock.py`:
  - `LOCK_BRANCH = "lock"`, `LOCK_PATH = "ecosystem.lock"`
  - `@dataclass(frozen=True) class RepoPin: repo: str; slug: str; branch: str; sha: str; advanced_at: str`
  - `@dataclass(frozen=True) class Lock: pins: dict[str, RepoPin]`, with methods `sha(repo) -> str`, `shas() -> dict[str, str]` and `with_shas(shas: Mapping[str, str], now: str) -> Lock`
  - `parse_lock(text: str) -> Lock`, `dump_lock(lock: Lock) -> str`, `initial_lock(shas: Mapping[str, str], now: str) -> Lock`, `now_utc() -> str` (format `2026-11-30T12:00:00Z`), `class LockError(ValueError)`
- Produces in `tests/unit/helpers.py`: `sha(c: str) -> str` (returns `c * 40`) and `make_lock(overrides: dict[str, str] | None = None) -> Lock`. Every repo gets `sha("a")` and `advanced_at="2026-01-01T00:00:00Z"`; `overrides` replaces individual SHAs.

The lock file shape is one table per repo, in `REPOS` order, under a header comment. For example:

```toml
# Known-good DetectMate commits. Written by `ws advance` on the `lock` branch. Do not edit by hand.

[DetectMatePerformance]
slug = "ait-detectmate/DetectMatePerformance"
branch = "development"
sha = "<40 hex>"
advanced_at = "2026-11-30T12:00:00Z"
```

`pr_suites` and `advance_suites` differ on purpose:
- `pr_suites` runs a repo's downstream suites: Performance adds `library` and `service`; Library adds `service`.
- `advance_suites` runs every suite whose inputs changed: `library` if Performance or Library changed; `service` if Performance, Library or Service changed.

- [ ] **Step 1: Write the failing tests**

```python
def test_pr_suites_follow_the_downstream_table():
    assert pr_suites({"DetectMatePerformance"}) == ["fast", "library", "service"]
    assert pr_suites({"DetectMateLibrary"}) == ["fast", "service"]
    assert pr_suites({"DetectMateService"}) == ["fast"]
    assert pr_suites({"DetectMateDataset"}) == ["fast"]
    assert pr_suites({"DetectMateWorkspace"}) == ["fast"]
    assert pr_suites(set()) == ["fast"]

def test_advance_suites_run_every_suite_whose_inputs_changed():
    assert advance_suites({"DetectMateLibrary"}) == ["fast", "library", "service"]
    assert advance_suites({"DetectMateService"}) == ["fast", "service"]
    assert advance_suites({"DetectMateDataset", "DetectMateWorkspace"}) == ["fast"]

def test_repos_in_dependency_order_with_tracked_branches():
    assert REPO_NAMES == ("DetectMatePerformance", "DetectMateLibrary", "DetectMateService",
                          "DetectMateDataset", "DetectMateWorkspace")
    assert get_repo("DetectMateWorkspace").branch == "main"
    assert {get_repo(n).branch for n in CHILDREN} == {"development"}

def test_lock_round_trip_is_stable():
    lock = make_lock({"DetectMateLibrary": sha("b")})
    assert parse_lock(dump_lock(lock)) == lock
    assert dump_lock(parse_lock(dump_lock(lock))) == dump_lock(lock)

def test_with_shas_bumps_only_changed_repos():
    new = make_lock().with_shas({**make_lock().shas(), "DetectMateService": sha("c")}, "2026-11-30T00:00:00Z")
    assert new.pins["DetectMateService"].advanced_at == "2026-11-30T00:00:00Z"
    assert new.pins["DetectMateLibrary"].advanced_at == "2026-01-01T00:00:00Z"

def test_parse_rejects_missing_repo_and_bad_sha(): ...  # LockError naming the repo / the bad value
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_repos.py tests/unit/test_lock.py -q`. Expected: FAIL (ImportError).
- [ ] **Step 3: Implement** `repos.py` and `lock.py`. Parse with `tomllib`. Write `dump_lock` by hand; the shape is fixed, so no TOML writer dependency.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat: repo registry and lock model`.

---

### Task 4: GitHub access through `gh`

**Files:**
- Create: `src/dmws/github.py`, `tests/unit/fakes.py`, `tests/unit/test_github.py`
- Modify: `src/dmws/lock.py` (add `fetch_lock`)

**Interfaces:**
- Produces these data classes in `github.py`, all `@dataclass(frozen=True)`:
  - `PullInfo(number: int, state: str, merged: bool, head_sha: str, merge_commit_sha: str | None)`
  - `PrStatus(state: str, review_decision: str, head_sha: str, ecosystem_conclusion: str | None)`
  - `Issue(number: int, body: str)`
  - `class GhError(RuntimeError)` with `status: int | None`
- Produces `class Gh(Protocol)` with these methods:
  - `get_file(slug, path, ref) -> str | None`
  - `branch_sha(slug, branch) -> str | None`
  - `pull(slug, number) -> PullInfo`
  - `pr_status(slug, number) -> PrStatus`
  - `merge_pull(slug, number, method) -> None`
  - `dispatch_workflow(slug, workflow, ref, inputs: Mapping[str, str] | None = None) -> None`
  - `find_open_issue(slug, label) -> Issue | None`
  - `create_issue(slug, title, body, label) -> int`
  - `edit_issue_body(slug, number, body) -> None`
  - `comment_issue(slug, number, body) -> None`
  - `close_issue(slug, number, comment) -> None`
- Produces `class GhCli` implementing `Gh`, built as `GhCli(run: Callable[[list[str]], str] = run_gh)`. `run_gh` runs `["gh", *args]`, returns stdout, and raises `GhError` on a non-zero exit, parsing `(HTTP <code>)` from stderr into `status`.
- Produces `lock.fetch_lock(gh: Gh) -> Lock | None`. It calls `get_file("ait-detectmate/DetectMateWorkspace", "ecosystem.lock", "lock")`. Use the API, not raw.githubusercontent.com, which caches for minutes.
- Produces `tests/unit/fakes.py`: `FakeGh`, an in-memory `Gh` with dict fields:
  - `files[(slug, path, ref)]`, `branches[(slug, branch)]`, `pulls[(slug, n)]`, `statuses[(slug, n)]`
  - `issues: dict[int, dict]` with keys `title`, `body`, `label`, `open`
  - `fail_merge: set[tuple[str, int]]`
  - `calls: list[tuple]`, which records `("merge", slug, n, method)`, `("dispatch", slug, workflow, ref)`, `("comment", n, body)`, `("edit", n, body)`, `("close", n, comment)` and `("create", n)`

`GhCli` argv per method:

| Method | argv |
|---|---|
| `get_file` | `api repos/{slug}/contents/{path}?ref={ref} -H "Accept: application/vnd.github.raw"`; 404 → `None` |
| `branch_sha` | `api repos/{slug}/branches/{branch} --jq .commit.sha`; 404 → `None` |
| `pull` | `api repos/{slug}/pulls/{n}` (JSON) |
| `pr_status` | `pr view {n} -R {slug} --json state,reviewDecision,headRefOid,statusCheckRollup`. `ecosystem_conclusion` is the `conclusion` of the rollup entry whose `name` ends with `ecosystem-result`, or `None` |
| `merge_pull` | `pr merge {n} -R {slug} --{method}` |
| `dispatch_workflow` | `workflow run {workflow} -R {slug} --ref {ref}`, plus `-f k=v` per input |
| `find_open_issue` | `issue list -R {slug} --label {label} --state open --json number,body --limit 1` |
| `create_issue` | `issue create -R {slug} --title --body --label`; the number comes from the returned URL |
| `edit_issue_body` | `issue edit {n} -R {slug} --body` |
| `comment_issue` | `issue comment {n} -R {slug} --body` |
| `close_issue` | `issue close {n} -R {slug} --comment` |

- [ ] **Step 1: Write the failing tests.** Each test drives `GhCli` with a fake `run` that records argv and returns canned output.
  - `test_get_file_uses_raw_accept_header_and_returns_none_on_404`
  - `test_branch_sha_none_on_404_but_other_errors_raise` (status 500 → `GhError`)
  - `test_pull_parses_merged_and_open`
  - `test_pr_status_picks_the_ecosystem_result_check`. The rollup holds `{"name": "build", ...}` and `{"name": "ecosystem / ecosystem-result", "conclusion": "SUCCESS"}`; the result is `"SUCCESS"`.
  - `test_create_issue_returns_number_from_url` (`".../issues/17\n"` → `17`)
  - `test_fetch_lock_none_when_branch_or_file_missing`
- [ ] **Step 2: Run** `uv run pytest tests/unit/test_github.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `github.py`, `fetch_lock` and `fakes.py`.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat: gh wrapper`.

---

### Task 5: `Depends-On` and `ws resolve`

**Files:**
- Create: `src/dmws/depends_on.py`, `src/dmws/resolve.py`, `tests/unit/test_depends_on.py`, `tests/unit/test_resolve.py`
- Modify: `src/dmws/cli.py` (subcommand `resolve`)

**Interfaces:**
- Consumes: `Lock`, `fetch_lock` (Task 3/4); `Gh`, `PullInfo` (Task 4); `pr_suites`, `get_repo` (Task 3).
- Produces in `depends_on.py`:
  - `@dataclass(frozen=True) class PrRef: repo: str; number: int`
  - `class DependsOnError(ValueError)`
  - `parse_depends_on(body: str | None, own_repo: str | None) -> list[PrRef]`
  - `resolve_pr_sha(gh: Gh, ref: PrRef) -> tuple[str, str]`, which returns `(sha, "head" | "merged")`
- Produces in `resolve.py`:
  - `@dataclass(frozen=True) class Resolution: shas: dict[str, str]; sources: dict[str, str]; suites: list[str]`, with `to_json() -> str` (one line) and `Resolution.from_json(text) -> Resolution`
  - `resolve(lock: Lock, gh: Gh, repo: str | None = None, sha: str | None = None, body: str | None = None) -> Resolution`
  - `summary_markdown(res: Resolution) -> str`
- Produces the CLI `ws resolve [--repo R --sha S] [--body-file F] [--lock-file F] [--github-output F] [--summary F]`.
  - Prints the Resolution JSON to stdout.
  - `--github-output` appends `resolved=<json>` and `suites=<json list>` lines.
  - `--summary` appends the markdown table.
  - Without `--lock-file` it fetches the lock. If none exists it exits 2 with `No lock yet: run the advance-lock workflow first.`

Parsing rules:
- Every line that starts with `Depends-On:` (after optional whitespace; key case-insensitive) counts: `^[ \t]*Depends-On:(.*)$`. Its value is the rest of the line, stripped (this also drops a trailing `\r`). A mention later in a line doesn't count.
- Accepted values: `ait-detectmate/<Repo>#<N>` and `https://github.com/ait-detectmate/<Repo>/pull/<N>`.
- Each of these raises `DependsOnError` quoting the line: anything else, another org, a repo not in `REPOS`, `own_repo` itself, or two refs to one repo.

Resolution rules:
- Start from the lock, with every source `"lock"`.
- The PR repo gets `sha` and source `"pull request head"`.
- Each `Depends-On` gets the PR's head SHA, or its merge commit if merged. Its source reads `"Depends-On ait-detectmate/<Repo>#<N> (head|merged)"`.
- A closed, unmerged PR raises `DependsOnError("… was closed without merging")`.
- `suites = pr_suites({r for r in REPO_NAMES if shas[r] != lock.sha(r)})`.

- [ ] **Step 1: Write the failing tests**

```python
def test_short_and_url_forms():
    body = "x\nDepends-On: ait-detectmate/DetectMateService#123\n" \
           "depends-on: https://github.com/ait-detectmate/DetectMateWorkspace/pull/4\n"
    assert parse_depends_on(body, "DetectMateLibrary") == [PrRef("DetectMateService", 123),
                                                           PrRef("DetectMateWorkspace", 4)]

def test_crlf_and_null_bodies():
    assert parse_depends_on("a\r\nDepends-On: ait-detectmate/DetectMateLibrary#7\r\n", None) == [
        PrRef("DetectMateLibrary", 7)]
    assert parse_depends_on(None, None) == [] and parse_depends_on("", None) == []

def test_mid_line_mentions_are_ignored():
    assert parse_depends_on("we could add Depends-On: ait-detectmate/DetectMateService#1", None) == []

@pytest.mark.parametrize("line", [
    "Depends-On: other-org/DetectMateService#1",
    "Depends-On: ait-detectmate/DetectMateWebsite#1",
    "Depends-On: ait-detectmate/DetectMateLibrary#9",        # own repo
    "Depends-On: DetectMateService 12",
])
def test_bad_lines_fail_loudly_quoting_the_line(line):
    with pytest.raises(DependsOnError, match=re.escape(line.split(": ", 1)[1])):
        parse_depends_on(line, "DetectMateLibrary")

def test_two_prs_for_one_repo_fail(): ...
def test_closed_unmerged_pr_fails(): ...                    # FakeGh pull state="closed", merged=False

def test_library_pr_runs_fast_and_service():
    res = resolve(make_lock(), FakeGh(), "DetectMateLibrary", sha("b"), None)
    assert res.shas["DetectMateLibrary"] == sha("b") and res.suites == ["fast", "service"]
    assert res.sources["DetectMateLibrary"] == "pull request head"

def test_depends_on_overrides_named_repo_with_head_or_merge_commit(): ...
def test_merged_depends_on_equal_to_lock_does_not_add_suites(): ...
def test_no_repo_gives_the_lock_and_fast_only(): ...
def test_resolution_json_round_trip_is_one_line(): ...
def test_cli_writes_github_output_and_exit_2_without_lock(tmp_path): ...   # main([...], gh=FakeGh(...))
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_depends_on.py tests/unit/test_resolve.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `depends_on.py`, `resolve.py` and the `resolve` subcommand.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat: Depends-On parsing and ws resolve`.

---

### Task 6: Fresh checkouts and the Performance build

**Files:**
- Create: `src/dmws/proc.py`, `src/dmws/checkout.py`, `src/dmws/performance.py`, `tests/unit/test_proc.py`, `tests/unit/test_checkout.py`, `tests/unit/test_performance.py`
- Modify: `src/dmws/cli.py` (subcommands `checkout`, `build-performance`)

**Interfaces:**
- Consumes: `Resolution.from_json` (Task 5); `REPO_NAMES`, `WORKSPACE`, `get_repo`, `PYTHON` (Task 3).
- Produces in `proc.py`:
  - `@dataclass(frozen=True) class Cmd: argv: list[str]; cwd: Path | None = None; env: dict[str, str] | None = None`. `env` holds extra variables layered on `os.environ`.
  - `Runner = Callable[[Cmd], int]`
  - `run(cmd: Cmd) -> int`. It streams output and drops `VIRTUAL_ENV` unless `cmd.env` sets it.
  - `run_checked(runner: Runner, cmd: Cmd) -> None`, which raises `CommandError(cmd, code)`.
- Produces in `checkout.py`:
  - `remote_url(slug: str) -> str`, giving `https://github.com/{slug}.git`
  - `class CheckoutError(RuntimeError)`
  - `checkout(root: Path, shas: Mapping[str, str], runner: Runner = run, url: Callable[[str], str] = remote_url) -> None`. It clones the workspace at `shas["DetectMateWorkspace"]` into `root`, then each child into `root/<Repo>`. Per repo: `git init -q`, `git remote add origin <url>`, `git fetch -q --depth 1 origin <sha>`, `git checkout -q --detach FETCH_HEAD`. If `root` exists and is not empty it raises `CheckoutError("<root> is not empty; ws checkout only fills a fresh directory")`.
- Produces in `performance.py`:
  - `so_name(python: str = PYTHON) -> str`, giving `"bind_class" + EXT_SUFFIX` of that interpreter. Get it with `uv run --no-project --python 3.12 python -c "import sysconfig; print(sysconfig.get_config_var('EXT_SUFFIX'))"`, which downloads 3.12 if the machine lacks it.
  - `build_performance(root: Path, cache_dir: Path | None, runner: Runner = run, so: str | None = None) -> Path`. It returns the installed `.so` path.
- Produces the CLI commands `ws checkout --root DIR --resolved FILE [--workspace-remote URL]` and `ws build-performance [--root DIR] [--cache-dir DIR]`. `--root` defaults to `.`. `--workspace-remote` replaces the URL for the workspace repo only (default `remote_url("ait-detectmate/DetectMateWorkspace")`); it lets you check out before the repo is published, or with unpushed workspace commits.

`build_performance` algorithm:
1. Set `perf = root/"DetectMatePerformance"`. Read `sha` with `git -C perf rev-parse HEAD`. Set `dest = perf/"src/detectmateperformance/lib"/so`.
2. **Cache hit:** if `cache_dir/sha/so` exists, copy it to `dest` and stop.
3. **Cache miss:**
   - run `uv sync --python 3.12` in `perf` with `UV_PROJECT_ENVIRONMENT=root/.ws-venvs/performance`
   - run `sh compile.sh` in `perf` with `VIRTUAL_ENV=<that venv>`
   - copy `dest` to `cache_dir/sha/so`
4. **Compile failure:** raise `CommandError` and cache nothing.

- [ ] **Step 1: Write the failing tests**

`test_checkout.py` uses real git: bare remotes under `tmp_path/remotes/<slug>`, with `git config uploadpack.allowAnySHA1InWant true`, and `url=lambda s: str(tmp_path / "remotes" / s)`.

```python
def test_run_drops_virtual_env(monkeypatch):
    monkeypatch.setenv("VIRTUAL_ENV", "/somewhere")
    probe = [sys.executable, "-c", "import os,sys; sys.exit(1 if 'VIRTUAL_ENV' in os.environ else 0)"]
    assert run(Cmd(probe)) == 0
    assert run(Cmd(probe, env={"VIRTUAL_ENV": "/x"})) == 1

def test_checkout_places_each_repo_at_its_sha(tmp_path): ...   # rev-parse HEAD == requested sha for all 5
def test_checkout_refuses_non_empty_root(tmp_path):
    (tmp_path / "root").mkdir(); (tmp_path / "root" / "DetectMateLibrary").mkdir()
    with pytest.raises(CheckoutError, match="not empty"):
        checkout(tmp_path / "root", shas, url=...)

def test_cache_hit_copies_without_compiling(tmp_path): ...    # fake runner: only `git rev-parse` seen
def test_cache_miss_compiles_with_venv_and_stores(tmp_path): ...
    # fake runner writes dest when argv == ["sh", "compile.sh"]; asserts env["VIRTUAL_ENV"] endswith ".ws-venvs/performance"
    # and cache_dir/<sha>/<so> exists afterwards
def test_compile_failure_raises_and_caches_nothing(tmp_path): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_proc.py tests/unit/test_checkout.py tests/unit/test_performance.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `proc.py`, `checkout.py`, `performance.py` and the two subcommands.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Real check (network, about 2 min).** Use `T=<scratchpad>/t6`. The workspace repo isn't on GitHub yet, so the workspace comes from the local repo.
  1. Write a test lock: a Python one-liner calls `initial_lock` with the four children's `development` tips (`git ls-remote https://github.com/ait-detectmate/<Repo> refs/heads/development`) and the local `git rev-parse HEAD` for the workspace, and saves `dump_lock(...)` to `$T/l.toml`.
  2. Run `uv run ws resolve --lock-file $T/l.toml > $T/r.json`. Expected: suites `["fast"]`, every source `lock`.
  3. Run `uv run ws checkout --root $T/c --resolved $T/r.json --workspace-remote "$PWD"`, then `uv run ws build-performance --root $T/c --cache-dir $T/cache`. Expected: `Successfully loaded freshly compiled extension`.
  4. Run `build-performance` again. Expected: it returns immediately (cache hit).
  5. Run `uv run ws checkout --root $T/c --resolved $T/r.json` again. Expected: the "not empty" refusal.
  6. Delete `$T`.
- [ ] **Step 6: Commit** `feat: ws checkout and build-performance`.

---

### Task 7: Cross-repo env and the fast suite

**Files:**
- Create: `env/pyproject.toml`, `env/uv.lock`, `src/dmws/suites.py`, `tests/unit/test_suites.py`, `tests/unit/test_env_project.py`
- Create `tests/fast/` by copying `DetectMateService/tests/library_integration/` from Service `development`: `conftest.py`, `library_integration_base.py`, `library_integration_base_fixtures.py`, the four `test_*.py`, `audit.log`, `audit_templates.txt`, `test_logs.log`.
- Modify: `tests/fast/library_integration_base.py:10`, `src/dmws/cli.py` (subcommand `suite`)

**Interfaces:**
- Consumes: `Cmd`, `Runner`, `run` (Task 6); `PYTHON` (Task 3).
- Produces in `suites.py`:
  - `SUITES = ("fast", "library", "service")`
  - `suite_commands(name: str, root: Path) -> list[Cmd]`, pure, for `fast` and `service`
  - `run_suite(name: str, root: Path, runner: Runner = run) -> int`, which returns pytest's exit code. Unknown names raise `ValueError`.
- Produces the CLI `ws suite NAME [--root DIR]`. It exits with the suite's code.

`env/pyproject.toml` (as spiked):
- `[project]` name `detectmate-ecosystem-env`, version `"0"`, `requires-python = "==3.12.*"`.
- dependencies: `detectmateperformance`, `detectmatelibrary`, `detectmateservice`, `detectmatedataset`, `pytest>=9.1.0`, `pytest-xdist>=3.8.0`, `pytest-timeout>=2.4.0`.
- `[tool.uv] package = false` and `override-dependencies = ["detectmatelibrary", "detectmateperformance"]`. This neutralises Service's `==0.7.2` pin and Library's `>=0.2.0`.
- `[tool.uv.sources]`: each child `{ path = "../<Repo>", editable = true }`.

`env/uv.lock` is committed. It pins third-party versions, so a new upstream release can't turn every check red at once. It records no versions for the editable children (checked in the spike), so child commits don't churn it.

`fast` commands, run with cwd `root`:
1. `uv sync --project <root>/env --python 3.12`. Plain sync, not `--locked`: it keeps the existing pins and only adds what a child PR newly needs.
2. `uv run --project <root>/env --no-sync python -m pytest <root>/tests/fast -n 4 --timeout 300 -p no:cacheprovider`.

- [ ] **Step 1: Write the failing tests**

```python
def test_env_project_installs_children_editable_and_overrides_pins():
    data = tomllib.loads((ROOT / "env/pyproject.toml").read_text())
    assert data["project"]["requires-python"] == "==3.12.*"
    assert set(data["tool"]["uv"]["override-dependencies"]) == {"detectmatelibrary", "detectmateperformance"}
    for name in ("detectmateperformance", "detectmatelibrary", "detectmateservice", "detectmatedataset"):
        assert data["tool"]["uv"]["sources"][name]["editable"] is True

def test_fast_commands(tmp_path):
    sync, test = suite_commands("fast", tmp_path)
    assert sync.argv == ["uv", "sync", "--project", str(tmp_path / "env"), "--python", "3.12"]
    assert test.argv[-7:] == [str(tmp_path / "tests/fast"), "-n", "4", "--timeout", "300", "-p", "no:cacheprovider"]

def test_fast_suite_returns_pytest_exit_code(tmp_path): ...   # fake runner: sync 0, pytest 1 → 1
def test_fast_suite_stops_after_failed_sync(tmp_path): ...    # sync 2 → returns 2, pytest never run
def test_unknown_suite_raises(): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_suites.py tests/unit/test_env_project.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement**
  - Write `env/pyproject.toml` and generate `env/uv.lock` with `uv lock --project env`, using the local sibling checkouts.
  - Copy the tests. Record the Service SHA they came from in the commit message.
  - Change `AUDIT_LOG` to `str(Path(__file__).parent / "audit.log")`; it was cwd-relative. Make no other edits, so the copy stays diffable against Service's during the observation week. If the real run in Step 5 fails for a reason the move caused, stop and report it instead of patching the tests further.
  - Implement `suites.py` (the `fast` part) and the `suite` subcommand.
- [ ] **Step 4: Run the unit tests.** Command: `uv run pytest tests/unit -q`. Expected: PASS.
- [ ] **Step 5: Run the fast suite for real against the local siblings.** Command: `uv run ws build-performance && uv run ws suite fast`. Expected: `31 passed` in about 2 min.

  The local Performance clone is on stale `main`. Run `git -C DetectMatePerformance switch development` first, but only if `git status` there is clean; otherwise ask the user. Afterwards `git -C DetectMatePerformance status` shows the rebuilt `.so` as modified. That's expected; tell the user.
- [ ] **Step 6: Commit** `feat: env project and fast suite (tests moved from Service <sha>)`.

---

### Task 8: Downstream suites (`library`, `service`)

**Files:**
- Modify: `src/dmws/suites.py`, `tests/unit/test_suites.py`

**Interfaces:**
- Consumes: `Cmd`, `Runner` (Task 6).
- Produces: `suite_commands("service", root)` and `run_suite(name, root, runner=run, sleep: Callable[[float], None] = time.sleep)`. The `sleep` parameter is new here; Task 7 callers are unaffected.

`service` commands. Use `venv = root/".ws-venvs/service"` and cwd `root/"DetectMateService"`:
1. `uv sync --dev --python 3.12` with `UV_PROJECT_ENVIRONMENT=<venv>`
2. `uv pip install --python <venv>/bin/python --reinstall-package detectmatelibrary --reinstall-package detectmateperformance -e <root>/DetectMatePerformance -e <root>/DetectMateLibrary`. Without `--reinstall-package`, uv keeps the PyPI copy (seen in the spike).
3. `<venv>/bin/python -m pytest -q -n 4 -p no:cacheprovider --ignore=tests/library_integration`. The `fast` suite already runs those tests. The flag is harmless once Phase 2 deletes the folder.

`library` steps. Use `venv = root/".ws-venvs/library"` and cwd `root/"DetectMateLibrary"`, with compose file `tests/test_schemas/compose.yaml`:
1. `uv sync --dev --python 3.12` with `UV_PROJECT_ENVIRONMENT`
2. `uv pip install --python <venv>/bin/python --reinstall-package detectmateperformance -e <root>/DetectMatePerformance`
3. `docker compose -f <compose> up -d`
4. Wait for both services, up to 30 tries 1 s apart each:
   - Mongo: `docker compose -f <compose> exec -T mongo mongosh --quiet --eval 'db.adminCommand("ping")'`
   - Redis: `docker compose -f <compose> exec -T redis redis-cli ping`
5. `<venv>/bin/python -m pytest -q --run-ignored --run-ignored-mongo --run-ignored-redis -p no:cacheprovider`
6. Always run `docker compose -f <compose> down`, even after a failure.

Take the sleep function as a parameter so tests don't sleep.

- [ ] **Step 1: Write the failing tests**

```python
def test_service_suite_installs_upstream_checkouts_over_its_own_lock(tmp_path):
    sync, install, test = suite_commands("service", tmp_path)
    assert sync.env == {"UV_PROJECT_ENVIRONMENT": str(tmp_path / ".ws-venvs/service")}
    assert sync.cwd == tmp_path / "DetectMateService"
    assert sync.argv[-2:] == ["--python", "3.12"]          # Service's .python-version says 3.14
    assert "--ignore=tests/library_integration" in test.argv
    assert install.argv.count("--reinstall-package") == 2
    assert ["-e", str(tmp_path / "DetectMateLibrary")] == install.argv[-2:]

def test_library_suite_stops_containers_even_when_tests_fail(tmp_path): ...
    # fake runner returns 1 for the pytest Cmd → run_suite returns 1 and the last Cmd is `compose ... down`
def test_library_suite_fails_when_mongo_never_answers(tmp_path): ...
    # ping always 1 → returns non-zero without running pytest, still runs `down`
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_suites.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the two suites.
- [ ] **Step 4: Run** the same command. Expected: PASS.
- [ ] **Step 5: Real run.** Command: `uv run ws suite service`. Expected: all pass, in well under a minute (the spike saw 169 passed in about 15 s); record the count. Then run `uv run ws suite library`. It needs Docker and takes about 10 min. Expected: pass, with the containers gone afterwards (`docker ps` shows no mongo or redis from this run). Check that `DetectMateService/.venv` was not modified (its mtime is unchanged).
- [ ] **Step 6: Commit** `feat: downstream library and service suites`.

---

### Task 9: `ws advance`

**Files:**
- Create: `src/dmws/advance.py`, `tests/unit/test_advance.py`
- Modify: `src/dmws/cli.py` (subcommand `advance`)

**Interfaces:**
- Consumes:
  - `Lock`, `initial_lock`, `parse_lock`, `dump_lock`, `now_utc` (Task 3)
  - `Gh`, `Issue` (Task 4)
  - `advance_suites`, `SUITES`, `REPOS` (Task 3/7)
  - `checkout` (Task 6), `build_performance` (Task 6), `run_suite` (Task 7/8)
- Produces:
  - `ISSUE_LABEL = "lock-advance"`, `ISSUE_TITLE = "Lock advance blocked"`
  - `@dataclass(frozen=True) class CandidateResult: passed: bool; failed_suites: list[str]`
  - `RunCandidate = Callable[[dict[str, str], list[str]], CandidateResult]`
  - `@dataclass(frozen=True) class AdvanceOutcome: status: Literal["noop", "skipped", "advanced", "partial", "blocked"]; lock: Lock | None; failures: dict[str, list[str]]`
  - `class AdvanceError(RuntimeError)`
  - `current_tips(gh: Gh, lock: Lock | None) -> dict[str, str]`
  - `advance(lock: Lock | None, tips: dict[str, str], run_candidate: RunCandidate, now: str) -> AdvanceOutcome`
  - `attempt_marker(tips: Mapping[str, str]) -> str`, which gives `<!-- dmws-attempt: {json} -->`
  - `read_marker(body: str) -> dict[str, str] | None`
  - `report(gh: Gh, outcome: AdvanceOutcome, tips: Mapping[str, str], run_url: str) -> None`
  - `make_run_candidate(workdir: Path, cache_dir: Path | None) -> RunCandidate`
  - `advance_command(lock_file: Path, gh: Gh, run_candidate: RunCandidate, run_url: str, retry: bool) -> AdvanceOutcome`
- Produces the CLI `ws advance --lock-file F --workdir D [--cache-dir C] [--run-url U] [--retry] [--github-output F]`.
  - It writes `status=<status>` and `lock_changed=true|false`.
  - It rewrites `F` when the lock changed.
  - It exits 0 unless the tool itself crashes. The workflow turns `blocked` and `partial` into a red run.

`advance()` algorithm:

```
if lock is None:
    r = run_candidate(tips, list(SUITES))
    return advanced(initial_lock(tips, now)) if r.passed else blocked({repo: r.failed_suites for repo in tips})
changed = [r.name for r in REPOS if tips[r.name] != lock.sha(r.name)]
if not changed: return noop
r = run_candidate(tips, advance_suites(set(changed)))
if r.passed: return advanced(lock.with_shas(tips, now))
if len(changed) == 1: return blocked({changed[0]: r.failed_suites})
cur, failures = lock, {}
for repo in changed:                                    # dependency order; accumulate so the written lock was tested whole
    cand = {**cur.shas(), repo: tips[repo]}
    r = run_candidate(cand, advance_suites({repo}))
    if r.passed: cur = cur.with_shas(cand, now)
    else: failures[repo] = r.failed_suites
return partial(cur, failures) if cur != lock else blocked(failures)
```

**Other behaviour:**
- **`current_tips`:** a missing branch (`branch_sha` → `None`) falls back to the locked SHA. If there is no lock to fall back on, it raises `AdvanceError` naming the repo.
- **`advance_command`:** a missing lock file means no lock. With `retry=False`, if an open `lock-advance` issue's marker equals the current tips, it returns `skipped` without running anything.
- **`report`:**
  - On `advanced` it closes any open issue with the comment `Lock advanced. <run_url>`.
  - On `blocked` or `partial`, the body is: a table of failing repo, tip SHA (linked) and failed suites; the run URL; the line `Close this issue or dispatch advance-lock with retry to test again.`; and the marker.
  - With no open issue it creates one. If one is open and the failure table changed, it edits the body and comments `Still blocked, failures changed. <run_url>`. If nothing changed it does nothing.
  - On `noop` and `skipped` it does nothing.
- **`make_run_candidate`:**
  1. Set `root = workdir / sha256(sorted shas)[:12]`; delete it first if it exists.
  2. Run `checkout`, then `build_performance`, then each suite.
  3. If checkout or build raises, return `CandidateResult(False, ["setup"])`.
  4. Always delete `root` afterwards.

- [ ] **Step 1: Write the failing tests**

```python
def test_noop_when_tips_equal_lock():
    out = advance(make_lock(), make_lock().shas(), never_called, NOW)
    assert out.status == "noop"

def test_all_tips_pass_advances_everything_in_one_run():
    calls = []
    out = advance(make_lock(), tips(lib="b", svc="c"), recording(calls, passed=True), NOW)
    assert out.status == "advanced" and len(calls) == 1
    assert calls[0][1] == ["fast", "library", "service"]
    assert out.lock.sha("DetectMateLibrary") == sha("b")

def test_falls_back_to_singles_and_accumulates():
    # all-tips fails; Library alone passes; Service alone (on top of new Library) fails
    out = advance(make_lock(), tips(lib="b", svc="c"), scripted([False, True, False]), NOW)
    assert out.status == "partial"
    assert out.lock.sha("DetectMateLibrary") == sha("b") and out.lock.sha("DetectMateService") == sha("a")
    assert out.failures == {"DetectMateService": ["fast"]}
    assert scripted.calls[2][0]["DetectMateLibrary"] == sha("b")   # Service was tested with the new Library

def test_single_changed_repo_is_not_tested_twice(): ...
def test_no_lock_creates_initial_lock_or_blocks(): ...
def test_current_tips_keeps_locked_sha_for_missing_branch():
    gh = FakeGh(branches={...all but Library...})
    assert current_tips(gh, make_lock())["DetectMateLibrary"] == sha("a")

def test_marker_round_trip(): ...
def test_skips_when_open_issue_marker_matches_tips(tmp_path): ...   # status "skipped", run_candidate never called
def test_retry_ignores_the_marker(tmp_path): ...
def test_report_creates_issue_with_marker_and_run_url(): ...
def test_report_closes_issue_on_advance(): ...
def test_report_is_silent_when_failures_unchanged(): ...            # no ("comment", ...) / ("edit", ...) in gh.calls
def test_run_candidate_reports_setup_failure_and_cleans_up(tmp_path): ...  # inject failing checkout via monkeypatch
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_advance.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `advance.py` and the subcommand.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: ws advance`.

---

### Task 10: `ws merge-pair` and `scripts/merge-pair.sh`

**Files:**
- Create: `src/dmws/merge_pair.py`, `scripts/merge-pair.sh`, `tests/unit/test_merge_pair.py`
- Modify: `src/dmws/cli.py` (subcommand `merge-pair`)

**Interfaces:**
- Consumes: `PrRef` (Task 5); `Gh`, `PrStatus` (Task 4); `REPO_NAMES`, `get_repo` (Task 3).
- Produces:
  - `parse_pr_url(url: str) -> PrRef`, which accepts only `https://github.com/ait-detectmate/<Repo>/pull/<N>`
  - `class MergePairError(RuntimeError)`
  - `merge_pair(gh: Gh, urls: list[str], method: str = "merge", dry_run: bool = False, out: Callable[[str], None] = print) -> None`
- Produces the CLI `ws merge-pair URL... [--method merge|squash|rebase] [--dry-run]`. It exits 1 on `MergePairError` and prints its message.
- Produces `scripts/merge-pair.sh`, which is `exec uv run --project "$(dirname "$0")/.." ws merge-pair "$@"`.

`merge_pair` behaviour:
1. Require at least 2 URLs for distinct repos.
2. Read every `pr_status` and collect every problem before failing. A PR passes when its state is `OPEN`, `review_decision == "APPROVED"` and `ecosystem_conclusion == "SUCCESS"`. Any problem raises one error listing all of them, and nothing merges.
3. With `dry_run`, stop here after printing `ready`.
4. Merge in `REPO_NAMES` order.
5. If merge k raises, raise `MergePairError` listing merged PRs, unmerged PRs and the next step: `merge the rest by hand, then run: gh workflow run advance-lock.yml -R ait-detectmate/DetectMateWorkspace`. Don't dispatch.
6. After all merges, dispatch `advance-lock.yml` on `main` and print the Actions URL.

- [ ] **Step 1: Write the failing tests**

```python
def test_refuses_and_merges_nothing_when_any_pr_not_ready():
    gh = FakeGh(statuses={LIB: PrStatus("OPEN", "REVIEW_REQUIRED", sha("b"), "SUCCESS"),
                          SVC: PrStatus("OPEN", "APPROVED", sha("c"), "FAILURE")})
    with pytest.raises(MergePairError) as e:
        merge_pair(gh, [LIB_URL, SVC_URL])
    assert "not approved" in str(e.value) and "ecosystem check is FAILURE" in str(e.value)
    assert not [c for c in gh.calls if c[0] == "merge"]

def test_merges_in_dependency_order_then_dispatches():
    merge_pair(ready_gh, [SVC_URL, LIB_URL])
    assert [c[:3] for c in ready_gh.calls] == [("merge", LIB_SLUG, 5), ("merge", SVC_SLUG, 9),
                                               ("dispatch", "ait-detectmate/DetectMateWorkspace", "advance-lock.yml")]

def test_partial_failure_names_merged_and_unmerged_and_does_not_dispatch(): ...
def test_rejects_single_url_same_repo_twice_and_foreign_urls(): ...
def test_dry_run_checks_only(): ...
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_merge_pair.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `merge_pair.py`, the subcommand and the script (executable).
- [ ] **Step 4: Run** `uv run pytest tests/unit -q && scripts/merge-pair.sh --help`. Expected: PASS, and usage printed.
- [ ] **Step 5: Commit** `feat: ws merge-pair`.

---

### Task 11: Workflows

**Files:**
- Create: `.github/workflows/ecosystem-check.yml`, `.github/workflows/advance-lock.yml`, `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: the CLI commands `ws resolve`, `ws checkout`, `ws build-performance`, `ws suite` and `ws advance` (Tasks 5–9).
- Produces the reusable workflow `ait-detectmate/DetectMateWorkspace/.github/workflows/ecosystem-check.yml@main`.
  - Inputs: `repo` (string, required), `sha` (string, required), `tool_ref` (string, default `main`).
  - Its final job is named `ecosystem-result`, so the check on a caller PR reads `ecosystem / ecosystem-result`. `pr_status` (Task 4) matches that suffix.

**`ecosystem-check.yml`** (`on: workflow_call`; permissions `contents: read`, `pull-requests: read`; env `UV_PYTHON: "3.12"`):
- **`resolve`** (timeout 5 min).
  - Check out `ait-detectmate/DetectMateWorkspace` at `inputs.tool_ref`, then set up uv with `enable-cache: true`.
  - Pass the PR body only through `env: PR_BODY: ${{ github.event.pull_request.body }}`. In a called workflow, `github.event` is the caller's PR event.
  - Write it to `$RUNNER_TEMP/body.txt` with `printf '%s'` and run `uv run ws resolve --repo "$REPO" --sha "$SHA" --body-file … --github-output "$GITHUB_OUTPUT" --summary "$GITHUB_STEP_SUMMARY"`, with `GH_TOKEN: ${{ github.token }}`.
  - Job outputs: `resolved`, `suites`.
- **`suite`** (needs `resolve`; timeout 30 min; `strategy: fail-fast: false, matrix: suite: ${{ fromJSON(needs.resolve.outputs.suites) }}`; `name: suite (${{ matrix.suite }})`). Steps:
  1. Check out the tool at `tool_ref` and set up uv.
  2. Write `needs.resolve.outputs.resolved` (via env) to a file and run `uv run ws checkout --root .candidate --resolved <file>`.
  3. Put the Performance SHA (`git -C .candidate/DetectMatePerformance rev-parse HEAD`) in a step output.
  4. Use `actions/cache@v4` with path `.cache/perf-so` and key `perf-so-cp312-<that sha>`.
  5. Run `uv run ws build-performance --root .candidate --cache-dir .cache/perf-so`.
  6. Run `uv run ws suite "$SUITE" --root .candidate`.
- **`ecosystem-result`** (needs `[resolve, suite]`, `if: always()`). It passes only when both `needs.resolve.result` and `needs.suite.result` are `success`; it echoes both first.

**`advance-lock.yml`:**
- Triggers: `schedule: cron "*/10 * * * *"` and `workflow_dispatch` with the boolean input `retry`.
- `concurrency: { group: advance-lock, cancel-in-progress: false }`; permissions `contents: write`, `issues: write`; timeout 240 min.
- Steps:
  1. Check out `main` (the tool).
  2. Check out `ref: lock` into `.lock-branch`. Task 12 creates that branch.
  3. Set up uv.
  4. No `actions/cache` here: most runs are no-ops, and saving a cache on each would pile up 144 entries a day. The in-run `--cache-dir` below still spares rebuilding the same Performance SHA for each candidate.
  5. Run `uv run ws advance --lock-file .lock-branch/ecosystem.lock --workdir "$RUNNER_TEMP/candidates" --cache-dir "$RUNNER_TEMP/perf-so" --run-url "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/actions/runs/$GITHUB_RUN_ID" --github-output "$GITHUB_OUTPUT"`. Add `--retry` when `inputs.retry` is true.
  6. If `lock_changed == 'true'`, commit as `github-actions[bot]` with the message `Advance lock` and run `git push origin HEAD:lock` in `.lock-branch`.
  7. Fail the job when `status` is `blocked` or `partial`. This step must come after the commit step.

**`ci.yml`:**
- Triggers: `pull_request` to `main` (types `opened, synchronize, reopened, edited`) and `push` to `main`.
- Job `unit`: `uv run prek run -a` and `uv run pytest tests/unit -q`.
- Job `ecosystem` runs on `pull_request` only. It calls `uses: ./.github/workflows/ecosystem-check.yml` with `repo: DetectMateWorkspace`, `sha` set to the PR head, and `tool_ref` set to the PR head, so tool changes are tested by their own PR.
- On `edited` events, both jobs run only when `github.event.changes.body` is set.

- [ ] **Step 1: Write the three files.**
- [ ] **Step 2: Validate.** Command: `uv run prek run -a`. Expected: `check-github-workflows` passes. Also check by eye: no `${{ }}` expression is interpolated directly into a `run:` script. Each one goes through `env:`.
- [ ] **Step 3: Commit** `ci: ecosystem check, lock advance, workspace CI`.

---

### Task 12: README, publish, first lock

**Files:**
- Create: `README.md`

**Interfaces:**
- Consumes: everything above.
- Produces:
  - the public repo `ait-detectmate/DetectMateWorkspace`
  - the branch `lock`, holding `README.md` and, after the first advance, `ecosystem.lock`
  - the label `lock-advance`

- [ ] **Step 1: Write `README.md`.** Sections:
  1. what this repo is
  2. quick start: `./bootstrap.sh`, `uv run ws build-performance`, `uv run ws suite fast`
  3. layout
  4. how PR checks work: the lock; the suites table; the workflow and `ws` from `main`, with tests and `env/` from the locked workspace commit
  5. paired changes: `Depends-On:` syntax, merging with `scripts/merge-pair.sh`, the red window of about 10 minutes, and "a check that fails inside it passes on re-run"
  6. lock advance: the `lock-advance` issue, and retrying by closing the issue or dispatching with `retry`
  7. local commands. **Local mode** tests your sibling checkouts as they are: `uv run ws build-performance && uv run ws suite fast` (plus `suite library` / `suite service`). **Lock mode** reproduces what CI tested: `uv run ws resolve > r.json`, then `ws checkout --root <empty dir> --resolved r.json`, `ws build-performance --root <dir>` and `ws suite fast --root <dir>`. To reproduce a PR's check, add `--repo <Repo> --sha <head sha> --body-file <PR body>` to `resolve`.
  8. known limits:
     - tool and workflow changes on `main` take effect immediately and are not locked
     - GitHub disables scheduled workflows after 60 days without repo activity
     - `ws build-performance` rewrites the tracked `.so` in your Performance clone

  Run `uv run prek run -a`. Expected: pass (including the denylist). Commit `docs: README`.
- [ ] **Step 2: Ask the user** before creating the public repo. Show them `git log --stat` and confirm nothing from `project_work/` is in any commit (`git log --all --name-only | grep -c project_work` gives `0`).
- [ ] **Step 3: Publish**
  - `gh repo create ait-detectmate/DetectMateWorkspace --public --description "Workspace and cross-repo compatibility tests for DetectMate" --source . --remote origin --push`
  - Create the orphan branch `lock` with only a `README.md` ("This branch holds `ecosystem.lock`, written by `advance-lock.yml`. Do not edit by hand.") and push it. Use a temporary `git worktree`, so the main checkout is untouched.
  - `gh label create lock-advance -R ait-detectmate/DetectMateWorkspace --color B60205 --description "ws advance could not move the lock"`
- [ ] **Step 4: First lock.** Run `gh workflow run advance-lock.yml -R ait-detectmate/DetectMateWorkspace` and watch it with `gh run watch`. Expected: status `advanced`; `gh api 'repos/ait-detectmate/DetectMateWorkspace/contents/ecosystem.lock?ref=lock' -H 'Accept: application/vnd.github.raw'` shows all five repos.

  If it ends `blocked`, read the issue, fix forward and dispatch again. Do not hand-write a lock.
- [ ] **Step 5: Exercise `ci.yml`.** Open a small workspace PR, for example adding the check badge to the README. Expected: `unit` and `ecosystem / ecosystem-result` both pass, with only `suite (fast)` in the matrix.
- [ ] **Step 6: Optional, user's call.** Suggest a ruleset on workspace `main` matching the child repos (PR plus one approval). The `lock` branch stays unprotected, because the bot pushes there.

---

### Task 13: Child repos call the check (non-required)

**Files (one PR per repo, each from `development` into `development`):**
- Create: `DetectMateLibrary/.github/workflows/ecosystem.yml`
- Create: `DetectMateService/.github/workflows/ecosystem.yml`
- Create: `DetectMatePerformance/.github/workflows/ecosystem.yml`

**Interfaces:**
- Consumes: `ecosystem-check.yml@main` (Task 11).

Each file is the same except for `repo`:

```yaml
name: Ecosystem
on:
  pull_request:
    branches: [development, main]
    types: [opened, synchronize, reopened, edited]
permissions:
  contents: read
  pull-requests: read
jobs:
  ecosystem:
    if: github.event.action != 'edited' || github.event.changes.body != null
    concurrency:
      group: ecosystem-${{ github.event.pull_request.number }}
      cancel-in-progress: true
    uses: ait-detectmate/DetectMateWorkspace/.github/workflows/ecosystem-check.yml@main
    with:
      repo: DetectMateLibrary          # DetectMateService / DetectMatePerformance
      sha: ${{ github.event.pull_request.head.sha }}
```

Concurrency sits on the job, not the workflow. That way a title-only edit is skipped and does not cancel a running check.

- [ ] **Step 1: Ask the user** before pushing branches and opening PRs in the three repos.
- [ ] **Step 2: Library.** Read `DetectMateLibrary/AGENTS.md`. Create the branch `ci/ecosystem-check` from an up-to-date `development`, add the file, commit without a `Co-Authored-By` line, push, and run `gh pr create --base development`. In the PR body, explain the check and that it is not required yet.
- [ ] **Step 3: Service and Performance.** Do the same in each. Performance's local clone is on `main`, so create the branch from `origin/development`.
- [ ] **Step 4: Verify each PR.** Expected:
  - Library's PR shows `ecosystem / ecosystem-result` green, with matrix legs `fast` and `service`.
  - Service's PR shows `fast` only.
  - Performance's PR shows `fast`, `library` and `service`.
  - Wall-clock is about 10 minutes or less. Record each duration.

  Then edit one PR body to add the line `Depends-On: ait-detectmate/DetectMateWorkspace#<the Task 12 PR>`. Expected: the check re-runs, and the resolve summary shows that source.
- [ ] **Step 5: Hand the PRs to the team** for review and merge. Don't merge them yourself unless the user says so.

---

## Phase exit (observation, about one week, no code)

Open a workspace issue, "Ecosystem check observation", with these checklist items:
- every red `ecosystem-result`, its cause (real break, flake, infra) and whether a re-run passed
- p50 and max duration per suite leg
- every `lock-advance` issue and how it was resolved
- any red window after a paired merge

Phase 2 starts when the check has run for about a week with no unexplained flakes and legs under about 10 minutes. Then write the Phase 2 plan: the cutover and the required checks.
