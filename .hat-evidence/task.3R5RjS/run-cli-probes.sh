#!/bin/bash
set -eu
D=$(realpath "$1")
phase=$2
script=$(realpath main.py)
probe() {
    local name=$1
    shift
    hybrid_agent_toolkit run --cwd "$D/foreign-cwd" --timeout 15 -- /usr/bin/env -u DISPLAY -u WAYLAND_DISPLAY -u XAUTHORITY HOME="$D/probe-home" XDG_STATE_HOME="$D/probe-state" /usr/bin/python3 -B "$script" "$@" > "$D/$phase-$name.json"
}
probe list-text --list-pets
probe list-json --list-pets --json
probe assets-text --check-assets
probe assets-json --check-assets --json
if [[ $phase == after ]]; then
    probe count --list-pets --count
    probe count-reversed --count --list-pets
    hybrid_agent_toolkit run --cwd "$D/foreign-cwd" --timeout 15 -- /usr/bin/env -u DISPLAY -u WAYLAND_DISPLAY -u XAUTHORITY HOME="$D/probe-home" XDG_STATE_HOME="$D/probe-state" "$(cat "$D/python-without-pillow.path")" -B "$script" --list-pets --count > "$D/$phase-count-no-pillow.json"
    probe standalone --count || test "$?" -eq 2
    probe conflict --list-pets --count --json || test "$?" -eq 2
    probe conflict-no-list --count --json || test "$?" -eq 2
    probe conflict-assets --check-assets --json --count || test "$?" -eq 2
    probe no-list --check-assets --count || test "$?" -eq 2
fi
