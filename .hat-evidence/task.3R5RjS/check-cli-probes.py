import json
import sys
from pathlib import Path

p = Path(sys.argv[1])
def load(phase, name):
    r = json.loads((p / f'{phase}-{name}.json').read_text())
    assert not r['timed_out'] and r['error'] is None, r
    return r['returncode'], r['stdout'], r['stderr']

for name in ('list-text', 'list-json', 'assets-text', 'assets-json'):
    old, new = load('before', name), load('after', name)
    assert old == new and new[0] == 0 and new[2] == '', (name, old, new)
    print(f'{name}: unchanged, exit 0')

pets = json.loads(load('before', 'list-json')[1])
for name in ('count', 'count-reversed', 'count-no-pillow'):
    assert load('after', name) == (0, f'{len(pets)}\n', ''), (name, load('after', name))
    print(f'{name}: exit 0, stdout={load("after", name)[1]!r}')

for name, diagnostic in (
    ('standalone', '--count requires --list-pets'),
    ('conflict', '--count cannot be combined with --json'),
    ('conflict-no-list', '--count cannot be combined with --json'),
    ('conflict-assets', '--count cannot be combined with --json'),
    ('no-list', '--count requires --list-pets'),
):
    rc, stdout, stderr = load('after', name)
    assert rc == 2 and stdout == '' and 'usage:' in stderr and diagnostic in stderr, (name, rc, stdout, stderr)
    print(f'{name}: exit 2, {diagnostic}')
