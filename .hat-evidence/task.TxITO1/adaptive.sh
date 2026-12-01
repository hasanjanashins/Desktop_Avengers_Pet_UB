#!/bin/bash
set -eu
D=$1; TAG=$2
printf '%s\n' "$TAG" >&2
date +%s > "$D/$TAG-start.epoch"
set +e
hybrid_agent_toolkit adaptive "$D/$TAG-manifest.json" > "$D/$TAG-adaptive.stdout" 2> "$D/$TAG-adaptive.stderr"
rc=$?
set -e
date +%s > "$D/$TAG-finish.epoch"
printf '%s\n' "$rc" > "$D/$TAG-adaptive.exit"
cat "$D/$TAG-adaptive.stderr"
if [ "$rc" -ne 0 ]; then cat "$D/$TAG-adaptive.stdout"; fi
exit "$rc"
