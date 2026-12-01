#!/bin/bash
set -eu
D=$1
P=$2
I='.hat-evidence,.venv,*.pyc,*.egg-info,venv,build-env,mac-env,build,dist,launch.sh,launch.sh.pre-setup,*.spec'
case $P in
 A) stem=validation; prev=scaffold-after; total=39;;
 B) stem=loading; prev=A-after; total=47;;
 C) stem=saving; prev=B-after; total=55;;
 *) exit 2;;
esac
old=tests/_staged_dr05/test_pet_config_$stem.py
new=tests/test_pet_config_$stem.py
hybrid_agent_toolkit snapshot . --ignore "$I" > "$D/$P-stage-before.json"
hybrid_agent_toolkit compare "$D/$prev.json" "$D/$P-stage-before.json" > "$D/$P-stage-before-compare.json"
/usr/bin/python3 - "$D/$P-stage-before-compare.json" <<'PY'
import json,sys
assert all(not v for v in json.load(open(sys.argv[1])).values()), 'Unexpected changes since prior accepted snapshot'
PY
test -f "$old" && test ! -e "$new"
mv --no-clobber -- "$old" "$new"
hybrid_agent_toolkit verify --before "$D/$P-stage-before.json" --after "$D/$P-before.json" --ignore "$I" --scope "$old,$new" --timeout 120 --expect-changed "$old" --expect-changed "$new" --min-tests "$total" -- /usr/bin/python3 -B "$D/check-red.py" "$P" > "$D/$P-activate-verify.json"
/usr/bin/python3 - "$D" "$P" "$old" "$new" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]); letter,old,new=sys.argv[2:]; a=json.loads((p/'scaffold-after.json').read_text()); b=json.loads((p/f'{letter}-before.json').read_text()); r=json.loads((p/f'{letter}-activate-verify.json').read_text())
assert a['files'][old] == b['files'][new] and old not in b['files']
assert r['changes']=={'added':[new],'modified':[],'deleted':[old],'violations':[]}
assert not any(r['missing'].values()) and not any(r['validation_changes'].values()) and not r['failures']
print(r['validation']['stdout'], end='')
print('Acceptance suite activated byte-for-byte:', new)
PY
