#!/bin/bash
set -eu
D=$1
I='.hat-evidence,.venv,*.pyc,*.egg-info,venv,build-env,mac-env,build,dist,launch.sh,launch.sh.pre-setup,*.spec'
PYTHONPYCACHEPREFIX="$PWD/$D/pycache" hybrid_agent_toolkit run --timeout 60 -- /usr/bin/python3 -m compileall -q tests/test_dr06_count_compat.py > "$D/review-prep-syntax.json"
hybrid_agent_toolkit verify --before "$D/review-fix-before.json" --after "$D/G-before.json" --ignore "$I" --scope 'README.md,tests/test_dr06_count_compat.py' --timeout 120 --expect-modified README.md --expect-changed tests/test_dr06_count_compat.py --min-tests 84 -- /usr/bin/python3 -B "$D/check-red.py" "$D" F-after count_compat 1 84 > "$D/review-prep-verify.json"
/usr/bin/python3 - "$D" <<'PY'
import json,sys
from pathlib import Path
p=Path(sys.argv[1]); v=json.loads((p/'review-prep-verify.json').read_text()); print(v['validation']['stdout'],end='')
assert v['ok'] and v['changes']=={'added':['tests/test_dr06_count_compat.py'],'modified':['README.md'],'deleted':[],'violations':[]} and not any(v['missing'].values()) and not any(v['validation_changes'].values()) and not v['failures']
assert 'ambiguous option: --co' in v['validation']['stderr']
a=json.loads((p/'review-prefix-original.json').read_text()); b=json.loads((p/'review-prefix-regression.json').read_text()); assert a['returncode']==0 and b['returncode']==2
print('Legacy prefix before config:',repr(a['stdout']),'; integration regression exit:',b['returncode'])
PY
