#!/bin/sh
# Clone the missing DetectMate child repos next to this script and sync the uv projects.
# Usage: ./bootstrap.sh [--ssh] [--no-sync]
set -eu

BASE="${DMWS_REMOTE_BASE:-https://github.com/ait-detectmate}"
BRANCH=development
SYNC=1
REPOS="DetectMatePerformance DetectMateLibrary DetectMateService DetectMateDataset"

for arg in "$@"; do
    case "$arg" in
        --ssh) BASE="git@github.com:ait-detectmate" ;;
        --no-sync) SYNC=0 ;;
        *)
            echo "usage: $0 [--ssh] [--no-sync]" >&2
            exit 2
            ;;
    esac
done

cd "$(dirname "$0")"

for repo in $REPOS; do
    if [ -d "$repo" ]; then
        current=$(git -C "$repo" rev-parse --abbrev-ref HEAD)
        if [ "$current" != "$BRANCH" ]; then
            echo "WARN $repo is on $current, expected $BRANCH"
        else
            echo "ok   $repo (existing, on $BRANCH)"
        fi
    else
        echo "clone $repo ($BRANCH)"
        git clone --branch "$BRANCH" "$BASE/$repo" "$repo"
    fi
done

if [ "$SYNC" -eq 1 ]; then
    uv sync
    uv sync --project env
fi

cat <<'MSG'

Next steps:
  uv run ws build-performance   # needs cmake and a C++ compiler; rewrites the tracked .so in your Performance clone
  uv run ws suite fast
MSG
