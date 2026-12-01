import math
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

import pet_animations as animations


class AnimationPrimitivesTests(unittest.TestCase):
    frames = (("front", 35), ("middle", 65), ("end", 20))

    def test_default_timing_matches_legacy_over_uneven_frames(self):
        expected_idx, expected_ms = actual_idx, actual_ms = 1, 17.5
        for tick, pose_speed in ((50, 1.35), (50, 1.0), (180, 0.5), (50, 1.8)) * 4:
            expected_ms += tick * pose_speed
            while expected_ms >= self.frames[expected_idx][1]:
                expected_ms -= self.frames[expected_idx][1]
                expected_idx = (expected_idx + 1) % len(self.frames)
            actual_idx, actual_ms = animations.advance_sprite_frames(
                self.frames, actual_idx, actual_ms, tick, pose_speed, 1.0
            )
            self.assertEqual((actual_idx, actual_ms), (expected_idx, expected_ms))

    def test_user_and_pose_factors_compose_with_wrap(self):
        # Starting 5 ms into the 20 ms final frame, a slow 5 ms addition
        # stays there, and a fast 65 ms addition consumes 15 + 35 + 15 ms.
        for user_speed, expected in ((0.25, (2, 10.0)), (3.25, (1, 15.0))):
            with self.subTest(animation_speed=user_speed):
                self.assertEqual(
                    animations.advance_sprite_frames(self.frames, 2, 5, 40, 0.5, user_speed),
                    expected,
                )

    def test_zero_pose_speed_freezes_and_max_float_is_bounded(self):
        with self.subTest(case="frozen"):
            self.assertEqual(
                animations.advance_sprite_frames(self.frames, 1, 12.5, 50, 0.0, 3.0),
                (1, 12.5),
            )
        with self.subTest(case="max finite float"):
            # Isolate a bad implementation's unbounded loop from unittest.
            script = textwrap.dedent("""
                import math
                import sys
                import pet_animations

                frames = (("a", 35), ("b", 65), ("c", 20))
                idx, elapsed = pet_animations.advance_sprite_frames(
                    frames, 2, 5, 50, 1.35, sys.float_info.max
                )
                if idx not in range(len(frames)):
                    raise AssertionError((idx, elapsed))
                if not (math.isfinite(elapsed) and 0 <= elapsed < frames[idx][1]):
                    raise AssertionError((idx, elapsed))
            """)
            result = subprocess.run(
                [sys.executable, "-B", "-c", script],
                cwd=Path(animations.__file__).resolve().parent,
                capture_output=True,
                text=True,
                timeout=5,
            )
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_movement_scales_displacement_not_base_velocity(self):
        cases = (
            ("default interior", None, (5, 5), (7, 2, 2, -3)),
            ("scaled interior", {"movement_speed": 2.0}, (5, 7), (9, 1, 2, -3)),
            ("default boundary", {}, (9, 2), (10, 0, -2, 3)),
            ("scaled boundary", {"movement_speed": 2.0}, (8, 4), (10, 0, -2, 3)),
            ("scaled exact edge", {"movement_speed": 2.0}, (6, 6), (10, 0, 2, -3)),
        )
        for label, extra, (x, y), expected in cases:
            with self.subTest(case=label):
                ctx = animations.MotionContext(x, y, 0, 0, 10, 10, dx=2, dy=-3, extra=extra)
                animations._advance_position_with_bounce(ctx)
                self.assertEqual((ctx.x, ctx.y, ctx.dx, ctx.dy), expected)

    def test_depth_walk_scales_the_dynamic_curve(self):
        ctx = animations.MotionContext(
            20, 30, 0, 0, 100, 100, dx=-3, dy=-2, tick=2, curve_rate=math.pi / 4,
            extra={"movement_speed": 2.0},
        )
        _, finished = animations.animate_depth_walk(ctx)
        self.assertFalse(finished)
        self.assertAlmostEqual(ctx.dx, 2.2)
        self.assertAlmostEqual(ctx.x, 24.4)
        self.assertEqual((ctx.y, ctx.dy), (26, -2))
