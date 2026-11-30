# DetectMate Workspace: design

Date: 2026-11-30
Status: approved 2026-11-30. Revised after the builder review, with the user's decisions on paired merges and the docs bot.

## Why

Library changes keep breaking Service, and nobody notices until later. Recent issues:

- Service #168: Library moved its test dummies, so Service's integration tests broke.
- Service #81: the Library removed its reader, which left Service's integration tests out of date.
- Library #46: a protobuf schema change broke Service's `test_parser_integration`.
- Service #24: Service's ConfigManager and the Library loader expected different config shapes.

Each time, someone found the break after the fact, in another person's PR.

Today's CI makes this worse:

- **Service PRs test against a moving target.** `scripts/change_toml.sh` swaps Service's `detectmatelibrary==0.7.2` pin for the latest commit on Library's matching branch. So when a breaking Library change merges, every unrelated Service PR goes red until someone fixes it. This is how the two repos block each other.
- **Push and PR runs test different things.** A Service push has no target branch, so it tests the PyPI pin. A PR tests the Library's latest `development`.
- **Library CI checks nothing about Service.** Its Service step is dead code: the pytest call is commented out, and the `sed` targets a git dependency line Service no longer has.

The aim is one public workspace repo in `ait-detectmate` that does two jobs. Developers use it to set up and work across all DetectMate repos. It also owns the tests that prove the repos work together.

## Goals

1. A change that breaks another DetectMate repo fails in the PR that causes it, before merge.
2. A repo's PR checks never go red because of an unrelated change in another repo.
3. The `development` tips of all repos are known to work together, and so is every released Library + Service pair.
4. A developer can set up the whole ecosystem locally with one command and test local changes across repos.
5. DetectMateDataset is part of the workspace and supplies real log data for the slow tests.

## Non-goals (for now)

- Scoring detection quality (precision/recall, regressions against baselines). The slow tests only check that real data flows through and the output is valid. Scoring may come later.
- Moving `Benchmarks/` out of DetectMateExperiments, or retiring Experiments.
- A monorepo.
- Fluent plugins, Website, AlertInterpretation and other org repos. They stay out of the lock and the tests.
- Changing how each repo publishes packages (PyPI, Docker, docs). Only the release gate and the Service pin bump change.

## Anti-goals (failure even if it technically works)

- A red check on a PR caused by another repo's unrelated change.
- Anything from `project_work/` appearing in the public repo, including names of outside projects.
- Fast tests slow enough that people stop waiting for them. Target: about 10 minutes wall-clock per PR check, with the jobs running in parallel.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | Each repo tests against the other's latest `development` (fix what exists) | Cheap, close to today. Doesn't fix the blocking: once a breaking change merges, the other repo's PRs stay red until its fix lands. |
| **B** | **Known-good lock file in the workspace repo (picked)** | Catches breaks in the PR that causes them and never blocks other repos. Keeps separate repos. Costs more setup and moving parts. |
| C | Merge Library and Service into one repo | The most thorough fix, and the simplest to run long-term. But it's a big migration of history, issues, PRs and habits, CI runs both test suites on every PR, and it's a team decision. |

B was picked because it's the only option that meets goals 1 and 2 while keeping separate repos and the workspace idea.

## Design

### Repo

- **Name:** `ait-detectmate/DetectMateWorkspace` (my call).
- **Public:** Library and Service are public, and a public repo can't call a reusable workflow kept in a private repo.
- **Working copy:** this folder (`~/projects/DM`). The child repos and `project_work/` are gitignored.

Layout:

```
DetectMateWorkspace/
  CLAUDE.md                 # public, generic (see "CLAUDE.md split")
  README.md
  bootstrap.sh              # clones the child repos on their working branches
  ecosystem.lock            # known-good commits (see "Lock")
  pyproject.toml, uv.lock   # uv project for the ecosystem tests
  tests/fast/               # compatibility tests (blocking on PRs)
  tests/slow/               # dataset + Docker stack tests (nightly, release gate)
  scripts/                  # lock resolution, Depends-On parsing, lock advance, merge-pair.sh
  .github/workflows/
    ecosystem-check.yml     # reusable (workflow_call), called from child-repo PRs
    advance-lock.yml        # tries to move the lock forward
    nightly.yml             # slow tests on the current lock
  docs/superpowers/specs/   # this doc
  # gitignored: DetectMateLibrary/ DetectMateService/ DetectMatePerformance/
  #             DetectMateDataset/ project_work/
```

