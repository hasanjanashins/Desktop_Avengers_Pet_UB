import json
import re
import subprocess
import sys
from pathlib import Path

p, previous, stem, count, total = sys.argv[1:]
p = Path(p); count, total = int(count), int(total)
baseline = json.loads((p / 'baseline.json').read_text())
if previous != 'prep-after':
    baseline = json.loads((p / f'{previous.split("-")[0]}-verify.json').read_text())['validation']
previous_green = {x for x in baseline['stderr'].splitlines() if x.endswith(' ... ok')}
assert baseline['returncode'] == 0 and len(previous_green) == total-count
r = subprocess.run([sys.executable,'-B','-m','unittest','discover','-s','tests','-v'], capture_output=True, text=True, timeout=45)
print(r.stdout, end=''); print(r.stderr, end='', file=sys.stderr)
assert r.returncode == 1, f'suite should fail before implementation, exit={r.returncode}'
assert re.search(rf'^Ran {total} tests? in ', r.stderr, re.M), 'incorrect test count'
current_green = {x for x in r.stderr.splitlines() if x.endswith(' ... ok')}
assert previous_green <= current_green, 'an earlier passing test regressed'
failures = re.findall(r'^(?:ERROR|FAIL): \w+ \(([^)]+)\)', r.stderr, re.M)
assert failures and all(f.startswith(f'test_dr06_{stem}.') for f in failures), failures
assert 'Failed to import test module' not in r.stderr
print(f'Expected red: raw exit 1, {len(previous_green)} earlier tests green, only test_dr06_{stem} has failures ({total} tests discovered).')
