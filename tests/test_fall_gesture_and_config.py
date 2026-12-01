import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

import main
import pet_animations as animations
import pet_config


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FallGestureConfigTests(unittest.TestCase):
    def test_example_config_file_loads_and_validates(self):
        loaded = pet_config.load_config(PROJECT_ROOT / "config.example.json")
        self.assertEqual(loaded, pet_config.full_default_config())

    def test_optional_fall_and_roaming_keys_validate_and_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "config.json"
            custom = dict(
                pet_config.default_config(),
                fall_enabled=True,
                fall_change_threshold=4,
                fall_window_seconds=3,
                fall_lay_seconds=2,
                idle_timeout_seconds=45,
                active_border_band_cm=4,
                pointer_avoid_enabled=False,
                pointer_avoid_radius=90,
            )
            pet_config.save_config(path, custom)
            loaded = pet_config.load_config(path)
            self.assertEqual(loaded["fall_enabled"], True)
            self.assertEqual(loaded["fall_change_threshold"], 4)
            self.assertIs(type(loaded["fall_change_threshold"]), int)
            self.assertEqual(loaded["fall_window_seconds"], 3.0)
            self.assertIs(type(loaded["fall_window_seconds"]), float)
            self.assertEqual(loaded["fall_lay_seconds"], 2.0)
            self.assertEqual(loaded["idle_timeout_seconds"], 45.0)
            self.assertEqual(loaded["active_border_band_cm"], 4.0)
            self.assertEqual(loaded["pointer_avoid_enabled"], False)
            self.assertEqual(loaded["pointer_avoid_radius"], 90.0)

    def test_invalid_optional_keys_are_rejected(self):
        base = pet_config.default_config()
        invalid_cases = (
            ("fall_enabled", "true"),
            ("fall_enabled", 1),
            ("fall_change_threshold", 0),
            ("fall_change_threshold", -3),
            ("fall_change_threshold", True),
            ("fall_change_threshold", 6.5),
            ("fall_window_seconds", 0),
            ("fall_window_seconds", -5.0),
            ("fall_window_seconds", float("inf")),
            ("fall_lay_seconds", 0),
            ("fall_lay_seconds", False),
            ("idle_timeout_seconds", -10),
            ("active_border_band_cm", 0),
            ("pointer_avoid_enabled", 0),
            ("pointer_avoid_radius", -1),
        )
        for key, bad_val in invalid_cases:
            with self.subTest(key=key, bad_val=bad_val):
                with self.assertRaises(ValueError):
                    pet_config.validate_config(dict(base, **{key: bad_val}))


