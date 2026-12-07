import math
import os
import random
import signal
import sys
import unittest
from collections import deque
from contextlib import ExitStack
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageSequence

import activity_monitor
import main
import pet_animations as animations
import pet_config


ASSETS_DIR = Path(__file__).resolve().parents[1] / "assets"


class NewPokemonCatalogTests(unittest.TestCase):
    def test_avengers_are_registered_with_commands_personalities_and_transparent_gifs(self):
        for removed in ("pikachu", "bulbasaur", "charmander", "jigglypuff", "psyduck", "snorlax", "meowth", "squirtle"):
            self.assertNotIn(removed, main.POKEMON)
        avengers = (
            "ironman",
            "captainamerica",
            "thor",
            "hulk",
            "spiderman",
            "blackwidow",
            "hawkeye",
            "doctorstrange",
            "blackpanther",
            "scarletwitch",
        )
        for name in avengers:
            with self.subTest(avenger=name):
                self.assertIn(name, main.POKEMON)
                front, back = main.POKEMON[name]
                for fn in (front, back):
                    path = ASSETS_DIR / fn
                    self.assertTrue(path.is_file(), f"missing {fn}")
                    with Image.open(path) as im:
                        self.assertEqual(im.format, "GIF")
                        frames = [f.convert("RGBA") for f in ImageSequence.Iterator(im)]
                    self.assertGreaterEqual(len(frames), 3, f"{fn} should be animated")
                    alpha = frames[0].getchannel("A")
                    has_transparent = any(a < 128 for a in alpha.getdata())
                    self.assertTrue(has_transparent, f"{fn} should have transparent background")
                self.assertEqual(main.COMMAND_POKEMON[f"spawn-{name}"], name)
                self.assertEqual(main.COMMAND_POKEMON[f"spwan-{name}"], name)
                self.assertIn(name, animations.PERSONALITY_WEIGHTS)

    def test_pokemon_signature_powers_trigger_on_mouse_direction_change(self):
        expected_powers = {
            "ironman": "repulsor",
            "captainamerica": "shield_throw",
            "thor": "mjolnir_thunder",
            "hulk": "hulk_smash",
            "spiderman": "web_shot",
            "blackwidow": "widow_bite",
            "hawkeye": "arrow_volley",
            "doctorstrange": "eldritch_magic",
            "blackpanther": "vibranium_slash",
            "scarletwitch": "chaos_magic",
        }
        for name, expected_emote in expected_powers.items():
            with self.subTest(avenger=name):
                ctx = animations.MotionContext(300.0, 300.0, 0.0, 0.0, 1200.0, 800.0)
                with patch.object(animations, "random", random.Random(55)):
                    director = animations.BehaviorDirector(name, ctx)
                    # Autonomous roaming stays on movement/running behaviors.
                    for _ in range(8):
                        self.assertIn(ctx.behavior, animations.MOVEMENT_BEHAVIORS)
                        director.pick_next_behavior()

                    # Mouse nudge triggers signature power move before running in the new direction.
                    canvas_sz, sprite_sz = main.get_widget_dimensions(name)
                    px = (ctx.x + canvas_sz * 0.5) - 35.0
                    py = ctx.y + canvas_sz * 0.5
                    self.assertTrue(director.evade_pointer(px, py, canvas_size=float(canvas_sz)))
                    self.assertEqual(ctx.behavior, "power_move")
                    pose = director.step()
                    self.assertEqual(pose.emote, expected_emote)
                    frames = main.load_pil_frames(str(ASSETS_DIR / main.POKEMON[name][0]))
                    canvas = main.composite_pose_image(
                        frames[0][0], pose, target_base=sprite_sz, canvas_size=canvas_sz
                    )
                    self.assertEqual(canvas.size, (canvas_sz, canvas_sz))

                    # Finishing power_move transitions immediately into running away (evade_pointer).
                    for _ in range(animations.MOUSE_REACTION_TICKS["power_move"] - 1):
                        director.step()
                    self.assertEqual(ctx.behavior, "evade_pointer")
                    self.assertGreater(ctx.dx, 0.0)

    def test_classic_characters_are_registered_with_transparent_animated_gifs(self):
        aliases = {
            "mario": ("spawn-mario", "spwan-mario"),
            "luigi": ("spawn-luigi", "spawn-lugie", "spwan-lugie"),
            "dexter": ("spawn-dexter", "spwan-dexter"),
            "johnnybravo": ("spawn-johnnybravo", "spawn-johnny-bravo", "spawn-jhony-bravo"),
        }
        for name, cmd_list in aliases.items():
            with self.subTest(character=name):
                self.assertIn(name, main.POKEMON)
                self.assertIn(name, animations.PERSONALITY_WEIGHTS)
                front, back = main.POKEMON[name][:2]
                for fn in main.POKEMON[name]:
                    path = ASSETS_DIR / fn
                    self.assertTrue(path.is_file(), f"missing {fn}")
                    with Image.open(path) as im:
                        self.assertEqual(im.format, "GIF")
                        frames = [f.convert("RGBA") for f in ImageSequence.Iterator(im)]
                    self.assertGreaterEqual(len(frames), 3, f"{fn} should be animated")
                    alpha = frames[0].getchannel("A")
                    has_transparent = any(a < 128 for a in alpha.getdata())
                    self.assertTrue(has_transparent, f"{fn} should have transparent background")
                for cmd in cmd_list:
                    self.assertEqual(main.COMMAND_POKEMON[cmd], name)

    def test_mario_luigi_and_johnnybravo_trigger_jump_and_dance_on_mouse_direction_change(self):
        expected_acts = {
            "mario": ("jump", "dance", "brick_mushroom"),
            "luigi": ("jump", "dance", "brick_1up"),
            "johnnybravo": ("dance", "jump", "sparkle"),
        }
        for name, (first_act, second_act, jump_emote) in expected_acts.items():
            with self.subTest(character=name):
                self.assertEqual(len(main.POKEMON[name]), 4)
                self.assertEqual(main.POKEMON[name][2], f"{name}_dance.gif")
                self.assertEqual(main.POKEMON[name][3], f"{name}_jump.gif")

                ctx = animations.MotionContext(300.0, 300.0, 0.0, 0.0, 1200.0, 800.0)
                with patch.object(animations, "random", random.Random(101)):
                    director = animations.BehaviorDirector(name, ctx)
                    # Autonomous roaming stays on running ("sprint").
                    for _ in range(4):
                        self.assertEqual(ctx.behavior, "sprint")
                        director.pick_next_behavior()

                    # First mouse nudge triggers first signature action before running rightward.
                    px = (ctx.x + 64.0) - 35.0
                    py = ctx.y + 64.0
                    self.assertTrue(director.evade_pointer(px, py, canvas_size=128.0))
                    self.assertEqual(ctx.behavior, first_act)
                    expected_first_ticks = (
                        26
                        if (first_act == "jump" and name in ("mario", "luigi"))
                        else animations.MOUSE_REACTION_TICKS[first_act]
                    )
                    self.assertEqual(ctx.total_ticks, expected_first_ticks)
                    poses = [director.step() for _ in range(expected_first_ticks)]
                    self.assertEqual(poses[0].view, first_act)
                    if first_act == "jump":
                        self.assertEqual(poses[0].emote, jump_emote)
                        frames = main.load_pil_frames(str(ASSETS_DIR / main.POKEMON[name][3]))
                        for sample_idx in (2, 10, expected_first_ticks - 2):
                            canvas = main.composite_pose_image(frames[0][0], poses[sample_idx])
                            self.assertEqual(canvas.size, (main.CANVAS_SIZE, main.CANVAS_SIZE))
                    self.assertEqual(ctx.behavior, "evade_pointer")
                    self.assertGreater(ctx.dx, 0.0)

                    # Second mouse nudge from opposite side triggers second signature action before running leftward.
                    px2 = (ctx.x + 64.0) + 35.0
                    self.assertTrue(director.evade_pointer(px2, ctx.y + 64.0, canvas_size=128.0))
                    self.assertEqual(ctx.behavior, second_act)
                    expected_second_ticks = (
                        26
                        if (second_act == "jump" and name in ("mario", "luigi"))
                        else animations.MOUSE_REACTION_TICKS[second_act]
                    )
                    self.assertEqual(ctx.total_ticks, expected_second_ticks)
                    second_pose = director.step()
                    self.assertEqual(second_pose.view, second_act)
                    if second_act == "jump":
                        self.assertEqual(second_pose.emote, jump_emote)
                    for _ in range(expected_second_ticks - 1):
                        director.step()
                    self.assertEqual(ctx.behavior, "evade_pointer")
                    self.assertLess(ctx.dx, 0.0)

    def test_ironman_front_sprite_has_arc_reactor_glow_across_frames(self):
        with Image.open(ASSETS_DIR / "ironman.gif") as im:
            frames = [f.convert("RGBA") for f in ImageSequence.Iterator(im)]
        self.assertGreaterEqual(len(frames), 8)
        for idx, frame in enumerate(frames):
            px = frame.load()
            w, h = frame.size
            cyan_pixels = sum(
                1
                for y in range(h)
                for x in range(w)
                if px[x, y][3] >= 128 and px[x, y][2] > 200 and px[x, y][1] > 180 and px[x, y][0] < 160
            )
            self.assertGreaterEqual(
                cyan_pixels,
                2,
                f"frame {idx} missing Iron Man cyan arc reactor pixels",
            )