### Repos in the lock

| Repo | Tracked branch |
|---|---|
| DetectMatePerformance | `development` (feature PRs land there; releases go `development` → `main`, like the others) |
| DetectMateLibrary | `development` |
| DetectMateService | `development` |
| DetectMateDataset | `development` |
| DetectMateWorkspace (this repo: the tests themselves) | `main` |

The workspace's own commit is in the lock. Checks run the tests from the locked workspace commit, not from workspace `main`. This makes a test change a paired change like any other (see "Paired breaking changes"), so merging a test change never turns child-repo PRs red on its own.

The dependency chain is Performance → Library → Service. Dataset depends on Performance only.

### Lock

`ecosystem.lock` is a TOML file with one entry per repo: repo slug, tracked branch, commit SHA, and when it last advanced. It records the newest set of commits that passed the fast tests together.

**Using the lock.** Every PR to a tracked branch in Performance, Library or Service is tested as "this PR's head + the other repos at their locked SHAs". The lock only moves when tests pass.

**Rule: anything a downstream repo's own CI runs against the lock must also gate the lock.** Five Service unit-test files outside `library_integration` import `detectmatelibrary`, and Service's own CI uses the locked Library (see "Releases"). Without this rule, a Library change that breaks only those unit tests would advance the lock and turn every Service PR red. So the check runs these as parallel jobs:

| PR in | Fast tests | Plus downstream suites |
|---|---|---|
| Performance | yes | Library's full suite (with Mongo/Redis, about 10 min), Service's full suite (about 3 min) |
| Library | yes | Service's full suite |
| Service | yes | none (its own CI already runs its suite against the lock) |

The lock advance runs all of them. The parallel jobs keep wall-clock time at about 10 minutes, set by the Library suite on Performance PRs.

**Moving the lock forward.** `advance-lock.yml` runs on a schedule (every 10 minutes, a cheap no-op when no tracked tip changed) and on manual dispatch.
1. It first tests all current tips together.
2. If that fails, it tests each changed repo's tip alone against the lock, and advances the ones that pass.
3. When something can't advance, it opens or updates an issue in the workspace repo naming the failing combination and linking the run.

The workflow commits the lock with the workspace's own `GITHUB_TOKEN`. Instant triggering from child-repo pushes, via `repository_dispatch`, can be added later. That needs an org-level GitHub App, which only an org owner can install.

**Paired breaking changes.** A PR may include one or more lines like `Depends-On: ait-detectmate/DetectMateService#123` in its description. A line may also name a workspace PR.
- The check resolves each line to that PR's head SHA. If that PR has already merged, it uses the merge commit.
- The check uses those commits instead of the locked ones for the named repos.
- Editing the PR description re-runs the check.
- Service's own CI resolves `Depends-On` the same way when choosing its Library version, so the Service half of a pair isn't red in its own CI.
- **Merging a pair: both halves together (user decision).** Once one half merges, that repo's `development` no longer works with the locked commit of the other repo, so new PRs there fail until the other half lands. To keep that window short, pairs are merged with `scripts/merge-pair.sh <PR-URL>...`, run locally by a developer with merge rights. It:
  1. checks that every PR in the pair is approved and its check is green
  2. merges them back to back
  3. immediately dispatches `advance-lock.yml`

  The red window is then one lock-advance run, about 10 minutes. A check that fails inside it passes on re-run. The release docs and the workspace README explain this. A pair merged by hand, or with one half abandoned, leaves the window open until someone fixes it; the lock-advance issue makes that visible.
- Rejected alternatives: falling back to the other repo's tip when the lock fails (lets code the lock never approved through), and requiring every breaking change to be backward-compatible (2–3 PRs per breaking change).

