"""Task B acceptance: only the four new cases are red, for missing asset JSON support."""
import io
import sys
import unittest

names = {
    'test_success_from_unrelated_cwd',
    'test_invalid_and_missing_assets_are_reported_in_name_order',
    'test_headless_without_desktop_imports_preserves_pid_state',
    'test_json_asset_check_keeps_action_conflicts',
}
prefix = 'test_check_assets_json.CheckAssetsJsonTests.'
stream = io.StringIO()
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.discover('tests'))
print(stream.getvalue(), file=sys.stderr, end='')
print(f'Raw unittest exit: {int(not result.wasSuccessful())}')
failures = {getattr(test, 'test_case', test).id(): detail for test, detail in result.failures}
assert result.testsRun == 24 and len(result.failures) == 4, (result.testsRun, len(result.failures))
assert not (result.errors or result.skipped or result.expectedFailures or result.unexpectedSuccesses)
assert set(failures) == {prefix + name for name in names}, set(failures)
assert all('error: --json requires --list-pets' in trace for trace in failures.values())
print('Expected red: 20 existing tests passed; all 4 new tests failed for missing --check-assets JSON support.')
