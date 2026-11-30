#!/bin/sh
# Fail if any given file contains an entry of the local denylist (case-insensitive).
# Usage: check-denylist.sh FILE...
denylist="${DENYLIST_FILE:-project_work/denylist.txt}"
if [ ! -f "$denylist" ]; then
    echo "check-denylist: $denylist not found, skipping" >&2
    exit 0
fi
patterns=$(mktemp)
trap 'rm -f "$patterns"' EXIT
grep -v '^[[:space:]]*$' "$denylist" > "$patterns"
if [ ! -s "$patterns" ]; then
    exit 0
fi
status=0
for f in "$@"; do
    hits=$(grep -n -i -F -f "$patterns" -- "$f")
    if [ -n "$hits" ]; then
        printf '%s\n' "$hits" | sed "s|^|$f:|"
        status=1
    fi
done
exit $status
