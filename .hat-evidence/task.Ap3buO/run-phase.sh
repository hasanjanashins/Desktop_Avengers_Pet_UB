#!/bin/bash
set -eu
D=$1
P=$2
bash "$D/prepare-phase.sh" "$D" "$P"
date +%s > "$D/$P-start.epoch"
set +e
hybrid_agent_toolkit adaptive "$D/$P-manifest.json" > "$D/$P-adaptive.stdout" 2> "$D/$P-adaptive.stderr"
rc=$?
set -e
date +%s > "$D/$P-finish.epoch"
printf '%s\n' "$rc" > "$D/$P-adaptive.exit"
cat "$D/$P-adaptive.stdout" "$D/$P-adaptive.stderr"
exit "$rc"
