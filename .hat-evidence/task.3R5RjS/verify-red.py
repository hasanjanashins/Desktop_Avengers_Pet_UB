import re
import subprocess
import sys
from pathlib import Path
import json

evidence = Path(__file__).resolve().parent
before = json.loads((evidence / 'baseline-system-python.json').read_text())
result = subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-v'], capture_output=True, text=True, timeout=40)
print(result.stdout, end='')
print(result.stderr, end='', file=sys.stderr)
print(f'Raw unittest exit={result.returncode}')
expected = {
    'test_count_from_unrelated_cwd',
    'test_count_is_headless_without_pillow_and_preserves_state',
    'test_standalone_count_requires_list_pets',
    'test_count_with_check_assets_requires_list_pets',
    'test_count_and_json_are_mutually_exclusive',
}
previous_ok = {line for line in before['stderr'].splitlines() if line.endswith(' ... ok')}
current_ok = {line for line in result.stderr.splitlines() if line.endswith(' ... ok')}
failures = re.findall(r'^FAIL: (\w+) \((test_list_pets_count\.[^)]+)\)\n-{70}\n(.*?)(?=^={70}$|^-{70}$)', result.stderr, flags=re.M | re.S)
assert result.returncode == 1 and 'FAILED (failures=5)' in result.stderr, 'Unexpected baseline result'
assert re.search(r'^Ran 29 tests? ', result.stderr, re.M), 'Unexpected test count'
assert len(previous_ok) == 24 and current_ok == previous_ok, 'Existing regression results changed'
assert len(failures) == 5 and {name for name, _, _ in failures} == expected, 'Unexpected failing tests'
assert all('unrecognized arguments: --count' in details for _, _, details in failures), 'Failure was not caused by the missing flag'
print('Expected-red gate passed: 24 existing tests green, exactly 5 missing-flag failures')
