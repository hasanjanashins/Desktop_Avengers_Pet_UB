"""Configure DR-03C only after fixed acceptance tests pass Task B's expected-red gate."""
import json
from pathlib import Path
import sys

p = Path(sys.argv[1])
target = Path('main.py')
start = '    return os.path.dirname(os.path.abspath(__file__))'
end = '    if args.stop:'
lines = target.read_text().splitlines()
assert lines.count(start) == lines.count(end) == 1 and lines.index(start) < lines.index(end)
assert target.read_bytes() == (p / 'main.py.baseline').read_bytes()
assert lines[76] == 'def check_assets():' and lines[675] == 'def parse_args():'
assert lines[750:752] == ['    if args.check_assets:', '        sys.exit(check_assets())']
red = json.loads((p / 'task-b-verify.json').read_text())
assert red['ok'] and red['validation']['test_count'] == 24
spec = {
    'route': 'LOCAL_BOUNDED', 'risk': 'routine', 'validation': 'unittest',
    'target': str(target), 'start': start, 'end': end,
    'signature': 'def check_assets(*, json_output=False):',
    'requirement': (
        'Make only 3 edits in main.py. To conserve context, do NOT read the whole file or '
        'search the repo. If reading, use short ranges at lines 77–114 (check_assets), '
        '711–718 (JSON help and guard), and 751–752 (__main__ asset dispatch); then edit. '
        '1. Add keyword-only json_output=False to check_assets. Keep all existing sprite '
        'enumeration, image checks, Pillow import, exception clauses and file order. '
        'Collect one {"asset": filename, "error": str(exc)} per caught asset failure; '
        'keep each original stderr diagnostic immediately for plain mode only. JSON mode '
        'prints a single json.dumps object to stdout, newline, no stderr: total=len(sprites), '
        'invalid=len(errors), valid=total-invalid, errors sorted by "asset". Use a local '
        'stdlib json import. Plain mode still prints the exact original success message '
        'only if all sprites pass. Both modes return 0 when all valid, else 1. '
        '2. In parse_args(), update --json help to mention both modes; change its guard to '
        'reject only when neither args.list_pets nor args.check_assets and keep diagnostic '
        '"--json requires --list-pets or --check-assets" (original substring is tested). '
        'Leave existing action conflict checks and pet listing outputs exactly as they are. '
        '3. In __main__, pass json_output=args.json to check_assets(). Preserve all other code.'
    ),
    'acceptance': (
        '24 fixed tests pass: the existing 20 plus four asset JSON acceptance tests covering '
        'valid and invalid/missing assets, error count and filename ordering, unchanged '
        'PID state, unrelated cwd, both flag orders, no desktop imports or spawning, '
        'and existing action conflicts. HAT runs /usr/bin/python3 -B -m unittest discover '
        '-s tests -v. No change to suite, assets, render functions, environment, or '
        'plain/JSON pet listings. Do not edit other files or test fixtures.'
    ),
    'min_tests': 24, 'seconds': 180,
}
(p / 'task-c-manifest.json').write_text(json.dumps(spec, indent=2) + '\n')
print('Manifest: main.py only; two exact anchors and keyword-only asset checker interface; 24 fixed tests.')
