#!/bin/bash
set -eu
D=$1
I='.hat-evidence,.venv,*.pyc,*.egg-info,venv,build-env,mac-env,build,dist,launch.sh,launch.sh.pre-setup,*.spec'
files=(tests/_staged_dr06/test_dr06_{paths,primitives,director,linux,mac,cli}.py)
test ! -e tests/_staged_dr06/__init__.py
scope="README.md,$(IFS=,; echo "${files[*]}")"
args=(--expect-modified README.md)
for f in "${files[@]}"; do args+=(--expect-changed "$f"); done
PYTHONPYCACHEPREFIX="$PWD/$D/pycache" hybrid_agent_toolkit run --timeout 60 -- /usr/bin/python3 -m compileall -q "${files[@]}" > "$D/prep-syntax.json"
hybrid_agent_toolkit verify --before "$D/before.json" --after "$D/prep-after.json" --ignore "$I" --scope "$scope" --timeout 120 "${args[@]}" --min-tests 55 -- /usr/bin/python3 -B -m unittest discover -s tests -v > "$D/prep-verify.json"
/usr/bin/python3 - "$D" "${files[@]}" <<'PY'
import ast,json,sys
from pathlib import Path
p=Path(sys.argv[1]); fns=list(map(Path,sys.argv[2:])); r=json.loads((p/'prep-verify.json').read_text()); original=json.loads((p/'baseline.json').read_text()); v=r['validation']; assert r['ok'] and v['returncode']==0 and v['test_count']==55 and v['stderr'].splitlines()[:-4]==original['stderr'].splitlines()[:-4]
assert r['changes']=={'added':sorted(map(str,fns)),'modified':['README.md'],'deleted':[],'violations':[]} and not r['failures'] and not any(r['missing'].values()) and not any(r['validation_changes'].values())
for file,n in zip(fns,(4,5,6,3,3,7),strict=True):
    tree=ast.parse(file.read_text(), filename=str(file)); fs=[node for node in ast.walk(tree) if isinstance(node,ast.FunctionDef) and node.name.startswith('test_')]; assert len(fs)==n,(file,len(fs),n)
print('Prep accepted: only docs and 28 staged tests changed; 55 existing tests green.')
PY
