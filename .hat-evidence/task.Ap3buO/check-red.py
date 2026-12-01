import json
import re
import subprocess
import sys
from pathlib import Path

p = Path(__file__).resolve().parent
original = json.loads((p/'baseline.json').read_text())
base_ok = {line for line in original['stderr'].splitlines() if line.endswith(' ... ok')}
phases = {'A': ('validation', 10, 39), 'B': ('loading', 8, 47), 'C': ('saving', 8, 55)}

def test(directory, pattern=None):
    cmd = [sys.executable, '-B', '-m', 'unittest', 'discover', '-s', directory, '-v']
    if pattern:
        cmd.extend(['-p', pattern])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=40)
    print(r.stdout, end='')
    print(r.stderr, end='', file=sys.stderr)
    count = int(re.search(r'^Ran (\d+) tests? in ', r.stderr, re.M)[1])
    ok = {line for line in r.stderr.splitlines() if line.endswith(' ... ok')}
    print(f'{directory} {pattern or "full"}: raw exit={r.returncode}; ran={count}; green={len(ok)}')
    return r, count, ok

def check_red(r, suffix, n):
    assert r.returncode == 1, r.returncode
    blocks = re.findall(r'^={70}\n(.*?)(?=^={70}\n|^-{70}\nRan)', r.stderr, re.M | re.S)
    assert blocks, 'missing tracebacks'
    names = set()
    for b in blocks:
        m = re.match(rf'ERROR: (\w+) \(test_pet_config_{suffix}\.[^\n]+\)', b)
        assert m, b[:500]
        assert '\nNotImplementedError' in b and re.search(r'File "[^"\n]*pet_config\.py", line ', b), b[:1000]
        names.add(m[1])
    assert len(names) == n, (n, names)

stage = sys.argv[1]
if stage == 'scaffold':
    r, count, ok = test('tests')
    assert (r.returncode, count, ok) == (0, 29, base_ok)
    for s, n, _ in phases.values():
        r, count, ok = test('tests/_staged_dr05', f'test_pet_config_{s}.py')
        assert count == n and not ok, (count, ok)
        check_red(r, s, n)
else:
    s, n, total = phases[stage]
    r, count, ok = test('tests')
    assert count == total and len(ok) == total-n and base_ok <= ok, (count, ok)
    check_red(r, s, n)
print('Expected-red gate passed with no unrelated failures.')
