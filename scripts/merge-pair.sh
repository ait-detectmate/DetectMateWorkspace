#!/bin/sh
set -eu
exec uv run --project "$(dirname "$0")/.." ws merge-pair "$@"