class PointerAvoidanceTests(unittest.TestCase):
    @staticmethod
    def make_context(x=600.0, y=500.0, *, left_max_x=61.0, top_max_y=61.0):
        return animations.MotionContext(
            x=x,
            y=y,
            min_x=0.0,
            min_y=0.0,
            max_x=1792.0,
            max_y=952.0,
            active_border_left_max_x=left_max_x,
            active_border_top_max_y=top_max_y,
        )

    def test_moves_away_from_nearby_pointer_in_full_screen_mode(self):
        ctx = self.make_context(x=600.0, y=500.0)
        director = animations.BehaviorDirector("spiderman", ctx)
        # Place pointer to the upper-left of pet center (664, 564).
        px, py = 620.0, 520.0
        before_dist = math.hypot((ctx.x + 64.0) - px, (ctx.y + 64.0) - py)

        self.assertTrue(director.evade_pointer(px, py, canvas_size=128.0))
        self.assertEqual(ctx.behavior, "power_move")
        for _ in range(animations.MOUSE_REACTION_TICKS["power_move"]):
            director.step()
        self.assertEqual(ctx.behavior, "evade_pointer")
        for _ in range(10):
            director.step()

        after_dist = math.hypot((ctx.x + 64.0) - px, (ctx.y + 64.0) - py)
        self.assertGreater(after_dist, before_dist + 40.0)

    def test_ignores_far_pointer(self):
        ctx = self.make_context(x=600.0, y=500.0)
        director = animations.BehaviorDirector("ironman", ctx)
        before_behavior = ctx.behavior
        self.assertFalse(director.evade_pointer(100.0, 100.0, canvas_size=128.0))
        self.assertEqual(ctx.behavior, before_behavior)

    def test_evade_in_active_top_band_stays_strictly_inside_5cm_border(self):
        ctx = self.make_context(x=500.0, y=30.0, left_max_x=61.0, top_max_y=61.0)
        director = animations.BehaviorDirector("thor", ctx)
        director.set_user_active(True)
        self.assertTrue(ctx.active_border_constrained)

        # Pointer approaches from just below-left of pet center (564, 94) -> must flee right along top band!
        px, py = 520.0, 120.0
        before_dist = math.hypot((ctx.x + 64.0) - px, (ctx.y + 64.0) - py)
        self.assertTrue(director.evade_pointer(px, py, canvas_size=128.0))

        for _ in range(40):
            director.step()
            self.assertTrue(
                animations.is_in_active_border(ctx.x, ctx.y, 61.0, 61.0),
                f"escaped 5cm active border to ({ctx.x}, {ctx.y})",
            )

        after_dist = math.hypot((ctx.x + 64.0) - px, (ctx.y + 64.0) - py)
        self.assertGreater(after_dist, before_dist + 40.0)

    def test_evade_in_active_left_band_stays_strictly_inside_5cm_border(self):
        ctx = self.make_context(x=25.0, y=420.0, left_max_x=61.0, top_max_y=61.0)
        director = animations.BehaviorDirector("blackpanther", ctx)
        director.set_user_active(True)

        # Pointer approaches from right-above pet center (89, 484) -> must flee downward along left band!
        px, py = 120.0, 440.0
        before_y = ctx.y
        self.assertTrue(director.evade_pointer(px, py, canvas_size=128.0))

        for _ in range(animations.MOUSE_REACTION_TICKS["power_move"] + 25):
            director.step()
            self.assertTrue(
                animations.is_in_active_border(ctx.x, ctx.y, 61.0, 61.0),
                f"escaped 5cm active border to ({ctx.x}, {ctx.y})",
            )
        self.assertGreater(ctx.y, before_y + 50.0)

    def test_evade_in_top_left_corner_chooses_arm_away_from_pointer(self):
        ctx = self.make_context(x=20.0, y=20.0, left_max_x=61.0, top_max_y=61.0)
        director = animations.BehaviorDirector("dexter", ctx)
        director.set_user_active(True)

        # Pointer on the top band to the right of corner -> pet escapes down the left band after reaction.
        self.assertTrue(director.evade_pointer(150.0, 60.0, canvas_size=128.0))
        self.assertIsNotNone(director._pending_evade)
        self.assertGreater(director._pending_evade[1], 0.0)
        self.assertAlmostEqual(director._pending_evade[0], 0.0)

        # Pointer on the left band below corner -> pet escapes right along the top band after reaction.
        ctx.x, ctx.y = 20.0, 20.0
        self.assertTrue(director.evade_pointer(60.0, 150.0, canvas_size=128.0))
        self.assertGreater(director._pending_evade[0], 0.0)
        self.assertAlmostEqual(director._pending_evade[1], 0.0)

    def test_respects_roaming_disabled_reduced_motion_and_interaction_disabled(self):
        for flag in ("roaming_enabled", "interaction_enabled"):
            with self.subTest(disabled_flag=flag):
                ctx = self.make_context(x=500.0, y=400.0)
                cfg = dict(pet_config.default_config(), **{flag: False})
                director = animations.BehaviorDirector("captainamerica", ctx, config=cfg)
                self.assertFalse(director.evade_pointer(564.0, 464.0, canvas_size=128.0))

        ctx = self.make_context(x=500.0, y=400.0)
        cfg = dict(pet_config.default_config(), reduced_motion=True)
        director = animations.BehaviorDirector("captainamerica", ctx, config=cfg)
        self.assertFalse(director.evade_pointer(564.0, 464.0, canvas_size=128.0))

    def test_does_not_interrupt_retreat_to_border(self):
        ctx = self.make_context(x=700.0, y=500.0, left_max_x=61.0, top_max_y=61.0)
        with patch.object(animations, "random", random.Random(3)):
            director = animations.BehaviorDirector("hawkeye", ctx)
            director.set_user_active(True)
            self.assertEqual(ctx.behavior, "retreat_to_border")
            self.assertFalse(director.evade_pointer(764.0, 564.0, canvas_size=128.0))
            self.assertEqual(ctx.behavior, "retreat_to_border")


