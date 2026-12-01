#!/bin/bash
set -eu
D=$1
P=$2
I='.hat-evidence,.venv,*.pyc,*.egg-info,venv,build-env,mac-env,build,dist,launch.sh,launch.sh.pre-setup,*.spec'
case $P in
 A) stem=validation; total=39; targeted=10;;
 B) stem=loading; total=47; targeted=8;;
 C) stem=saving; total=55; targeted=8;;
 *) exit 2;;
esac
run_tag=${3:-$P}
A=$(sed -n 's/^HAT evidence: //p' "$D/$run_tag-adaptive.stdout" | head -1)
/usr/bin/python3 - "$D" "$P" "$A" "$total" <<'PY'
import json,sys
from pathlib import Path
D=Path(sys.argv[1]); P=sys.argv[2]; A=Path(sys.argv[3]); n=int(sys.argv[4]); handoff=json.loads((A/'result.json').read_text())
assert handoff['accepted'] and handoff['promoted'] and handoff['reviewed']
assert handoff['baseline_tests']['test_count'] == n and handoff['baseline_tests']['returncode'] == 1
build=A/('cloud-build' if handoff['escalated'] else f"local-{sum(a['kind']=='local' for a in handoff['attempts'])}")
worker=json.loads((build/'worker.json').read_text()); assert worker['exit']==0 and worker['halt'] is None and not worker['denied']
if not handoff['escalated']:
    assert worker['runtime_verified'] and worker['runtime_models']==['qwen3.5:9b']
g=json.loads((build/'gate.json').read_text()); assert g['ok'] and g['anchor_scope_ok'] and g['syntax_exit']==0 and g['structure_error'] is None
assert g['changes']=={'added': [], 'modified': ['pet_config.py'], 'deleted': [], 'violations': []}
assert not any(g['missing'].values()) and not any(g['validation_changes'].values()) and not g['failures']
assert g['validation']['returncode']==0 and g['validation']['test_count']==n
rows=list(map(json.loads,(A/'cloud-review/worker.jsonl').read_text().splitlines()))
assert [r['part']['text'] for r in rows if r.get('type')=='text'][-1].strip()=='ACCEPT'
pre=json.loads((D/f'{P}-before.json').read_text())['files']; hpre=json.loads((A/'before.json').read_text())['files']; assert pre['pet_config.py']==hpre['pet_config.py']
print('Independent review ACCEPT; candidate code and evidence:', A)
PY
PYTHONPYCACHEPREFIX="$PWD/$D/pycache" hybrid_agent_toolkit run --timeout 60 -- /usr/bin/python3 -m compileall -q pet_config.py > "$D/$P-syntax.json"
hybrid_agent_toolkit run --timeout 60 -- /usr/bin/python3 -B -m unittest discover -s tests -p "test_pet_config_$stem.py" -v > "$D/$P-targeted.json"
hybrid_agent_toolkit verify --before "$D/$P-before.json" --after "$D/$P-after.json" --ignore "$I" --scope 'pet_config.py' --timeout 120 --expect-modified pet_config.py --min-tests "$total" -- /usr/bin/python3 -B -m unittest discover -s tests -v > "$D/$P-verify.json"
/usr/bin/python3 - "$D" "$P" "$total" "$targeted" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]); letter=sys.argv[2]
def load(name):return json.loads((p/name).read_text())
s=load(f'{letter}-syntax.json'); r=load(f'{letter}-verify.json'); t=load(f'{letter}-targeted.json'); v=r['validation']; prior=load('baseline.json') if letter=='A' else load(f'{chr(ord(letter)-1)}-verify.json')['validation']
assert s['returncode']==t['returncode']==v['returncode']==0 and t['test_count']==int(sys.argv[4]) and v['test_count']==int(sys.argv[3])
assert {l for l in prior['stderr'].splitlines() if l.endswith(' ... ok')} <= {l for l in v['stderr'].splitlines() if l.endswith(' ... ok')}
assert r['ok'] and r['changes']=={'added':[], 'modified':['pet_config.py'], 'deleted':[], 'violations':[]}
assert not any(r['missing'].values()) and not any(r['validation_changes'].values()) and not r['failures']
print('Syntax exit',s['returncode'],'targeted',t['test_count'],'tests exit',t['returncode'],'full',v['test_count'],'tests exit',v['returncode'])
print('Changes:',r['changes'])
PY
