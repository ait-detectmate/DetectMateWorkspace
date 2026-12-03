# DetectMateWorkspace agent guide

This file guides coding agents working in this repository. `AGENTS.md` and `CLAUDE.md` are identical copies: Claude Code reads `CLAUDE.md`, and other tools read `AGENTS.md`.

To change the guide, edit either file. The `sync-agent-docs` pre-commit hook copies your edit to the other file and asks you to stage it. CI fails if the two files differ.

This folder is the `DetectMateWorkspace` repo (`ait-detectmate/DetectMateWorkspace`, branch `main`). It holds the DetectMate child repos side by side as gitignored clones, plus the `dmws` tooling (CLI `ws`) and cross-repo tests. Run commands from inside the relevant subfolder.

## DetectMate repos

| Folder | What it is | Remote / branch |
|---|---|---|
| `DetectMateLibrary/` | Core Python library: parsers and detectors over Protobuf schemas | github `ait-detectmate/DetectMateLibrary`, `development` |
| `DetectMateService/` | NNG-based service wrapper that runs Library components (`detectmate` CLI), Docker stack | github `ait-detectmate/DetectMateService`, `development` |
| `DetectMatePerformance/` | C++ (CMake/pybind) + Polars speedups, a dependency of the Library | github `ait-detectmate/DetectMatePerformance`, `development` |
| `DetectMateDataset/` | Datasets for DetectMate | github `ait-detectmate/DetectMateDataset`, `development` |

Dependency chain: Performance → Library → Service, and Dataset → Performance. Service installs a pinned Library release from PyPI (not this local folder), so local Library changes don't reach Service unless you install the local copy.

`DetectMateLibrary/AGENTS.md` has the Library's architecture and rules. Read it before changing Library code. It forbids `Co-Authored-By` lines in commits and PR messages, and committing `docs/design/`.

## Commands

Python 3.12, `uv`, and `prek` for pre-commit hooks.

- Library / Service: `uv sync --dev`, `uv run pytest -q`, `uv run prek run -a`
- Performance: `sh compile.sh` (CMake build, copies `.so` into `src/detectmateperformance/_core/`, runs pytest)
- Workspace tooling (from this folder): `uv run pytest tests/unit`, `uv run ws suite fast`, `uv run prek run -a`
- Run `uv run prek install` once per clone, so the hooks run on every commit.

## Cross-repo workflow

- Lock: the tested combination of child repo commits is pinned in `ecosystem.lock` on the `lock` branch; only `ws advance` writes it.
- `Depends-On:` lines: a PR body line `Depends-On: ait-detectmate/<Repo>#<number>` makes checks test that PR together with this one.
- `scripts/merge-pair.sh` merges two dependent PRs in order (README has details).
- Where tests go:
  - A test that checks repos working together, such as a Library component run inside the Service, goes in this repo's `tests/fast/`.
  - A test of one repo's own code stays in that repo, even when it uses another repo.
  - Don't add cross-repo tests to the Library or the Service, including the Service's `tests/library_integration/`. The Service's CI tests against a pinned Library release, so it can't see unreleased Library changes.

## Local-only material

`project_work/` is local-only material for outside projects; nothing from it flows into DetectMate repos.

### Agent working files

- Specs, plans and other documents an agent writes for its own work go under `.agents/`:
  - `.agents/specs/` for designs.
  - `.agents/plans/` for implementation plans.
  - Other subfolders as needed, for example scratch data for a one-off task.
- This overrides a tool's default location. For example, the superpowers skills default to `docs/superpowers/`.
- `.agents/` is gitignored. Never commit anything from it, and never force-add it.
- These files exist only on the machine that wrote them. Don't link to them from commits, PR descriptions, issues or tracked files.
- Tool state folders such as `.superpowers/` are gitignored too.
