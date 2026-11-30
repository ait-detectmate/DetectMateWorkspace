# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

This folder is the `DetectMateWorkspace` repo (`ait-detectmate/DetectMateWorkspace`, branch `main`). It holds the DetectMate child repos side by side as gitignored clones, plus the `dmws` tooling (CLI `ws`) and cross-repo tests. Run commands from inside the relevant subfolder.

## DetectMate repos

| Folder | What it is | Remote / branch |
|---|---|---|
| `DetectMateLibrary/` | Core Python library: parsers and detectors over Protobuf schemas | github `ait-detectmate/DetectMateLibrary`, `development` |
| `DetectMateService/` | NNG-based service wrapper that runs Library components (`detectmate` CLI), Docker stack | github `ait-detectmate/DetectMateService`, `development` |
| `DetectMatePerformance/` | C++ (CMake/pybind) + Polars speedups, a dependency of the Library | github `ait-detectmate/DetectMatePerformance`, `development` |
| `DetectMateDataset/` | Datasets for DetectMate | github `ait-detectmate/DetectMateDataset`, `development` |

Dependency chain: Performance → Library → Service, and Dataset → Performance. Service pulls the Library from GitHub (not this local folder), so local Library changes don't reach Service unless you install the local copy.

`DetectMateLibrary/AGENTS.md` has the Library's architecture and rules. Read it before changing Library code. It forbids `Co-Authored-By` lines in commits and committing `docs/design/`.

## Commands

Python 3.12, `uv`, and `prek` for pre-commit hooks.

- Library / Service: `uv sync --dev`, `uv run pytest -q`, `uv run prek run -a`
- Performance: `sh compile.sh` (CMake build, copies `.so` into `src/detectmateperformance/_core/`, runs pytest)
- Workspace tooling (from this folder): `uv run pytest tests/unit`, `uv run ws suite fast`, `uv run prek run -a`

## Cross-repo workflow

- Lock: the tested combination of child repo commits is pinned in `ecosystem.lock` on the `lock` branch; only `ws advance` writes it.
- `Depends-On:` lines: a PR body line `Depends-On: ait-detectmate/<Repo>#<number>` makes checks test that PR together with this one.
- `scripts/merge-pair.sh` merges two dependent PRs in order (README has details).

## Local-only material

`project_work/` is local-only material for outside projects; nothing from it flows into DetectMate repos.