### Fast tests (blocking on every PR)

**What's in them.** They start as Service's current `tests/library_integration/`: about 1,200 lines in 5 test files covering parsers, detectors and full pipelines over NNG.
- The tests move to `tests/fast/` in the workspace and are deleted from Service, so they have one owner.
- They launch `python -m service.cli` and import `detectmatelibrary._testutils`. So Service and the Library must both be installed in the test environment.
- Relative paths, such as `AUDIT_LOG = "tests/library_integration/audit.log"`, need fixing.

**How they're called.** `ecosystem-check.yml` is a reusable workflow. Library, Service and Performance each call it from their PR workflow, passing the repo name and the PR head SHA. The check then appears on their PR natively. Once it's stable, the user (repo admin) makes it a required check on `development` in all three repos. It also runs on PRs into `main` but isn't required there; the publish gate (see "Releases") is the hard gate for `main`.

**Building Performance.** Installing Performance from a SHA ships the `.so` files committed in the repo; `setup.py` compiles nothing. On `development`, those files lag behind the C++ source, because a bot only rebuilds them on PRs into `main`. So the check compiles Performance from source (`compile.sh`) for the commit under test, and caches the result per SHA. The publish gate tests the binaries that actually ship.

**Local use.** The same tests run against the local sibling checkouts, installed editable, for testing cross-repo changes before pushing. For example: `uv run pytest tests/fast` with a switch for local vs. lock mode.

### Slow tests (nightly + release gate)

**Data.** DetectMateDataset (`logdatasets`) fetches one or more small, labelled real datasets. CI caches them, keyed on dataset name + the Dataset SHA in the lock. Which datasets and slice sizes is the builder's call. Keep a nightly run well under an hour.

**Two paths:**
1. **Library in-process.** Parser → detector over the dataset slice, in Python.
2. **Docker stack.** Build the Service image with Library and Performance at their locked SHAs. The Service repo already has `docker-compose.library-source.yml.example` for installing the Library from source; build on that. Feed the slice in through a CI compose overlay instead of `/var/log/nginx`, and collect what comes out of `fluentout`.

**"Valid output" means:**
- every emitted message decodes as its schema (`ParserSchema`, `DetectorSchema`)
- the pipeline drains within a timeout
- no component crashes or logs errors
- the parser output count is consistent with the input

The exact assertions are the builder's call, within "valid, not scored".

**When they run:**
- Nightly on the current lock. A failure opens or updates an issue in the workspace repo.
- Before every release (see below).

### Releases (the "merge to main" moment)

Each repo keeps its `development` → `main` PR + tag + publish flow. Most PRs into `main` are Dependabot updates (15 of the last 20 in Service, 17 of 20 in Library), and the version-bump PR comes after the `development` → `main` merge. So gating "the release PR" would miss the commit that actually gets tagged, and gating every PR into `main` with hour-long tests is too costly. Instead:

- **Every PR into `main`:** fast tests, not required.
- **Publish gate (the hard gate).** Each repo's publish workflow gets a required first job that runs fast + slow tests on the tagged commit before anything is uploaded. Those workflows are `python-publish.yml` in Performance and Library, and `docker.yml` plus the PyPI publish in Service. If the gate fails, nothing is published. Fix it and re-tag. This tests exactly what ships.
- **Upstream dependencies as users get them.** In the publish gate, upstream repos are installed from PyPI, resolved through the repo's own constraints and `uv.lock`, not from the lock. Downstream repos are at their locked SHAs. The point of the downstream check is to prove the release works with current downstream `development`.
- **Release order follows the dependency chain: Performance → Library → Service.** Service's release must pin a released Library version, and its publish gate tests against that version. This proves the released pair works.
- **Service's own CI.** PRs into `development` use the Library SHA from the lock, or from `Depends-On`, instead of the PyPI pin. PRs into `main` use the pin. This replaces `scripts/change_toml.sh`.
- **Known gap, out of scope.** Library requires `detectmateperformance>=0.2.0`, so a released Library can pick up a newer Performance release than the one its gate tested. Tightening that is a separate decision.
- The three repos' `docs/release.md` files get the new order and gates.

