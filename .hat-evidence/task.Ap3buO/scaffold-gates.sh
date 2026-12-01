#!/bin/bash
set -eu
D=$1
I='.hat-evidence,.venv,*.pyc,*.egg-info,venv,build-env,mac-env,build,dist,launch.sh,launch.sh.pre-setup,*.spec'
folders=(tests/_staged_dr05/test_pet_config_{validation,loading,saving}.py)
scope="pet_config.py,$(IFS=,; echo "${folders[*]}")"
test ! -e tests/_staged_dr05/__init__.py
PYTHONPYCACHEPREFIX="$PWD/$D/pycache" hybrid_agent_toolkit run --timeout 60 -- /usr/bin/python3 -m compileall -q pet_config.py "${folders[@]}" > "$D/scaffold-syntax.json"
args=(--expect-changed pet_config.py)
for f in "${folders[@]}"; do args+=(--expect-changed "$f"); done
hybrid_agent_toolkit verify --before "$D/before.json" --after "$D/scaffold-after.json" --ignore "$I" --scope "$scope" --timeout 120 "${args[@]}" -- /usr/bin/python3 -B "$D/check-red.py" scaffold > "$D/scaffold-verify.json"
