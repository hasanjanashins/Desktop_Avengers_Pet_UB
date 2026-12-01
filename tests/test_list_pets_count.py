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
REQUIRES_LIST = b"--count requires --list-pets"
GUARDED_ENTRYPOINT = dedent("""\
    import runpy
    import sys

    class BlockDesktopImports:
        def find_spec(self, fullname, path=None, target=None):
            if fullname.split('.')[0] in {
                'PIL', 'gi', 'cairo', 'AppKit', 'Foundation', 'Quartz', 'objc',
                'tkinter', 'Xlib', 'pet_animations', 'x11_overlay', 'mac_overlay',
            }:
                raise AssertionError(f'Unexpected import: {fullname}')

    def block_process_actions(event, args):
        if event in {
            'subprocess.Popen', 'os.exec', 'os.fork', 'os.forkpty',
            'os.posix_spawn', 'os.system', 'os.kill', 'os.killpg',
        }:
            raise AssertionError(f'Unexpected process launch or kill: {event}')

    sys.meta_path.insert(0, BlockDesktopImports())
    sys.addaudithook(block_process_actions)
    sys.argv.pop(0)
    runpy.run_path(sys.argv[0], run_name='__main__')
    """)


class ListPetsCountTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.cwd = self.root / "unrelated-cwd"
        self.cwd.mkdir()
        self.home = self.root / "home"
        self.home.mkdir()
        self.state = self.root / "state"
        self.env = os.environ.copy()
        for variable in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"):
            self.env.pop(variable, None)
        self.env.update(HOME=str(self.home), XDG_STATE_HOME=str(self.state))

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-B", *args],
            cwd=self.cwd,
            env=self.env,
            capture_output=True,
            timeout=10,
        )

    def guarded_cli(self, *args):
        # Run without bundled assets or desktop modules.
        entrypoint = self.root / SCRIPT.name
        shutil.copyfile(SCRIPT, entrypoint)
        return self.cli("-I", "-S", "-c", GUARDED_ENTRYPOINT, str(entrypoint), *args)

    def assert_count_result(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"{len(POKEMON)}\n".encode("ascii"))
        self.assertEqual(result.stderr, b"")

    def assert_no_state(self):
        self.assertFalse(self.state.exists())
        self.assertFalse((self.home / ".local" / "state").exists())

    def assert_usage_error(self, expected, *args):
        result = self.guarded_cli(*args)
        self.assertIn(expected, result.stderr)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertEqual(result.stdout, b"", result.stderr)
        self.assertIn(b"usage:", result.stderr)
        self.assert_no_state()

    def test_count_from_unrelated_cwd(self):
        for args in (("--list-pets", "--count"), ("--count", "--list-pets")):
            self.assert_count_result(self.cli(str(SCRIPT), *args))
            self.assert_no_state()

    def test_count_is_headless_without_pillow_and_preserves_state(self):
        pids = self.state / "poke-deskbuddy" / "pids"
        pids.mkdir(parents=True)
        marker = pids / "pikachu.fixture.pid"
        contents = b"existing state"
        marker.write_bytes(contents)
        before = list(self.state.rglob("*"))

        self.assert_count_result(self.guarded_cli("--list-pets", "--count"))
        self.assertCountEqual(self.state.rglob("*"), before)
        self.assertEqual(marker.read_bytes(), contents)
        self.assertFalse((self.home / ".local" / "state").exists())

    def test_standalone_count_requires_list_pets(self):
        self.assert_usage_error(REQUIRES_LIST, "--count")

    def test_count_with_check_assets_requires_list_pets(self):
        self.assert_usage_error(REQUIRES_LIST, "--check-assets", "--count")

    def test_count_and_json_are_mutually_exclusive(self):
        for modifiers in (("--count", "--json"), ("--json", "--count")):
            self.assert_usage_error(
                b"--count cannot be combined with --json", "--list-pets", *modifiers
            )
