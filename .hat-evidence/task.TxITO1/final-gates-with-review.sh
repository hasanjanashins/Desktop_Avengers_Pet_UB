#!/bin/bash
set -eu
D=$1
I='.hat-evidence,.venv,*.pyc,*.egg-info,venv,build-env,mac-env,build,dist,launch.sh,launch.sh.pre-setup,*.spec'
mods=(README.md pet_config.py pet_animations.py main.py mac_overlay.py)
tests=(tests/test_dr06_{paths,primitives,director,linux,mac,cli,count_compat}.py)
scope=$(IFS=,; echo "${mods[*]},${tests[*]}")
args=(); for f in "${mods[@]}"; do args+=(--expect-modified "$f"); done; for f in "${tests[@]}"; do args+=(--expect-changed "$f"); done
PYTHONPYCACHEPREFIX="$PWD/$D/pycache" hybrid_agent_toolkit run --timeout 60 -- /usr/bin/python3 -m compileall -q "${mods[@]:1}" "${tests[@]}" > "$D/final-syntax.json"
hybrid_agent_toolkit verify --before "$D/before.json" --after "$D/final-tree.json" --ignore "$I" --scope "$scope" --timeout 120 "${args[@]}" --min-tests 84 -- /usr/bin/python3 -B -m unittest discover -s tests -v > "$D/final-verify.json"
hybrid_agent_toolkit run --timeout 40 -- /usr/bin/python3 -B "$D/headless.py" "$D" after > "$D/headless-final.json"
hybrid_agent_toolkit run --timeout 30 -- /usr/bin/python3 -B "$D/default-behavior.py" "$D" after > "$D/default-behavior-final.json"
set +e
hybrid_agent_toolkit run --timeout 40 -- /usr/bin/python3 -B "$D/linux-smoke.py" "$PWD" application > "$D/linux-smoke.json"
smoke=$?
set -e
if [ -f "$D/live-state.path" ]; then
  hybrid_agent_toolkit snapshot "$(cat "$D/live-state.path")" > "$D/state-after.json"
  hybrid_agent_toolkit compare "$D/state-before.json" "$D/state-after.json" > "$D/state-compare.json"
fi
/usr/bin/python3 - "$D" "$smoke" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]); smoke=int(sys.argv[2]); get=lambda name:json.loads((p/f'{name}.json').read_text())
r=get('final-verify'); v=r['validation']; stage=get('prep-after')['files']; a=get('before')['files']; b=get('final-tree')['files']
assert r['ok'] and v['returncode']==0 and v['test_count']==84 and not r['failures'] and not any(r['missing'].values()) and not any(r['validation_changes'].values())
for f in r['changes']['added']:
    frozen = get('G-before')['files'][f] if f.endswith('count_compat.py') else stage['tests/_staged_dr06/'+Path(f).name]
    assert b[f]==frozen
assert {f:d for f,d in a.items() if f.startswith('assets/')}=={f:d for f,d in b.items() if f.startswith('assets/')}
if (p/'state-compare.json').exists(): assert not any(get('state-compare').values()), get('state-compare')
old=get('baseline'); assert {l for l in old['stderr'].splitlines() if l.endswith(' ... ok')} <= {l for l in v['stderr'].splitlines() if l.endswith(' ... ok')}
print('Final syntax/test exits:',get('final-syntax')['returncode'],v['returncode'],'; test count:',v['test_count']); print(r['changes']); print(get('headless-final')['stdout'],end='')
sm=get('linux-smoke'); print('Private GTK smoke exit:',sm['returncode']); print(sm['stdout'],end=''); print(sm['stderr'],end='')
assert smoke==sm['returncode']
PY
if [ "$smoke" -ne 0 ]; then exit "$smoke"; fi
