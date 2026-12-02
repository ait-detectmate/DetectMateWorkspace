# DetectMateWorkspace

[![ci](https://github.com/ait-detectmate/DetectMateWorkspace/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ait-detectmate/DetectMateWorkspace/actions/workflows/ci.yml) [![lock advance](https://github.com/ait-detectmate/DetectMateWorkspace/actions/workflows/advance-lock.yml/badge.svg)](https://github.com/ait-detectmate/DetectMateWorkspace/actions/workflows/advance-lock.yml)

Workspace and cross-repo compatibility tests for DetectMate. This repo holds the `dmws` tooling (CLI `ws`), the cross-repo tests, and the GitHub workflows that check every pull request in a DetectMate repo against the rest of the ecosystem. The child repos (Performance, Library, Service, Dataset) live in their own repos and are cloned next to this one as gitignored folders.

## Quick start

Needs Python 3.12, `uv`, `git`, and for the Performance build `cmake` and a C++ compiler.

```sh
./bootstrap.sh                 # clone missing child repos on `development`, run uv sync (flags: --ssh, --no-sync)
uv run ws build-performance    # compile the Performance extension
uv run ws suite fast           # run the cross-repo tests
```

## Layout

| Path | Contents |
|---|---|
| `DetectMate{Performance,Library,Service,Dataset}/` | child repo clones (gitignored, tracked branch `development`) |
| `src/dmws/` | the `dmws` package, CLI `ws` |
| `env/` | cross-repo uv project: editable path sources for the child repos |
| `tests/fast/` | cross-repo integration tests (suite `fast`) |
| `tests/unit/` | tests of the tooling itself: `uv run pytest tests/unit` |
| `bootstrap.sh` | clone child repos and sync both uv projects |
| `scripts/merge-pair.sh` | merge dependent PRs in order |
| `scripts/check-denylist.sh` | pre-commit denylist check |
| `.github/workflows/` | `ecosystem-check.yml`, `advance-lock.yml`, `ci.yml` |
| `project_work/` | local-only, gitignored |

Dependency chain: Performance -> Library -> Service, and Dataset -> Performance.

## How PR checks work

The tested combination of commits is pinned in `ecosystem.lock` on this repo's `lock` branch. A PR check in any repo (Performance, Library, Service, Dataset or this one) takes the lock, replaces the PR's repo with the PR head commit, and tests that combination.

Suites run as parallel jobs. `fast` always runs; the downstream suites depend on which repo the PR is in:

| PR in | Suites |
|---|---|
| Performance | `fast`, `library`, `service` |
| Library | `fast`, `service` |
| Service, Dataset, Workspace | `fast` |

- `fast`: `tests/fast/` in the `env/` project.
- `library`: the Library's tests, including the Mongo/Redis ones (`--run-ignored`, `--run-ignored-mongo`, `--run-ignored-redis`). Needs Docker (docker compose, ports 27017 and 6379).
- `service`: the Service tests against the checked-out Performance and Library.

The workflow and `ws` always come from workspace `main` (for workspace PRs, the PR head). The tests and `env/` come from the workspace commit in the lock. Child-repo suite environments go to `.ws-venvs/<suite>` and use Python 3.12.

## Paired changes

When a change spans repos, put a line in the PR body:

```
Depends-On: ait-detectmate/DetectMateLibrary#123
```

The check then tests that PR together with this one. A full PR URL is also accepted. A malformed line, another org, an unknown repo, the PR's own repo, two PRs for one repo, or a closed-unmerged PR fails the check.

Merge the pair in dependency order with `scripts/merge-pair.sh`, which checks that every PR is open, approved and green, merges them, then dispatches `advance-lock.yml`:

```sh
scripts/merge-pair.sh <URL> <URL> [--method merge|squash|rebase] [--dry-run]
```

Between the first merge and the lock advance there is a red window of about 10 minutes: the other repo's PR checks now run against a lock that predates the merge. A check that fails inside it passes on re-run.

## Lock advance

`advance-lock.yml` runs every 10 minutes and on dispatch. It tests the current branch tips together and, if they pass, writes the new `ecosystem.lock` to the `lock` branch. Only `ws advance` writes the lock. If the lock cannot move, it opens (or updates) an issue labelled `lock-advance` listing the failing suites per repo. The same failing combination is not re-tested until a tip changes.

To retry without a new commit, close the issue, or dispatch the workflow with the `retry` input:

```sh
gh workflow run advance-lock.yml -R ait-detectmate/DetectMateWorkspace -f retry=true
```

## Local commands

Run from this folder.

**Local mode** tests your sibling checkouts as they are:

```sh
uv run ws build-performance && uv run ws suite fast
uv run ws suite library    # needs Docker
uv run ws suite service
```

**Lock mode** reproduces what CI tested. `ws resolve` fetches the lock from the `lock` branch through `gh` (run `gh auth login` first), or reads a local file with `--lock-file <path>`. Before the first lock advance it prints "No lock yet".

```sh
uv run ws resolve > r.json
uv run ws checkout --root <dir> --resolved r.json
uv run ws build-performance --root <dir>
uv run ws suite fast --root <dir>
```

`<dir>` must be empty or not yet exist; `ws checkout` refuses a non-empty one. To reproduce a PR's check, add `--repo <Repo> --sha <head sha> --body-file <PR body>` to `resolve`.

## Known limits

- Tool and workflow changes on `main` take effect immediately and are not locked.
- GitHub disables scheduled workflows after 60 days without repo activity, which stops the lock advancing.
- `ws build-performance` rewrites the tracked `.so` in `DetectMatePerformance/src/detectmateperformance/lib/` in your Performance clone.