### CLAUDE.md split

The repo is public, so the root `CLAUDE.md` keeps:
- the DetectMate repos table, dependency chain and commands
- the cross-repo workflow
- a generic rule: "`project_work/` is local-only material for outside projects; nothing from it flows into DetectMate repos"

The details on `project_work/` move to `project_work/CLAUDE.md`, which is gitignored with the rest of `project_work/`. That covers the folder table, the outside project names and the Interfaces commands.

### Changes in the other repos

| Repo | Change |
|---|---|
| Library | Remove the dead Service step in `python-app.yml`. Replace the docs auto-commit step with a fail-if-changed step (see Constraints). Add a PR job that calls `ecosystem-check.yml`. Add the publish gate to `python-publish.yml`. Update `docs/release.md`. |
| Service | Delete `tests/library_integration/` (moved). Replace `scripts/change_toml.sh` with lock-based pinning that honours `Depends-On` (lock on PRs into `development`, pin on PRs into `main`). Add a PR job that calls `ecosystem-check.yml`. Add the publish gate before `docker.yml` and the PyPI publish. Update `docs/release.md`. |
| Performance | Add a PR job that calls `ecosystem-check.yml`. Add the publish gate to `python-publish.yml`. Update its release docs. |
| Dataset | None required for v1. |

### Rollout order

1. Workspace repo: `bootstrap.sh`, `.gitignore`, CLAUDE.md split, README.
2. Lock + fast tests moved in + `ecosystem-check.yml` + `advance-lock.yml`. Child repos call it as a non-required check, and we watch for a week or so for flakiness.
3. Remove the old paths in Service (`change_toml.sh`, `tests/library_integration/`) and Library (dead step). The user makes the check required on `development` in Performance, Library and Service.
4. Slow tests: nightly, then publish gates.
5. Release docs in Performance, Library and Service.

## Constraints

- Python 3.12, `uv`, `prek`, as in the child repos.
- Permissions (checked 2026-11-30): the user has repo-admin rights on Library, Service, Performance and Dataset. That covers required status checks and branch protection. Org members can create public repos, so the user can create the workspace repo. The user's org role is still "member". Installing an org-wide GitHub App, needed later for instant `repository_dispatch` triggering, still needs an org owner. A personal access token could do it now, but it would tie CI to one person's account, so v1 sticks with the 30-minute schedule.
- If the workspace's `main` is protected, the lock commits need a bypass for `github-actions` or a dedicated branch. Builder's call.
- No repo requires any CI check today. The active rulesets only block deletion and force-push and require one approval, so making the ecosystem check required is new.
- Bots push commits to PR branches with `GITHUB_TOKEN`: Library's "Automated documentation update" on all PRs, and Performance's `.so` rebuild (`build-test.yml`) on PRs into `main`. Commits pushed with `GITHUB_TOKEN` don't start new workflow runs, so a required check never reports on the bot's head commit, and the PR stays blocked. Resolution (user decision): Library's "Commit and Push Changes" step stops pushing. Instead it fails when the test run left tracked files changed, with a message like: "Generated docs are out of date. Run `uv run pytest tests/test_docs` and commit the changes under `docs/`." (`tests/test_docs/test_doc_examples.py` runs `docs/examples/config/update.py`, which regenerates the docs.) The step's `contents: write` permission can then drop to `read`. Performance's `.so` bot is unaffected, because the check is required only on `development`.
- Performance is C++ (CMake/pybind), so building it from a SHA is slow. Cache built wheels keyed on the Performance SHA.
- Service integration tests have been flaky before (Service #17, #47, #59, #126). Watch this in rollout step 2, before making the check required.

## Left to the builder

- `ecosystem.lock` field names and the exact TOML shape.
- Script language for lock resolution and advancing (Python under `uv` is the natural fit).
- How local vs. lock mode is switched for the tests.
- Dataset choice, slice size, cache keys, and the exact "valid output" assertions.
- Whether the slow Docker-stack test uses a CI-only compose overlay or a separate compose file.
- Issue labels and format for lock-advance and nightly failures.
