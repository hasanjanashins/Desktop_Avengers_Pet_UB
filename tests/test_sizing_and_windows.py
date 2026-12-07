import io
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

from PIL import Image

import activity_monitor
import main
import pet_animations as animations
import pet_config
import win_overlay


ROOT_DIR = Path(__file__).resolve().parents[1]
ASSETS_DIR = ROOT_DIR / "assets"


class CharacterWidgetSizingTests(unittest.TestCase):
    def test_mario_luigi_hulk_bigger_than_standard_avengers_and_johnnybravo_biggest(self):
        standard_avengers = (
            "ironman",
            "captainamerica",
            "thor",
            "spiderman",
            "blackwidow",
            "hawkeye",
            "doctorstrange",
            "blackpanther",
            "scarletwitch",
            "dexter",
        )
        std_sizes = {main.get_widget_dimensions(p) for p in standard_avengers}
        self.assertEqual(std_sizes, {(main.CANVAS_SIZE, main.BASE_SPRITE_SIZE)})

        std_canvas, std_sprite = main.CANVAS_SIZE, main.BASE_SPRITE_SIZE
        for bigger in ("mario", "luigi", "hulk"):
            with self.subTest(character=bigger):
                c_size, s_size = main.get_widget_dimensions(bigger)
                self.assertGreater(c_size, std_canvas)
                self.assertGreater(s_size, std_sprite)

        # Hulk is bigger than Mario/Luigi, and Johnny Bravo remains the biggest widget overall.
        self.assertGreater(
            main.get_widget_dimensions("hulk")[0],
            main.get_widget_dimensions("mario")[0],
        )
        self.assertGreater(
            main.get_widget_dimensions("hulk")[1],
            main.get_widget_dimensions("mario")[1],
        )

        jb_canvas, jb_sprite = main.get_widget_dimensions("johnnybravo")
        for other in main.POKEMON:
            if other == "johnnybravo":
                continue
            other_canvas, other_sprite = main.get_widget_dimensions(other)
            self.assertGreater(jb_canvas, other_canvas, f"johnnybravo canvas should exceed {other}")
            self.assertGreater(jb_sprite, other_sprite, f"johnnybravo sprite should exceed {other}")

    def test_composite_pose_image_scales_to_character_canvas_with_cartoon_emotes(self):
        cases = (
            ("ironman", "repulsor", 0.50),
            ("captainamerica", "shield_throw", 0.52),
            ("thor", "mjolnir_thunder", 0.50),
            ("hulk", "hulk_smash", 0.58),
            ("spiderman", "web_shot", 0.55),
            ("doctorstrange", "eldritch_magic", 0.50),
            ("scarletwitch", "chaos_magic", 0.50),
            ("mario", "brick_mushroom", 0.85),
            ("luigi", "brick_1up", 0.85),
            ("johnnybravo", "heart", 0.45),
        )
        for name, emote, prog in cases:
            with self.subTest(character=name):
                canvas_size, sprite_size = main.get_widget_dimensions(name)
                sprite = main.load_pil_frames(str(ASSETS_DIR / main.POKEMON[name][0]))[0][0]
                pose = animations.Pose(view="front", facing_right=True, emote=emote, emote_progress=prog)
                out = main.composite_pose_image(
                    sprite, pose, target_base=sprite_size, canvas_size=canvas_size
                )
                self.assertEqual(out.size, (canvas_size, canvas_size))
                self.assertEqual(out.mode, "RGBA")


