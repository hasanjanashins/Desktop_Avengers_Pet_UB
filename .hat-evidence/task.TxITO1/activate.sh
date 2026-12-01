#!/bin/bash
set -eu
D=$1; P=$2
source "$D/phase-info.sh"
old=tests/_staged_dr06/test_dr06_$stem.py
new=tests/test_dr06_$stem.py
hybrid_agent_toolkit snapshot . --ignore "$I" > "$D/$P-stage-before.json"
hybrid_agent_toolkit compare "$D/$prev.json" "$D/$P-stage-before.json" > "$D/$P-stage-before-compare.json"
/usr/bin/python3 - "$D/$P-stage-before-compare.json" <<'PY'
import json,sys
assert not any(json.load(open(sys.argv[1])).values()), 'Unexpected change since prior accepted snapshot'
PY
test -f "$old" && test ! -e "$new"
mv --no-clobber -- "$old" "$new"
PYTHONPYCACHEPREFIX="$PWD/$D/pycache" hybrid_agent_toolkit run --timeout 60 -- /usr/bin/python3 -m compileall -q "$new" > "$D/$P-activation-syntax.json"
hybrid_agent_toolkit verify --before "$D/$P-stage-before.json" --after "$D/$P-before.json" --ignore "$I" --scope "$old,$new" --timeout 120 --expect-changed "$old" --expect-changed "$new" --min-tests "$total" -- /usr/bin/python3 -B "$D/check-red.py" "$D" "$prev" "$stem" "$count" "$total" > "$D/$P-activation-verify.json"
/usr/bin/python3 - "$D" "$P" "$old" "$new" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]); k,old,new=sys.argv[2:]; pre=json.loads((p/'prep-after.json').read_text())['files']; after=json.loads((p/f'{k}-before.json').read_text())['files']; r=json.loads((p/f'{k}-activation-verify.json').read_text()); assert pre[old]==after[new]
assert r['changes']=={'added':[new],'modified':[],'deleted':[old],'violations':[]} and r['ok'] and not any(r['missing'].values()) and not any(r['validation_changes'].values()) and not r['failures']
print(r['validation']['stdout'],end='')
PY
