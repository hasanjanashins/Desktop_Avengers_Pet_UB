import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from textwrap import dedent

from main import POKEMON


SCRIPT = Path(__file__).resolve().parents[1] / "main.py"
ACTIONS = ("--check-assets", "--stop", "--all", "--interactive", "pikachu")
GUARDED_ENTRYPOINT = dedent("""\
    import os
    import runpy
    import subprocess
    import sys

    class BlockDesktopImports:
        def find_spec(self, fullname, path=None, target=None):
            if fullname.split('.')[0] in {
                'PIL', 'gi', 'cairo', 'AppKit', 'Foundation', 'objc',
                'pet_animations', 'x11_overlay', 'mac_overlay',
            }:
                raise AssertionError(f'Unexpected import: {fullname}')

    def block_process_action(*args, **kwargs):
        raise AssertionError('Unexpected process launch or kill')

    sys.meta_path.insert(0, BlockDesktopImports())
    subprocess.Popen = os.kill = os.killpg = block_process_action
    sys.argv.pop(0)
    runpy.run_path(sys.argv[0], run_name='__main__')
    """)


class ListPetsJsonTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cwd = self.root / "unrelated-cwd"
        self.cwd.mkdir()
        self.state = self.root / "state"
        self.env = os.environ.copy()
        for variable in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"):
            self.env.pop(variable, None)
        self.env["HOME"] = str(self.root)
        self.env["XDG_STATE_HOME"] = str(self.state)

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", *args],
            cwd=self.cwd,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def guarded_cli(self, *args):
        # Run only the entry point, without bundled assets or desktop modules.
        entrypoint = self.root / SCRIPT.name
        shutil.copyfile(SCRIPT, entrypoint)
        return self.cli("-I", "-S", "-c", GUARDED_ENTRYPOINT, str(entrypoint), *args)

    def assert_json_catalog(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertTrue(result.stdout.endswith("\n"), repr(result.stdout))
        self.assertEqual(json.loads(result.stdout), sorted(POKEMON))

    def assert_usage_error(self, expected, *args):
        result = self.guarded_cli(*args)
        diagnostic = f"{args}: {result.stderr}"
        self.assertEqual(result.returncode, 2, diagnostic)
        self.assertEqual(result.stdout, "", diagnostic)
        self.assertIn("usage:", result.stderr, diagnostic)
        self.assertIn(expected, result.stderr, diagnostic)
        self.assertFalse(self.state.exists(), diagnostic)

    def test_json_discovery_from_unrelated_cwd(self):
        for args in (("--list-pets", "--json"), ("--json", "--list-pets")):
            self.assert_json_catalog(self.cli(str(SCRIPT), *args))
            self.assertFalse(self.state.exists(), args)

    def test_json_discovery_without_pillow_or_desktop_imports_preserves_state(self):
        pids = self.state / "poke-deskbuddy" / "pids"
        pids.mkdir(parents=True)
        marker = pids / "pikachu.fixture.pid"
        contents = b"existing state"
        marker.write_bytes(contents)
        before = list(self.state.rglob("*"))

        self.assert_json_catalog(self.guarded_cli("--list-pets", "--json"))
        self.assertCountEqual(self.state.rglob("*"), before)
        self.assertEqual(marker.read_bytes(), contents)

    def test_json_requires_list_pets(self):
        self.assert_usage_error("--json requires --list-pets", "--json")
        for action in ACTIONS:
            if action == "--check-assets":
                continue
            self.assert_usage_error("--json requires --list-pets", "--json", action)

    def test_json_does_not_bypass_list_pets_action_conflicts(self):
        for action in ACTIONS:
            self.assert_usage_error(
                "--list-pets cannot be combined", "--json", "--list-pets", action
            )