class WindowsCompatibilityTests(unittest.TestCase):
    def test_windows_default_config_path_uses_appdata_or_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            appdata = os.path.join(tmp, "AppData", "Roaming")
            home = os.path.join(tmp, "Home")
            with patch.object(sys, "platform", "win32"):
                with patch.dict(os.environ, {"APPDATA": appdata, "HOME": home}, clear=True):
                    self.assertEqual(
                        pet_config.default_config_path(),
                        os.path.join(appdata, "poke-deskbuddy", "config.json"),
                    )
                with patch.dict(os.environ, {"HOME": home}, clear=True):
                    self.assertEqual(
                        pet_config.default_config_path(),
                        os.path.join(home, "AppData", "Roaming", "poke-deskbuddy", "config.json"),
                    )

    def test_windows_pid_dir_and_stop_running_pets(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(sys, "platform", "win32"), patch.dict(
                os.environ, {"LOCALAPPDATA": tmp}, clear=False
            ):
                pid_dir = main.get_pid_dir()
                self.assertEqual(pid_dir, os.path.join(tmp, "poke-deskbuddy", "pids"))
                os.makedirs(pid_dir, exist_ok=True)
                p1 = os.path.join(pid_dir, "mario.99901.pid")
                p2 = os.path.join(pid_dir, "johnnybravo.99902.pid")
                Path(p1).write_text("99901\n", encoding="utf-8")
                Path(p2).write_text("99902\n", encoding="utf-8")

                with patch.object(main, "_terminate_windows_pid", return_value=True) as term:
                    stopped = main.stop_running_pets("mario")
                self.assertEqual(stopped, 1)
                term.assert_called_once_with(99901)
                self.assertFalse(os.path.exists(p1))
                self.assertTrue(os.path.exists(p2))

    def test_parse_args_strips_windows_cmd_suffix_for_command_inference(self):
        with patch.object(sys, "argv", ["C:\\Users\\demo\\bin\\spawn-jhony-bravo.cmd"]):
            args = main.parse_args()
        self.assertEqual(args.command_pokemon, "johnnybravo")
        self.assertEqual(args.resolved_pokemon, "johnnybravo")

    def test_win32_dispatch_invokes_win_overlay_with_character_dimensions(self):
        fake_win_overlay = ModuleType("win_overlay")
        fake_win_overlay.run_win_pet_window = Mock()
        stdout, stderr = io.StringIO(), io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            stack.enter_context(patch.object(sys, "platform", "win32"))
            stack.enter_context(patch.dict(os.environ, {"APPDATA": tmp, "LOCALAPPDATA": tmp}))
            stack.enter_context(patch.object(sys, "argv", ["main.py", "johnnybravo"]))
            stack.enter_context(patch.dict(sys.modules, {"win_overlay": fake_win_overlay}))
            stack.enter_context(patch.object(main, "register_pid_file"))
            stack.enter_context(redirect_stdout(stdout))
            stack.enter_context(redirect_stderr(stderr))
            rc = main.main()

        self.assertEqual(rc, 0, stderr.getvalue())
        fake_win_overlay.run_win_pet_window.assert_called_once()
        args, kwargs = fake_win_overlay.run_win_pet_window.call_args
        self.assertEqual(args[0], "johnnybravo")
        self.assertEqual(kwargs["canvas_size"], 192)
        self.assertEqual(kwargs["base_sprite_size"], 128)
        self.assertEqual(kwargs["config"], pet_config.default_config())

    def test_premultiplied_bgra_conversion_and_close_badge(self):
        img = Image.new("RGBA", (2, 1), (0, 0, 0, 0))
        img.putpixel((0, 0), (200, 100, 50, 255))
        img.putpixel((1, 0), (200, 100, 50, 128))
        raw = win_overlay.pil_rgba_to_premultiplied_bgra(img, alpha_scale=1.0)
        self.assertEqual(len(raw), 2 * 4)
        # Pixel 0: opaque (B=50, G=100, R=200, A=255)
        self.assertEqual(tuple(raw[0:4]), (50, 100, 200, 255))
        # Pixel 1: half alpha -> premultiplied RGB ~ half
        b1, g1, r1, a1 = raw[4:8]
        self.assertEqual(a1, 128)
        self.assertTrue(24 <= b1 <= 26)
        self.assertTrue(49 <= g1 <= 51)
        self.assertTrue(99 <= r1 <= 101)

        # Scaled alpha (0.5) halves pixel 0's alpha & premultiplied values
        raw_half = win_overlay.pil_rgba_to_premultiplied_bgra(img, alpha_scale=0.5)
        self.assertEqual(raw_half[3], 128)
        self.assertTrue(99 <= raw_half[2] <= 101)

        # Interactive close badge renders cleanly onto a canvas copy
        base = Image.new("RGBA", (154, 154), (0, 0, 0, 0))
        badged = win_overlay.draw_interactive_close_badge(base, 140.0, 14.0, 10.0)
        self.assertEqual(badged.size, (154, 154))
        self.assertGreater(badged.getpixel((140, 14))[3], 200)

    def test_windows_activity_monitor_handles_idle_and_32bit_tick_wraparound(self):
        mon = activity_monitor.UserActivityMonitor.__new__(activity_monitor.UserActivityMonitor)
        mon.idle_threshold_sec = 60.0
        mon._win_user32 = Mock()
        mon._win_kernel32 = Mock()

        def fake_last_input(ptr):
            ptr._obj.dwTime = 0xFFFFF000  # just before 32-bit wrap
            return 1

        mon._win_user32.GetLastInputInfo.side_effect = fake_last_input
        # 0x1000 + 0x0500 = 0x1500 = 5376 ms elapsed across wraparound
        mon._win_kernel32.GetTickCount.return_value = 0x00000500

        with patch.object(activity_monitor.sys, "platform", "win32"):
            idle = mon.get_idle_seconds()
            self.assertIsNotNone(idle)
            self.assertAlmostEqual(idle, 5.376, places=3)
            self.assertTrue(mon.is_user_active())

            # Advance past 60 seconds -> idle / full-screen mode
            mon._win_kernel32.GetTickCount.return_value = 0x00010000  # 69632 ms elapsed
            self.assertFalse(mon.is_user_active())

    def test_windows_installer_files_exist_and_cover_all_command_aliases(self):
        ps1 = ROOT_DIR / "install-windows.ps1"
        bat = ROOT_DIR / "install-windows.bat"
        req = ROOT_DIR / "requirements-windows.txt"
        self.assertTrue(ps1.is_file())
        self.assertTrue(bat.is_file())
        self.assertTrue(req.is_file())

        ps1_text = ps1.read_text(encoding="utf-8")
        for alias in main.COMMAND_POKEMON:
            self.assertIn(f'"{alias}"', ps1_text, f"install-windows.ps1 missing alias {alias}")
        for utility in ("spawn-all", "spwan-all", "stop-pokemon", "stop-all"):
            self.assertIn(utility, ps1_text)


if __name__ == "__main__":
    unittest.main()
