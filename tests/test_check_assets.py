import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import main


PROJECT = Path(__file__).resolve().parents[1]


class CheckAssetsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.state = self.temp / "state"
        self.app = self.temp / "app"
        self.cwd = self.temp / "unrelated-cwd"
        self.cwd.mkdir()
        self.env = os.environ.copy()
        for variable in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY"):
            self.env.pop(variable, None)
        self.env["XDG_STATE_HOME"] = str(self.state)

    def copy_app(self):
        self.app.mkdir()
        for filename in ("main.py", "pet_animations.py", "x11_overlay.py"):
            shutil.copyfile(PROJECT / filename, self.app / filename)
        return shutil.copytree(PROJECT / "assets", self.app / "assets")

    def cli(self, *args, project=PROJECT):
        return subprocess.run(
            [sys.executable, "-B", str(project / "main.py"), *args],
            cwd=self.cwd,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def assert_invalid(self, result, *filenames):
        self.assertEqual(result.returncode, 1, result)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertCountEqual(
            [line.split(":", 1)[0] for line in result.stderr.splitlines()],
            filenames,
        )
        self.assertFalse(self.state.exists())

    def test_real_assets_from_unrelated_cwd_without_display_or_state_creation(self):
        expected_total = sum(len(entry) for entry in main.POKEMON.values()) + 1
        result = self.cli("--check-assets")
        self.assertEqual(result.returncode, 0, result)
        self.assertIn(str(expected_total), result.stdout)
        self.assertEqual(result.stderr, "")
        self.assertFalse(self.state.exists())

    def test_every_bundled_asset_is_required_by_filename(self):
        expected_gifs = sum(len(entry) for entry in main.POKEMON.values())
        expected_total = expected_gifs + 1
        assets = self.copy_app()
        filenames = sorted(path.name for path in assets.iterdir())
        self.assertEqual(sum(name.endswith(".gif") for name in filenames), expected_gifs)
        self.assertEqual([name for name in filenames if name.endswith(".png")], ["poke-ball.png"])
        self.assertEqual(len(filenames), expected_total)
        for filename in filenames:
            (assets / filename).unlink()
        self.assert_invalid(self.cli("--check-assets", project=self.app), *filenames)

    def test_corrupt_gif_and_png_are_both_reported(self):
        assets = self.copy_app()
        for name in ("captainamerica_back.gif", "poke-ball.png"):
            (assets / name).write_bytes(b"not an image")
        self.assert_invalid(
            self.cli("--check-assets", project=self.app), "captainamerica_back.gif", "poke-ball.png"
        )

    def test_gif_with_truncated_second_frame_is_invalid(self):
        assets = self.copy_app()
        path = assets / "ironman.gif"
        Image.new("RGB", (16, 16), "red").save(
            path, save_all=True, append_images=[Image.new("RGB", (16, 16), "blue")]
        )
        with Image.open(path) as image:
            image.load()
            image.seek(1)
            data_offset = image.tile[0][2]
        path.write_bytes(path.read_bytes()[:data_offset] + b"\x01\x00\x00;")
        self.assert_invalid(self.cli("--check-assets", project=self.app), path.name)

    def test_malformed_gif_extension_is_reported_without_a_traceback(self):
        assets = self.copy_app()
        path = assets / "captainamerica.gif"
        path.write_bytes(path.read_bytes()[:-1] + b"!\xf9\x01\x01\x00;")
        self.assert_invalid(self.cli("--check-assets", project=self.app), path.name)

    def test_png_with_truncated_end_chunk_is_invalid(self):
        assets = self.copy_app()
        path = assets / "poke-ball.png"
        path.write_bytes(path.read_bytes()[:-4])
        self.assert_invalid(self.cli("--check-assets", project=self.app), path.name)

    def test_valid_image_in_wrong_format_is_invalid(self):
        assets = self.copy_app()
        path = assets / "poke-ball.png"
        shutil.copyfile(assets / "ironman.gif", path)
        self.assert_invalid(self.cli("--check-assets", project=self.app), path.name)

    def test_permission_error_is_reported_and_other_assets_are_checked(self):
        assets = self.copy_app()
        (assets / "poke-ball.png").unlink()
        denied = assets / "ironman.gif"
        real_open = open

        def open_fixture(path, *args, **kwargs):
            if Path(path) == denied:
                raise PermissionError(13, "fixture access denied", path)
            return real_open(path, *args, **kwargs)

        stderr = io.StringIO()
        with (
            patch.object(main, "get_project_dir", return_value=str(self.app)),
            patch.object(main, "open", side_effect=open_fixture, create=True),
            redirect_stderr(stderr),
            redirect_stdout(io.StringIO()) as stdout,
        ):
            result = main.check_assets()
        self.assertEqual(result, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("ironman.gif: [Errno 13]", stderr.getvalue())
        self.assertIn("poke-ball.png:", stderr.getvalue())

    def test_existing_pet_state_is_unchanged(self):
        pids = self.state / "poke-deskbuddy" / "pids"
        pids.mkdir(parents=True)
        marker = pids / "ironman.fixture.pid"
        marker.write_bytes(b"existing state")
        before = list(self.state.rglob("*"))
        result = self.cli("--check-assets")
        self.assertEqual(result.returncode, 0, result)
        self.assertCountEqual(self.state.rglob("*"), before)
        self.assertEqual(marker.read_bytes(), b"existing state")

    def test_launch_and_stop_conflicts_are_usage_errors(self):
        for arg in ("ironman", "--all", "--interactive", "--stop"):
            with self.subTest(arg=arg):
                result = self.cli("--check-assets", arg)
                self.assertEqual(result.returncode, 2, result)
                self.assertIn("--check-assets cannot be combined", result.stderr)
                self.assertFalse(self.state.exists())

    def test_legacy_help_stop_and_invalid_choice(self):
        help_result = self.cli("--help")
        self.assertEqual(help_result.returncode, 0, help_result)
        for flag in ("--all", "--interactive", "--stop", "--check-assets"):
            self.assertIn(flag, help_result.stdout)
        for args, label in ((("--stop",), "all"), (("ironman", "--stop"), "ironman")):
            with self.subTest(args=args):
                result = self.cli(*args)
                self.assertEqual(result.returncode, 0, result)
                self.assertEqual(result.stdout, f"Stopped 0 Poke-DeskBuddy instance(s) ({label}).\n")
                self.assertEqual(result.stderr, "")
        self.assertEqual(self.cli("not-a-pokemon").returncode, 2)
