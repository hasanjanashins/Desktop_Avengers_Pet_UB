import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import main


PROJECT = Path(__file__).resolve().parents[1]
GUARDED_ENTRYPOINT = """\
import os
import runpy
import subprocess
import sys
from unittest.mock import patch


class NoDesktopImports:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.partition(".")[0] in {
            "gi", "AppKit", "Foundation", "Quartz", "objc", "PyObjCTools",
            "mac_overlay", "x11_overlay", "Xlib", "tkinter", "pet_animations",
        }:
            raise AssertionError(f"unexpected desktop import: {fullname}")


sys.meta_path.insert(0, NoDesktopImports())
sys.argv = sys.argv[1:]
sys.path.insert(0, os.path.dirname(sys.argv[0]))
with (
    patch.object(subprocess, "Popen", side_effect=AssertionError("unexpected subprocess launch")),
    patch.object(os, "system", side_effect=AssertionError("unexpected shell launch")),
    patch.object(os, "kill", side_effect=AssertionError("unexpected process kill")),
    patch.object(os, "killpg", side_effect=AssertionError("unexpected process group kill")),
):
    runpy.run_path(sys.argv[0], run_name="__main__")
"""


class CheckAssetsJsonTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.cwd = self.temp / "unrelated-cwd"
        self.home = self.temp / "home"
        self.state = self.temp / "state"
        self.cwd.mkdir()
        self.home.mkdir()
        self.env = os.environ.copy()
        for variable in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"):
            self.env.pop(variable, None)
        self.env.update(HOME=str(self.home), XDG_STATE_HOME=str(self.state), LC_ALL="C")
        sprites = [name for pair in main.POKEMON.values() for name in pair]
        self.total = len(sprites + [main.POKEBALL_FILE])

    def cli(self, *args, project=PROJECT, guarded=False):
        command = [sys.executable, "-B"]
        if guarded:
            command.extend(("-I", "-c", GUARDED_ENTRYPOINT))
        return subprocess.run(
            [*command, str(project / "main.py"), *args],
            cwd=self.cwd,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def assert_report(self, result, *, invalid):
        self.assertEqual(result.returncode, int(invalid > 0), result)
        self.assertEqual(result.stderr, "", result)
        self.assertTrue(result.stdout.endswith("\n"), result)
        try:
            report = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            self.fail(f"Invalid JSON: {exc}; {result!r}")
        self.assertIsInstance(report, dict, result)
        counts = {"total": self.total, "valid": self.total - invalid, "invalid": invalid}
        self.assertEqual(set(report), set(counts) | {"errors"}, result)
        for name, expected in counts.items():
            self.assertIs(type(report[name]), int, result)
            self.assertEqual(report[name], expected, result)
        errors = report["errors"]
        self.assertIsInstance(errors, list, result)
        self.assertEqual(len(errors), invalid, result)
        for error in errors:
            self.assertIsInstance(error, dict, result)
            self.assertEqual(set(error), {"asset", "error"}, result)
            self.assertIsInstance(error["error"], str, result)
            self.assertTrue(error["error"].strip(), result)
        return errors

    def assert_state_absent(self, result):
        self.assertFalse(self.state.exists(), result)
        self.assertEqual(list(self.home.iterdir()), [], result)

    def test_success_from_unrelated_cwd(self):
        result = self.cli("--check-assets", "--json")
        self.assert_report(result, invalid=0)
        self.assert_state_absent(result)

    def test_invalid_and_missing_assets_are_reported_in_name_order(self):
        app = self.temp / "app"
        app.mkdir()
        shutil.copyfile(PROJECT / "main.py", app / "main.py")
        assets = shutil.copytree(PROJECT / "assets", app / "assets")
        (assets / "ironman.gif").unlink()
        (assets / "captainamerica_back.gif").write_bytes(b"not an image")

        result = self.cli("--check-assets", "--json", project=app)
        errors = self.assert_report(result, invalid=2)
        self.assertEqual([entry["asset"] for entry in errors], [
            "captainamerica_back.gif", "ironman.gif",
        ], result)
        self.assertRegex(
            errors[0]["error"],
            r"(?i)trailer|corrupt|malformed|truncated|invalid (?:gif|image)|cannot identify image",
            result,
        )
        self.assertRegex(
            errors[1]["error"], r"(?i)\[errno 2\]|ENOENT|no such file or directory|file not found",
            result,
        )
        self.assert_state_absent(result)

    def test_headless_without_desktop_imports_preserves_pid_state(self):
        pids = self.state / "poke-deskbuddy" / "pids"
        pids.mkdir(parents=True)
        marker = pids / "ironman.fixture.pid"
        sentinel = b"not a process ID\n"
        marker.write_bytes(sentinel)
        before = set(self.state.rglob("*"))

        result = self.cli("--json", "--check-assets", guarded=True)
        self.assert_report(result, invalid=0)
        self.assertEqual(set(self.state.rglob("*")), before, result)
        self.assertEqual(marker.read_bytes(), sentinel, result)
        self.assertEqual(list(self.home.iterdir()), [], result)

    def test_json_asset_check_keeps_action_conflicts(self):
        for arg, diagnostic in (
            ("--stop", "--check-assets cannot be combined"),
            ("--all", "--check-assets cannot be combined"),
            ("--list-pets", "--list-pets cannot be combined with a Pokemon name, "
             "--all, --interactive, --stop, or --check-assets"),
        ):
            result = self.cli("--json", "--check-assets", arg, guarded=True)
            self.assertEqual(result.returncode, 2, result)
            self.assertEqual(result.stdout, "", result)
            self.assertIn(diagnostic, result.stderr, result)
            self.assert_state_absent(result)
