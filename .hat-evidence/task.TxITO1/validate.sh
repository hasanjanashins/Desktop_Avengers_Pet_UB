#!/bin/bash
set -eu
D=$1; P=$2; TAG=${3:-$P}
source "$D/phase-info.sh"
E=$(sed -n 's/^HAT evidence: //p' "$D/$TAG-adaptive.stdout" | head -1)
/usr/bin/python3 - "$D" "$P" "$E" "$total" "$target" <<'PY'
import json,sys
from pathlib import Path
p,e=Path(sys.argv[1]),Path(sys.argv[3]); key,n,target=sys.argv[2],int(sys.argv[4]),sys.argv[5]
r=json.loads((e/'result.json').read_text()); assert r['accepted'] and r['promoted'] and r['reviewed']
assert r['baseline_tests']['test_count']==n and r['baseline_tests']['returncode']==1
b=e/('cloud-build' if r['escalated'] else f"local-{sum(a['kind']=='local' for a in r['attempts'])}")
w=json.loads((b/'worker.json').read_text()); assert w['exit']==0 and w['halt'] is None and not w['denied']
if not r['escalated']: assert w['runtime_verified'] and w['runtime_models']==['qwen3.5:9b']
g=json.loads((b/'gate.json').read_text()); assert g['ok'] and g['syntax_exit']==0 and g['anchor_scope_ok'] and g['structure_error'] is None
assert g['changes']=={'added':[],'modified':[target],'deleted':[],'violations':[]} and not any(g['validation_changes'].values()) and not any(g['missing'].values()) and not g['failures']
assert g['validation']['returncode']==0 and g['validation']['test_count']==n
rows=list(map(json.loads,(e/'cloud-review/worker.jsonl').read_text().splitlines())); assert [r['part']['text'] for r in rows if r.get('type')=='text'][-1].strip()=='ACCEPT'
pre=json.loads((p/f'{key}-before.json').read_text())['files']; hpre=json.loads((e/'before.json').read_text())['files']; assert pre[target]==hpre[target]
print('Review ACCEPT:',e)
PY
PYTHONPYCACHEPREFIX="$PWD/$D/pycache" hybrid_agent_toolkit run --timeout 60 -- /usr/bin/python3 -m compileall -q "$target" > "$D/$P-syntax.json"
hybrid_agent_toolkit run --timeout 60 -- /usr/bin/python3 -B -m unittest discover -s tests -p "test_dr06_$stem.py" -v > "$D/$P-target.json"
hybrid_agent_toolkit verify --before "$D/$P-before.json" --after "$D/$P-after.json" --ignore "$I" --scope "$target" --timeout 120 --expect-modified "$target" --min-tests "$total" -- /usr/bin/python3 -B -m unittest discover -s tests -v > "$D/$P-verify.json"
/usr/bin/python3 - "$D" "$P" "$prev" "$total" "$count" "$target" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]); k,prev,total,n,target=sys.argv[2:]; n,total=int(n),int(total)
def load(f):return json.loads((p/f'{f}.json').read_text())
s=load(f'{k}-syntax'); t=load(f'{k}-target'); r=load(f'{k}-verify'); v=r['validation']; b=load('baseline') if prev=='prep-after' else load(f'{prev.split("-")[0]}-verify')['validation']
assert s['returncode']==t['returncode']==v['returncode']==0 and t['test_count']==n and v['test_count']==total
assert {x for x in b['stderr'].splitlines() if x.endswith(' ... ok')} <= {x for x in v['stderr'].splitlines() if x.endswith(' ... ok')}
assert r['ok'] and r['changes']=={'added':[],'modified':[target],'deleted':[],'violations':[]} and not r['failures'] and not any(r['missing'].values()) and not any(r['validation_changes'].values())
print(f'Accepted {k}: {target}; {n}/{total} targeted/cumulative tests, exits 0; syntax exit 0.')
PY
