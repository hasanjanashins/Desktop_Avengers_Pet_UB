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
CATALOG_OUTPUT = "".join(f"{name}\n" for name in sorted(POKEMON))


class ListPetsTests(unittest.TestCase):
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

    def assert_catalog(self, result):
        self.assertEqual(result.returncode, 0, result)
        self.assertEqual(result.stdout, CATALOG_OUTPUT)
        self.assertEqual(result.stderr, "")

    def test_lists_exact_catalog_without_display_or_new_state(self):
        self.assert_catalog(self.cli(str(SCRIPT), "--list-pets"))
        self.assertFalse(self.state.exists())

    def test_preserves_existing_pet_state(self):
        pids = self.state / "poke-deskbuddy" / "pids"
        pids.mkdir(parents=True)
        marker = pids / "pikachu.fixture.pid"
        marker.write_bytes(b"existing state")
        before = list(self.state.rglob("*"))

        self.assert_catalog(self.cli(str(SCRIPT), "--list-pets"))
        self.assertCountEqual(self.state.rglob("*"), before)
        self.assertEqual(marker.read_bytes(), b"existing state")

    def test_conflicts_are_usage_errors_without_creating_state(self):
        for conflict in ("pikachu", "--all", "--interactive", "--stop", "--check-assets"):
            with self.subTest(conflict=conflict):
                result = self.cli(str(SCRIPT), "--list-pets", conflict)
                self.assertEqual(result.returncode, 2, result)
                self.assertEqual(result.stdout, "")
                self.assertIn("usage:", result.stderr)
                self.assertIn("--list-pets cannot be combined", result.stderr)
                self.assertFalse(self.state.exists())

    def test_help_advertises_discovery(self):
        result = self.cli(str(SCRIPT), "--help")
        self.assertEqual(result.returncode, 0, result)
        self.assertIn("--list-pets", result.stdout)

    def test_alias_can_list_without_assets_or_desktop_imports(self):
        # Copy only the entry point: no bundled sprites or rendering modules.
        alias = self.root / "spawn-pikachu"
        shutil.copyfile(SCRIPT, alias)
        probe = dedent("""\
            import runpy
            import sys

            class BlockDesktopImports:
                def find_spec(self, fullname, path=None, target=None):
                    if fullname.split('.')[0] in {
                        'PIL', 'gi', 'AppKit', 'Foundation',
                        'pet_animations', 'x11_overlay', 'mac_overlay',
                    }:
                        raise AssertionError(f'Unexpected import: {fullname}')

            sys.meta_path.insert(0, BlockDesktopImports())
            sys.argv.pop(0)
            runpy.run_path(sys.argv[0], run_name='__main__')
            """)
        self.assert_catalog(self.cli("-I", "-S", "-c", probe, str(alias), "--list-pets"))
        self.assertFalse(self.state.exists())
