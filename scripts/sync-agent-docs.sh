#!/bin/sh
# Keep AGENTS.md and CLAUDE.md identical.
# If only one of them differs from HEAD, copy it over the other and fail, so the copy gets staged.
# If both differ from HEAD, or neither does, fail when they are not identical.
# Usage: sync-agent-docs.sh (from the repo root, as pre-commit runs it)
a=AGENTS.md
c=CLAUDE.md
for f in "$a" "$c"; do
    if [ ! -f "$f" ]; then
        echo "sync-agent-docs: $f is missing; $a and $c must both exist and be identical" >&2
        exit 1
    fi
done
if cmp -s "$a" "$c"; then
    exit 0
fi
changed() { ! git diff --quiet HEAD -- "$1" 2>/dev/null; }
if changed "$a" && ! changed "$c"; then
    src=$a dst=$c
elif changed "$c" && ! changed "$a"; then
    src=$c dst=$a
else
    echo "sync-agent-docs: $a and $c differ; make them identical (edit one, then copy it over the other)" >&2
    exit 1
fi
cp "$src" "$dst"
echo "sync-agent-docs: copied $src to $dst; stage $dst and commit again" >&2
exit 1
