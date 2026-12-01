"""Verify structured DR-03 evidence, including byte-exact legacy CLI streams."""
from pathlib import Path
import json
import sys
from main import POKEMON, POKEBALL_FILE

p = Path(sys.argv[1]); read=lambda n:json.loads((p/(n+'.json')).read_text())
v=read('final-verify')
for k in ('ok','changes','missing','validation_changes','failures'):
    print(k,v[k])
assert v['ok'] and not any(v['missing'].values()) and not any(v['validation_changes'].values()) and not v['failures']
assert v['changes']=={'added':['tests/test_check_assets_json.py'],'modified':['main.py','tests/test_list_pets_json.py'],'deleted':[],'violations':[]}
assert (v['validation']['returncode'],v['validation']['test_count'])==(0,24)
assert read('final-syntax')['returncode']==0
assert read('frozen-tests-compare')=={'added':[],'modified':['main.py'],'deleted':[],'violations':[]}
a=read('before')['files']; b=read('final')['files']
assets_catalog={name for pair in POKEMON.values() for name in pair}|{POKEBALL_FILE}
asset_paths={f'assets/{name}' for name in assets_catalog}
assert set(k for k in a if k.startswith('assets/'))==asset_paths
assert {k:b[k] for k in b if k.startswith('assets/')}=={k:a[k] for k in asset_paths}
assert not any(read('pid-compare').values()) and not (p/'probe-no-state').exists()
print(f'{len(asset_paths)} bundled asset hashes unchanged, existing PID fixture unchanged, no state created.')
for name, rc in [('plain-valid',0),('plain-invalid',1),('pets-text',0),('pets-json',0)]:
    before=read(name+'-baseline'); after=read(name+'-final')
    actual=tuple(after[key] for key in ('returncode','stdout','stderr'))
    assert actual==tuple(before[key] for key in ('returncode','stdout','stderr')) and actual[0]==rc
    print(f'{name}: exit {rc}, output byte-identical to baseline.')
valid=read('assets-json-final'); foreign=read('assets-json-foreign'); invalid=read('assets-json-invalid')
for row in (valid,foreign,invalid): assert row['stderr']=='' and row['stdout'].endswith('\n')
assert valid['returncode']==foreign['returncode']==0 and invalid['returncode']==1
assert json.loads(valid['stdout'])==json.loads(foreign['stdout'])=={'total':len(asset_paths),'valid':len(asset_paths),'invalid':0,'errors':[]}
data=json.loads(invalid['stdout']); errors=data['errors']
assert data=={'total':len(asset_paths),'valid':len(asset_paths)-2,'invalid':2,'errors':errors}
assert [item['asset'] for item in errors]==['bulbasaur_back.gif','pikachu.gif']
assert all(set(item)=={'asset','error'} and item['error'] for item in errors)
assert 'trailer' in errors[0]['error'] and 'No such file or directory' in errors[1]['error']
print('Successful asset JSON (exit 0):',valid['stdout'].strip())
print('Failure fixture JSON (exit 1):',invalid['stdout'].strip())