class FallAndLayGestureTests(unittest.TestCase):
    @staticmethod
    def make_context(x=600.0, y=500.0):
        return animations.MotionContext(
            x=x,
            y=y,
            min_x=0.0,
            min_y=0.0,
            max_x=1792.0,
            max_y=952.0,
            active_border_left_max_x=61.0,
            active_border_top_max_y=61.0,
        )

    def test_triggers_fall_and_lay_after_more_than_6_changes_within_5_seconds(self):
        ctx = self.make_context()
        director = animations.BehaviorDirector("pikachu", ctx)
        # Start moving right, then rapidly reverse direction with mouse avoidance.
        ctx.behavior = "walk"
        ctx.dx, ctx.dy = 4.0, 0.0
        director.step()

        # 6 movement changes within 5 seconds -> still upright!
        for i in range(6):
            # Alternate pointer left and right of pet center so direction reverses every time.
            px = (ctx.x + 64.0) + (30.0 if i % 2 == 0 else -30.0)
            py = ctx.y + 64.0
            director.evade_pointer(px, py, canvas_size=128.0)
            director.step()
            self.assertNotEqual(
                ctx.behavior,
                "fall_and_lay",
                f"should not fall on change #{i + 1} (threshold is > 6)",
            )

        # 7th movement change within 5 seconds -> triggers fall_and_lay!
        px = (ctx.x + 64.0) + 30.0
        director.evade_pointer(px, ctx.y + 64.0, canvas_size=128.0)
        self.assertEqual(ctx.behavior, "fall_and_lay")
        self.assertEqual((ctx.dx, ctx.dy), (0.0, 0.0))

        # Cannot be interrupted by pointer or hover while fallen/laying down.
        self.assertFalse(director.evade_pointer(ctx.x + 64.0, ctx.y + 64.0, canvas_size=128.0))
        self.assertFalse(director.trigger_hover_play())

        # Step through the entire fall -> lay -> get-up cycle.
        seen_tilts = []
        seen_emotes = set()
        seen_frozen_lay = False
        steps = 0
        while ctx.behavior == "fall_and_lay" and steps < 200:
            pose = director.step()
            seen_tilts.append(abs(pose.tilt_deg))
            if pose.emote:
                seen_emotes.add(pose.emote)
            if abs(pose.tilt_deg) >= 85.0 and pose.frame_speed == 0.0:
                seen_frozen_lay = True
            steps += 1

        self.assertGreater(max(seen_tilts), 85.0)
        self.assertTrue(seen_frozen_lay, "expected pet to lay flat with frozen GIF frames")
        self.assertIn("dizzy", seen_emotes)
        self.assertIn("zzz", seen_emotes)
        self.assertNotEqual(ctx.behavior, "fall_and_lay")
        self.assertLess(steps, 120)

    def test_changes_spread_over_more_than_window_do_not_trigger_fall(self):
        ctx = self.make_context()
        cfg = dict(
            pet_config.default_config(),
            fall_change_threshold=3,
            fall_window_seconds=2.0,  # 40 ticks
        )
        director = animations.BehaviorDirector("squirtle", ctx, config=cfg)
        ctx.behavior = "walk"
        ctx.dx, ctx.dy = 4.0, 0.0
        director.step()

        # Perform 6 reversals spaced 25 ticks apart (never > 3 within 40 ticks).
        for i in range(6):
            px = (ctx.x + 64.0) + (30.0 if i % 2 == 0 else -30.0)
            director.evade_pointer(px, ctx.y + 64.0, canvas_size=128.0)
            for _ in range(25):
                director.step()
                self.assertNotEqual(ctx.behavior, "fall_and_lay")

    def test_configurable_threshold_and_disable_flag(self):
        # Custom lower threshold (more than 2 changes -> falls on 3rd change)
        ctx = self.make_context()
        cfg = dict(
            pet_config.default_config(),
            fall_enabled=True,
            fall_change_threshold=2,
            fall_window_seconds=5.0,
            fall_lay_seconds=1.0,
        )
        director = animations.BehaviorDirector("meowth", ctx, config=cfg)
        ctx.behavior = "walk"
        ctx.dx, ctx.dy = 4.0, 0.0
        director.step()
        for i in range(3):
            px = (ctx.x + 64.0) + (30.0 if i % 2 == 0 else -30.0)
            director.evade_pointer(px, ctx.y + 64.0, canvas_size=128.0)
            if i < 2:
                director.step()
                self.assertNotEqual(ctx.behavior, "fall_and_lay")
        self.assertEqual(ctx.behavior, "fall_and_lay")

        # Disabled via fall_enabled=False -> never falls even after 10 rapid changes.
        ctx2 = self.make_context()
        cfg_off = dict(cfg, fall_enabled=False)
        director2 = animations.BehaviorDirector("bulbasaur", ctx2, config=cfg_off)
        ctx2.behavior = "walk"
        ctx2.dx, ctx2.dy = 4.0, 0.0
        director2.step()
        for i in range(10):
            px = (ctx2.x + 64.0) + (30.0 if i % 2 == 0 else -30.0)
            director2.evade_pointer(px, ctx2.y + 64.0, canvas_size=128.0)
            director2.step()
            self.assertNotEqual(ctx2.behavior, "fall_and_lay")

    def test_compositing_fallen_pose_with_dizzy_emote_renders_cleanly(self):
        sprite = Image.new("RGBA", (40, 40), (80, 180, 220, 255))
        pose = animations.Pose(
            view="front",
            facing_right=True,
            offset_x=4.0,
            offset_y=10.0,
            tilt_deg=88.0,
            depth_scale=1.0,
            frame_speed=0.0,
            emote="dizzy",
            emote_progress=0.25,
        )
        canvas = main.composite_pose_image(sprite, pose)
        self.assertEqual(canvas.size, (main.CANVAS_SIZE, main.CANVAS_SIZE))
        # Ensure dizzy stars are drawn in the upper region of the canvas.
        upper_alpha = sum(
            1
            for y in range(15, 45)
            for x in range(35, 95)
            if canvas.getpixel((x, y))[3] > 0
        )
        self.assertGreater(upper_alpha, 10)


if __name__ == "__main__":
    unittest.main()