class WaylandAndHiDPIDodgeTests(unittest.TestCase):
    def test_wayland_motion_sensor_dodges_and_hands_off_click_through(self):
        gtk, gdk, glib = Mock(), Mock(), Mock()
        gdk.Display.get_default.return_value = None
        gdk.EventMask = SimpleNamespace(
            BUTTON_PRESS_MASK=1,
            ENTER_NOTIFY_MASK=2,
            LEAVE_NOTIFY_MASK=4,
            POINTER_MOTION_MASK=8,
        )
        window = gtk.Window.return_value
        gdk_win = Mock()
        window.get_window.return_value = gdk_win
        screen = window.get_screen.return_value
        screen.get_width.return_value = 1536
        screen.get_height.return_value = 864
        connected = {}

        def record_connect(sig, cb):
            connected[sig] = cb

        window.connect.side_effect = record_connect

        callbacks = deque()

        def timeout_add(interval, callback):
            callbacks.append((interval, callback))
            return len(callbacks)

        def drive_gtk():
            active_ticks = 0
            fired_motion = False
            for _ in range(260):
                if not callbacks or active_ticks >= 42:
                    break
                interval, callback = callbacks.popleft()
                if interval == 120:
                    continue
                repeat = callback()
                if interval == 50:
                    active_ticks += 1
                    if active_ticks == 2 and not fired_motion:
                        fired_motion = True
                        self.assertIn("motion-notify-event", connected)
                        # Simulate Wayland mouse motion entering the pet at (60, 60)
                        connected["motion-notify-event"](
                            window, SimpleNamespace(x_root=60.0, y_root=60.0)
                        )
                if repeat:
                    callbacks.append((interval, callback))

        glib.timeout_add.side_effect = timeout_add
        gtk.main.side_effect = drive_gtk

        gi = ModuleType("gi")
        gi.require_version = Mock()
        gi.repository = ModuleType("gi.repository")
        gi.repository.Gtk, gi.repository.Gdk = gtk, gdk
        gi.repository.GLib, gi.repository.GdkPixbuf = glib, Mock()

        x11 = ModuleType("x11_overlay")
        x11.PointerTracker = Mock()
        # Simulate frozen XWayland pointer far away while fractional scaling is 1.25x (1920x1080 -> 1536x864)
        x11.PointerTracker.return_value.get_position.return_value = (1500, 900)
        x11.PointerTracker.return_value.get_screen_size.return_value = (1920, 1080)
        x11.apply_overlay_hints = Mock(return_value=True)

        monitor_instance = Mock()
        monitor_instance.is_user_active.return_value = False
        frames = ((object(), 70), (object(), 90))
        captured_ctx = []

        real_director_cls = animations.BehaviorDirector

        def make_director(pokemon, ctx, **kwargs):
            captured_ctx.append(ctx)
            return real_director_cls(pokemon, ctx, **kwargs)

        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {
                "gi": gi, "gi.repository": gi.repository, "x11_overlay": x11,
            }))
            stack.enter_context(patch.dict(os.environ, {
                "DISPLAY": ":0",
                "WAYLAND_DISPLAY": "wayland-0",
                "XDG_SESSION_TYPE": "wayland",
            }))
            stack.enter_context(patch.object(signal, "signal"))
            stack.enter_context(patch.object(activity_monitor, "UserActivityMonitor", return_value=monitor_instance))
            stack.enter_context(patch.object(animations, "BehaviorDirector", side_effect=make_director))
            stack.enter_context(patch.object(main, "random", SimpleNamespace(uniform=lambda lo, hi: lo)))
            stack.enter_context(patch.object(main, "get_xrandr_desktop_size", Mock(return_value=(0, 0, 1536, 864))))
            stack.enter_context(patch.object(main, "load_pil_frames", Mock(return_value=frames)))
            stack.enter_context(patch.object(main, "composite_pose_image", Mock()))
            stack.enter_context(patch.object(main, "pil_to_pixbuf", Mock()))
            main.run_pet_window("spiderman")

        # Must connect motion-notify-event without connecting interactive click/enter/leave handlers
        self.assertIn("motion-notify-event", connected)
        self.assertNotIn("button-press-event", connected)
        self.assertNotIn("enter-notify-event", connected)
        self.assertNotIn("leave-notify-event", connected)

        # Must have switched to temporary click_through=True on motion and restored sensor afterwards
        click_through_calls = [c.kwargs.get("click_through") for c in x11.apply_overlay_hints.call_args_list]
        self.assertIn(False, click_through_calls)
        self.assertIn(True, click_through_calls)
        self.assertEqual(click_through_calls[-1], False)

        # Pet must have dodged away from (60, 60)
        ctx = captured_ctx[0]
        self.assertGreater(math.hypot((ctx.x + 64.0) - 60.0, (ctx.y + 64.0) - 60.0), 40.0)


if __name__ == "__main__":
    unittest.main()
