"""Confirm Task A's red acceptance tests without allowing other failures."""
import io
import sys
import unittest

expected = {
    'test_json_discovery_from_unrelated_cwd',
    'test_json_discovery_without_pillow_or_desktop_imports_preserves_state',
    'test_json_requires_list_pets',
    'test_json_does_not_bypass_list_pets_action_conflicts',
}
prefix = 'test_list_pets_json.ListPetsJsonTests.'
suite = unittest.defaultTestLoader.discover('tests')
stream = io.StringIO()
result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
print(stream.getvalue(), file=sys.stderr, end='')
print(f'Raw unittest exit: {int(not result.wasSuccessful())}')
failures = {test.id(): detail for test, detail in result.failures}
assert result.testsRun == 20 and len(result.failures) == 4
assert not (result.errors or result.skipped or result.expectedFailures or result.unexpectedSuccesses)
assert set(failures) == {prefix + name for name in expected}, set(failures)
assert all('error: unrecognized arguments: --json' in trace for trace in failures.values())
print('Expected-red acceptance: 16 existing tests passed; all 4 new tests failed for unrecognized --json.')
