#!/bin/bash
set -eu
D=$1
I='.hat-evidence,.venv,*.pyc,*.egg-info,venv,build-env,mac-env,build,dist,launch.sh,launch.sh.pre-setup,*.spec'
mods=(pet_config.py tests/test_pet_config_{validation,loading,saving}.py)
scope=$(IFS=,; echo "${mods[*]}")
args=(); for f in "${mods[@]}"; do args+=(--expect-changed "$f"); done
hybrid_agent_toolkit run --timeout 30 -- /usr/bin/python3 -I -S -B "$D/headless-probe.py" "$PWD" > "$D/headless.json"
PYTHONPYCACHEPREFIX="$PWD/$D/pycache" hybrid_agent_toolkit run --timeout 60 -- /usr/bin/python3 -m compileall -q "${mods[@]}" > "$D/final-syntax.json"
hybrid_agent_toolkit verify --before "$D/before.json" --after "$D/final-tree.json" --ignore "$I" --scope "$scope" --timeout 120 "${args[@]}" --min-tests 55 -- /usr/bin/python3 -B -m unittest discover -s tests -v > "$D/final-verify.json"
/usr/bin/python3 - "$D" "${mods[@]}" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]); mods=sorted(sys.argv[2:]);
def load(x):return json.loads((p/f'{x}.json').read_text())
f=load('final-verify'); v=f['validation']; a=load('scaffold-after')['files']; b=load('final-tree')['files']; old=load('baseline')
assert f['ok'] and f['changes']=={'added':mods,'modified':[],'deleted':[],'violations':[]}
assert not any(f['missing'].values()) and not any(f['validation_changes'].values()) and not f['failures']
for t in set(mods)-{'pet_config.py'}:
    assert b[t] == a['tests/_staged_dr05/'+Path(t).name]
assert load('headless')['returncode']==load('final-syntax')['returncode']==v['returncode']==0 and v['test_count']==55
assert {l for l in old['stderr'].splitlines() if l.endswith(' ... ok')} <= {l for l in v['stderr'].splitlines() if l.endswith(' ... ok')}
print('Full suite:',v['test_count'],'tests, exit',v['returncode'])
print('Final syntax exit:',load('final-syntax')['returncode'])
print(load('headless')['stdout'],end='')
print('Added:',', '.join(mods),'; existing files untouched; acceptance source hashes match the preimplementation freeze.')
PY
