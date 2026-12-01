import copy
import random
import unittest
from unittest.mock import patch

import pet_animations as animations
import pet_config


class BehaviorDirectorConfigTests(unittest.TestCase):
    @staticmethod
    def context(**state):
        return animations.MotionContext(50, 50, 0, 0, 100, 100, **state)

    @staticmethod
    def settings(**values):
        return dict(pet_config.default_config(), **values)

    def test_implicit_and_explicit_defaults_have_identical_sequences(self):
        def sequence(**kwargs):
            ctx = self.context()
            with patch.object(animations, "random", random.Random(613)):
                director = animations.BehaviorDirector("pikachu", ctx, **kwargs)
                selected = [ctx.behavior]
                for _ in range(24):
                    director.pick_next_behavior()
                    selected.append(ctx.behavior)
            return selected

        self.assertEqual(sequence(), sequence(config=pet_config.default_config()))

    def test_movement_setting_survives_each_behavior_configuration_and_scales_walk(self):
        ctx = self.context()
        with patch.object(animations, "random", random.Random(37)):
            director = animations.BehaviorDirector(
                "pikachu", ctx, config=self.settings(movement_speed=2.0)
            )
            for behavior in animations.MOVEMENT_BEHAVIORS + animations.PLAYFUL_BEHAVIORS:
                with self.subTest(behavior=behavior):
                    director._configure_behavior(behavior)
                    self.assertEqual(ctx.extra.get("movement_speed"), 2.0)

            director._configure_behavior("walk")
            x, y, dx, dy = ctx.x, ctx.y, ctx.dx, ctx.dy
            self.assertGreater(abs(dx) + abs(dy), 0)
            director.step()
            self.assertAlmostEqual(ctx.x, x + 2.0 * dx)
            self.assertAlmostEqual(ctx.y, y + 2.0 * dy)
            self.assertEqual((ctx.dx, ctx.dy), (dx, dy))

    def test_roaming_off_allows_varied_stationary_behaviors_and_hover(self):
        ctx = self.context()
        with patch.object(animations, "random", random.Random(721)):
            director = animations.BehaviorDirector(
                "pikachu", ctx, config=self.settings(roaming_enabled=False)
            )
            selected = [ctx.behavior]
            # Force the legacy anti-repetition branch that normally requires movement.
            director._configure_behavior("cozy_nap")
            director._configure_behavior("look_around")
            for _ in range(24):
                director.pick_next_behavior()
                selected.append(ctx.behavior)
            self.assertLessEqual(set(selected), set(animations.PLAYFUL_BEHAVIORS))
            self.assertGreater(len(set(selected)), 1)
            director._configure_behavior("look_around")
            self.assertTrue(director.trigger_hover_play())
            self.assertIn(ctx.behavior, animations.HOVER_REACTIONS)

    def test_reduced_motion_is_static_without_scheduling_or_hover(self):
        ctx = self.context(view="back", dx=2, dy=-3)
        with patch.object(animations, "random", random.Random(12)):
            director = animations.BehaviorDirector(
                "pikachu", ctx, config=self.settings(
                    reduced_motion=True, roaming_enabled=True, interaction_enabled=True
                ),
            )
            ctx.behavior, ctx.view, ctx.dx, ctx.dy = "walk", "back", 2, -3
            ctx.tick = ctx.total_ticks - 1
            with patch.object(director, "pick_next_behavior", wraps=director.pick_next_behavior) as pick:
                self.assertFalse(director.trigger_hover_play())
                for _ in range(3):
                    pose = director.step()
                    self.assertEqual(pose.view, "front")
                    self.assertIsNone(pose.emote)
                    self.assertEqual(
                        (pose.tilt_deg, pose.offset_x, pose.offset_y, pose.frame_speed),
                        (0, 0, 0, 0),
                    )
                    self.assertEqual((pose.scale_x, pose.scale_y), (1, 1))
                    self.assertEqual((ctx.x, ctx.y), (50, 50))
                pick.assert_not_called()

    def test_interaction_off_rejects_hover_without_mutation(self):
        ctx = self.context()
        with patch.object(animations, "random", random.Random(52)):
            director = animations.BehaviorDirector(
                "pikachu", ctx, config=self.settings(interaction_enabled=False)
            )
            director._configure_behavior("look_around")
            before = copy.deepcopy(ctx)
            scheduler = (director.last_behavior, director.last_category,
                         director.consecutive_category, director.hover_cooldown_ticks)
            self.assertFalse(director.trigger_hover_play())
            self.assertEqual(ctx, before)
            self.assertEqual(
                (director.last_behavior, director.last_category,
                 director.consecutive_category, director.hover_cooldown_ticks),
                scheduler,
            )

    def test_default_interaction_triggers_hover_when_allowed(self):
        ctx = self.context()
        with patch.object(animations, "random", random.Random(20)):
            director = animations.BehaviorDirector("pikachu", ctx)
            director._configure_behavior("look_around")
            self.assertTrue(director.trigger_hover_play())
            self.assertIn(ctx.behavior, animations.HOVER_REACTIONS)
