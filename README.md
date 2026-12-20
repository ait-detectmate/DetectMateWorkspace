# DetectMateWorkspace

[![ci](https://github.com/ait-detectmate/DetectMateWorkspace/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ait-detectmate/DetectMateWorkspace/actions/workflows/ci.yml) [![lock advance](https://github.com/ait-detectmate/DetectMateWorkspace/actions/workflows/advance-lock.yml/badge.svg)](https://github.com/ait-detectmate/DetectMateWorkspace/actions/workflows/advance-lock.yml)

DetectMate is a component-based library for log parsing and anomaly detection, split into four repos: Performance, Library, Service and Dataset. This repo tests them together. Every PR in any of them, or in this repo, is checked against the last combination of the other repos' commits that passed together, called the *lock*. You can run the same tests on your local clones. The `ws` command (Python package `dmws`) does both. The four repos are cloned into this repo's folder as gitignored subfolders.

## The ws command

Run it as `uv run ws <command>` from this folder, like every command in this README.

| Command | Run by | What it does |
|---|---|---|
| `suite <name>` | you, CI | Run one test suite: `fast`, `library` or `service` (see How PR checks work) |
| `merge-pair` | you, through `scripts/merge-pair.sh` | Merge dependent PRs in dependency order, then trigger a lock advance |
| `resolve` | CI, or you to reproduce a check | Work out which commit of each repo a PR check tests, and which suites it runs |
| `checkout` | CI, or you to reproduce a check | Clone those commits into an empty directory |
| `advance` | CI | Test the newest commit of every repo together and, if they pass, write the new lock |
| `board-sync` | CI, or you with `--dry-run` | Add open issues (Backlog) and open PRs missing from the project board, and keep each open PR's Review state current (see Project board sync) |
| `build-performance` | you, CI | Compile the C++ extension in DetectMatePerformance |

## Working locally

Needs Python 3.12, `uv`, `git`, and for the Performance build `cmake` and a C++ compiler.

```sh
./setup.sh        # clone missing child repos on `development`, sync both uv projects (flags: --ssh, --no-sync)
```

The two uv projects are this repo (the `ws` tool) and `env/`, whose dependencies are the child repo folders, installed editable, so the `fast` suite tests your clones.

**Local mode** tests your local clones as they are:

```sh
uv run ws build-performance && uv run ws suite fast   # compile Performance, then the cross-repo tests
uv run ws suite library        # needs Docker
uv run ws suite service
```

**Lock mode** reproduces what CI tested, in a separate directory. `ws resolve` fetches the lock from the `lock` branch through `gh` (run `gh auth login` first), or reads a local file with `--lock-file <path>`. Before the first lock advance it prints "No lock yet".

```sh
uv run ws resolve > r.json
uv run ws checkout --root <dir> --resolved r.json
uv run ws build-performance --root <dir>
uv run ws suite fast --root <dir>
```

`<dir>` must be empty or not yet exist; `ws checkout` refuses a non-empty one. `r.json` lists the suites the check runs under `suites`: run each one as above, with `--root <dir>`. To reproduce a PR's check, add `--repo <Repo> --sha <head sha> --body-file <PR body>` to `resolve`. `<Repo>` is the full repo name, such as `DetectMateLibrary`, and `<PR body>` is a file holding the PR's description.

## How PR checks work

The lock is `ecosystem.lock` on this repo's `lock` branch: one commit per repo, the last combination that passed together. Only `ws advance` writes it (see Lock advance below).

A PR check in any repo (Performance, Library, Service, Dataset or this one) takes the lock, replaces the PR's repo with the PR head commit, and tests that combination.

The Library depends on Performance, the Service on the Library, and Dataset on Performance. Suites run as parallel jobs. `fast` always runs; a PR also runs the suites of the repos that depend on its repo:

| PR in | Suites |
|---|---|
| Performance | `fast`, `library`, `service` |
| Library | `fast`, `service` |
| Service, Dataset, Workspace | `fast` |

- `fast`: `tests/fast/` in the `env/` project.
- `library`: the Library's tests, including the Mongo/Redis ones (`--run-ignored`, `--run-ignored-mongo`, `--run-ignored-redis`). Needs Docker (docker compose, ports 27017 and 6379).
- `service`: the Service tests against the checked-out Performance and Library.

The workflow and `ws` always come from workspace `main` (for workspace PRs, the PR head). The tests and `env/` come from the workspace commit in the lock. Child-repo suite environments go to `.ws-venvs/<suite>` and use Python 3.12.

### Paired changes

When a change spans repos, put a line in the PR body:

```
Depends-On: ait-detectmate/DetectMateLibrary#123
```

The check then tests that PR together with this one. A full PR URL is also accepted. These fail the check: a malformed line, another org, an unknown repo, the PR's own repo, two PRs for one repo, or a closed-unmerged PR.

### Merging a pair

`scripts/merge-pair.sh` checks that every PR is open, approved and green, merges them in dependency order, then dispatches `advance-lock.yml` (redundant now that the merges start it, but harmless):

```sh
scripts/merge-pair.sh <URL> <URL> [--method merge|squash|rebase] [--dry-run]
```

After the first merge comes a red window until the lock advances, usually a few minutes after the merge: the other repo's PR checks still run against a lock that predates the merge, so they can fail. A check that fails inside the window passes when re-run after the lock advances.

### Lock advance

`advance-lock.yml` runs after every push to a tracked branch: the child repos start it through their `lock-trigger.yml`, and this repo through its own push trigger. It also runs on dispatch, and hourly at minute 23 as a fallback. Runs never overlap; runs that wait collapse into one. It tests the branch tips (the newest commit on each repo's tracked branch: `development` for the child repos, `main` for this one) together and, if they pass, writes the new `ecosystem.lock` to the `lock` branch. If the lock cannot move, it opens (or updates) an issue labelled `lock-advance` listing the failing suites per repo. The same failing combination is not re-tested until a tip changes.

To retry without a new commit, close the issue, or dispatch the workflow with the `retry` input:

```sh
gh workflow run advance-lock.yml -R ait-detectmate/DetectMateWorkspace -f retry=true
```

A child repo starts the advance as the org's GitHub App DetectMate Lock Trigger. The app has one permission, Actions read and write, and is installed on DetectMateWorkspace only. Actions write is the least that starting a workflow needs, but it allows more: the token can start any workflow here on any branch, cancel, re-run or delete runs, and enable or disable workflows. It can't change code or issues, and it can't reach other repos. Anyone who can change a workflow on a child repo's `development` branch can use the token, so never give the app more permissions.

Each child repo (Performance, Library, Service, Dataset) has the Actions environment `lock-trigger`, whose deployment branches are limited to `development`. It holds the variable `LOCK_APP_CLIENT_ID` (the app's client ID) and the secret `LOCK_APP_PRIVATE_KEY` (its private key). The child repo's `lock-trigger.yml` runs on every push to `development` and passes the secret to `trigger-advance.yml` here, which creates a token and dispatches `advance-lock.yml`. To replace the key, an org owner generates a new one in the app's settings, updates the secret in all four repos, and deletes the old key there.

Create the environment before the child repo's `lock-trigger.yml` is merged. If a workflow names an environment that doesn't exist, GitHub creates it automatically, with no branch rule, and then any branch could use the key. If the environment already exists, check that its deployment branches are limited to `development` before you add the key.

## Where tests go

A test that checks repos working together, such as a Library parser or detector running inside the Service, goes in `tests/fast/` here. Workspace PR checks run this suite against the exact combination of resolved commits, including paired PR heads, rather than relying on the Library version selected by the Service's own CI.

A test of one repo's own code stays in that repo, even when it uses another repo as a dependency. The `library` and `service` suites run those tests against the checked-out commits anyway.

## Project board sync

`board-sync.yml` runs after every lock-advance run, every 4 hours at minute 41 (00:41, 04:41, … 20:41 UTC), and on dispatch. It runs `ws board-sync` against the [DetectMate project board](https://github.com/orgs/ait-detectmate/projects/3):

- Open issues that are not on the board are added with the Status Backlog. Issues already on the board are left alone.
- Open PRs that are not on the board are added with a **Review state** and no Status. Draft PRs are included.
- Every run sets the Review state of each open PR already on the board when it is wrong, including one set by hand.
- Closed issues and PRs, PRs opened by bots, and archived items are never touched.

The PR columns can be up to 4 hours behind; dispatch the workflow with `dry_run` off to update them sooner. What happens to an item later (for example "Pull request merged" sets Done) is set on the board's Workflows page.

Review state puts each open PR in one column of the board's Open PRs view. The first rule that matches wins. Reviews by bots, by the PR's own author, or by people without write access to the repo don't count:

1. **Draft**: the PR is a draft.
2. **Changes requested**: someone's latest review asks for changes, and they haven't been asked to review again since.
3. **Approved**: the PR has the approvals its branch rules require, or the repo requires none and someone approved it.
4. **Review requested**: a person or team has been asked to review, or someone has left a review.
5. **No reviewer**: none of the above. The PR may still be in progress.

The board needs a single-select field `Review state` with exactly these five options (Draft, No reviewer, Review requested, Changes requested, Approved), and a view "Open PRs": Board layout, Column by Review state, filter `is:pr is:open`. The sync checks the field and its options before it reads or changes anything, and fails if one is missing.

PRs stay off the Status columns, which are for issues. The sync can't read these board settings, so check them by hand:

- The view "Board" is filtered to `is:issue`.
- The built-in workflow "Item added to project" applies to issues only. If it also applies to PRs, it gives each PR the Status Backlog seconds after the sync adds it.
- The built-in workflow "Pull request merged" is on and sets Done, so a PR that has a Status anyway ends in Done. "Item closed" covers only PRs closed without merging.

Synced repos (`BOARD_REPOS` in `src/dmws/repos.py`): DetectMateLibrary, DetectMateService, DetectMatePerformance, DetectMateDataset, DetectMateWorkspace, fluent-plugin-nng, fluent-plugin-detectmate and DetectMateWebsite. The app must be installed on each of them; that is also how the job reads a private repo. Issues in DetectMateExperiments and DetectMateAlertInterpretation are added to the board by hand.

A dispatched run is a dry run unless you turn the `dry_run` input off. It prints what it would change:

```sh
gh workflow run board-sync.yml -R ait-detectmate/DetectMateWorkspace -f dry_run=true
```

To check locally with your own `gh` login: `uv run ws board-sync --dry-run`.

The job acts as the org's GitHub App DetectMate Board Sync, so its changes on the board show as made by the app, not by a person. The app is installed on the synced repos listed above, with three permissions: Issues read-only, Pull requests read-only, and organization Projects read and write. Each run creates an installation token that expires within an hour. Never give the app more permissions: anyone who can change a workflow on `main` can use them.

The job runs in the Actions environment `board`, whose deployment branches are limited to `main`, so a workflow started from another branch never sees the key. The environment holds the variable `BOARD_APP_CLIENT_ID` (the app's client ID) and the secret `BOARD_APP_PRIVATE_KEY` (its private key). To replace the key, an org owner generates a new one in the app's settings, updates the secret, and deletes the old key there.

## Layout

| Path | Contents |
|---|---|
| `DetectMate{Performance,Library,Service,Dataset}/` | child repo clones (gitignored, tracked branch `development`) |
| `src/dmws/` | the `dmws` package, CLI `ws` |
| `env/` | cross-repo uv project: editable path sources for the child repos |
| `tests/fast/` | cross-repo integration tests (suite `fast`) |
| `tests/unit/` | tests of the tooling itself: `uv run pytest tests/unit` |
| `setup.sh` | clone child repos and sync both uv projects |
| `scripts/merge-pair.sh` | merge dependent PRs in order |
| `scripts/check-denylist.sh` | pre-commit denylist check |
| `.github/workflows/` | `ecosystem-check.yml`, `advance-lock.yml`, `trigger-advance.yml`, `ci.yml`, `board-sync.yml` |
| `project_work/` | local-only, gitignored |

## Known limits

- Tool and workflow changes on `main` take effect immediately and are not locked.
- GitHub delays or drops most scheduled runs; the lock advance is started by pushes, so it does not depend on them.
- GitHub disables scheduled workflows after 60 days without repo activity. That stops only the hourly lock-advance fallback and the scheduled board sync.
- `ws build-performance` rewrites the tracked `.so` in `DetectMatePerformance/src/detectmateperformance/lib/` in your Performance clone.
