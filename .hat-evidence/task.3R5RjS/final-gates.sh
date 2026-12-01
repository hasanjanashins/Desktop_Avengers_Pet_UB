#!/bin/bash
set -eu
D=$1
I='.hat-evidence,.venv,*.pyc,*.egg-info,venv,build-env,mac-env,build,dist,launch.sh,launch.sh.pre-setup,*.spec'
PYTHONPYCACHEPREFIX="$PWD/$D/pycache" hybrid_agent_toolkit run --timeout 60 -- /usr/bin/python3 -m compileall -q main.py tests/test_list_pets_count.py > "$D/final-syntax.json"
hybrid_agent_toolkit verify --before "$D/after-tests.json" --after "$D/final-tree.json" --ignore "$I" --scope 'main.py' --timeout 120 --expect-modified main.py --min-tests 29 -- /usr/bin/python3 -B -m unittest discover -s tests -v > "$D/final-verify.json"
bash "$D/run-cli-probes.sh" "$D" after
hybrid_agent_toolkit run --timeout 15 -- /usr/bin/python3 -B "$D/check-cli-probes.py" "$D" > "$D/cli-check.json"
hybrid_agent_toolkit snapshot assets > "$D/assets-after.json"
hybrid_agent_toolkit snapshot "$D/probe-state" > "$D/probe-state-after.json"
hybrid_agent_toolkit snapshot "$(cat "$D/live-state.path")" > "$D/live-state-after.json"
for kind in assets probe-state live-state; do
    hybrid_agent_toolkit compare "$D/$kind-before.json" "$D/$kind-after.json" > "$D/$kind-compare.json"
done
/usr/bin/python3 - "$D" <<'PY'
import json, sys
from pathlib import Path
p = Path(sys.argv[1])
def load(file): return json.loads((p / f'{file}.json').read_text())
r = load('final-verify')
v = r['validation']
print({k:r[k] for k in ('ok','changes','missing','validation_changes','failures')})
print('Syntax exit:', load('final-syntax')['returncode'], '; unittest:', v['test_count'], 'tests, exit', v['returncode'])
print(load('cli-check')['stdout'], end='')
for kind in ('assets','probe-state','live-state'):
    print(kind, ': ', load(f'{kind}-compare'), sep='')
a, b = load('before')['files'], load('final-tree')['files']
print('Full task added:', sorted(set(b)-set(a)), '; modified:', sorted(k for k in a.keys()&b.keys() if a[k]!=b[k]), '; deleted:', sorted(set(a)-set(b)))
PY
