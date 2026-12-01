#!/bin/bash
set -eu
D=$1; shift
for P in "$@"; do
    printf '\n===== DR-06 %s =====\n' "$P"
    bash "$D/activate.sh" "$D" "$P"
    bash "$D/adaptive.sh" "$D" "$P"
    bash "$D/validate.sh" "$D" "$P"
done
