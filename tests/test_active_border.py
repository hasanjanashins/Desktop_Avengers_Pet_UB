import os
import random
import signal
import sys
import unittest
from collections import deque
from contextlib import ExitStack
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import activity_monitor
import mac_overlay
import main
import pet_animations as animations
import pet_config


class PhysicalBandMathTests(unittest.TestCase):
    def test_default_dpi_converts_5cm_accurately(self):
        px = activity_monitor.cm_to_pixels(5.0)
        self.assertAlmostEqual(px, 5.0 * (96.0 / 2.54), places=4)

    def test_physical_monitor_mm_overrides_default_dpi_when_sane(self):
        # 14" 1920x1080 laptop (~309mm x 174mm) -> 5cm is 50/309 of width.
        px = activity_monitor.cm_to_pixels(5.0, pixel_span=1920, mm_span=309)
        self.assertAlmostEqual(px, 1920.0 * (50.0 / 309.0), places=4)

    def test_invalid_or_absurd_mm_falls_back_to_default_dpi(self):
        fallback = activity_monitor.cm_to_pixels(5.0)
        for bad_mm in (None, 0, -100, 10, 50000, float("nan"), True):
            with self.subTest(bad_mm=bad_mm):
                self.assertAlmostEqual(
                    activity_monitor.cm_to_pixels(5.0, pixel_span=1920, mm_span=bad_mm),
                    fallback,
                    places=4,
                )

    def test_compute_active_border_limits_handles_offsets_and_small_bands(self):
        left_max_x, top_max_y = activity_monitor.compute_active_border_limits(
            min_x=100.0,
            min_y=40.0,
            max_x=1800.0,
            max_y=1000.0,
            canvas_size=128.0,
            band_cm=5.0,
            monitor_width_px=1920.0,
            monitor_height_px=1080.0,
            monitor_width_mm=527.0,
            monitor_height_mm=296.0,
        )
        expected_band_x = 1920.0 * (50.0 / 527.0)
        expected_band_y = 1080.0 * (50.0 / 296.0)
        self.assertAlmostEqual(left_max_x, 100.0 + expected_band_x - 128.0, places=4)
        self.assertAlmostEqual(top_max_y, 40.0 + expected_band_y - 128.0, places=4)

        # If band is narrower than canvas_size, limits clamp cleanly to min_x/min_y.
        clamped_x, clamped_y = activity_monitor.compute_active_border_limits(
            min_x=50.0,
            min_y=20.0,
            max_x=800.0,
            max_y=600.0,
            canvas_size=128.0,
            band_cm=1.0,
        )
        self.assertEqual((clamped_x, clamped_y), (50.0, 20.0))


class UserActivityMonitorTests(unittest.TestCase):
    def test_idle_threshold_requires_more_than_one_minute_to_be_idle(self):
        monitor = object.__new__(activity_monitor.UserActivityMonitor)
        monitor.idle_threshold_sec = activity_monitor.IDLE_THRESHOLD_SEC

        for active_sec in (0.0, 0.5, 30.0, 59.9, 60.0):
            with patch.object(monitor, "get_idle_seconds", return_value=active_sec):
                self.assertTrue(monitor.is_user_active(), f"expected active at {active_sec}s")

        for idle_sec in (60.01, 61.0, 300.0):
            with patch.object(monitor, "get_idle_seconds", return_value=idle_sec):
                self.assertFalse(monitor.is_user_active(), f"expected idle at {idle_sec}s")

        with patch.object(monitor, "get_idle_seconds", return_value=None):
            self.assertFalse(monitor.is_user_active())

    def test_linux_prefers_mutter_over_xwayland_and_falls_back_to_x11(self):
        monitor = object.__new__(activity_monitor.UserActivityMonitor)
        monitor.idle_threshold_sec = 60.0
        # Under GNOME Wayland, XWayland libXss can report 0.0 while Mutter tracks real idle.
        with (
            patch.object(activity_monitor.sys, "platform", "linux"),
            patch.object(monitor, "_query_mutter_idle_seconds", return_value=75.0),
            patch.object(monitor, "_query_x11_idle_seconds", return_value=0.0),
        ):
            self.assertEqual(monitor.get_idle_seconds(), 75.0)
            self.assertFalse(monitor.is_user_active())

        with (
            patch.object(activity_monitor.sys, "platform", "linux"),
            patch.object(monitor, "_query_mutter_idle_seconds", return_value=4.0),
            patch.object(monitor, "_query_x11_idle_seconds", return_value=120.0),
        ):
            self.assertEqual(monitor.get_idle_seconds(), 4.0)
            self.assertTrue(monitor.is_user_active())

        # On non-GNOME X11 desktops where Mutter is absent, fall back to libXss.
        with (
            patch.object(activity_monitor.sys, "platform", "linux"),
            patch.object(monitor, "_query_mutter_idle_seconds", return_value=None),
            patch.object(monitor, "_query_x11_idle_seconds", return_value=80.0),
        ):
            self.assertEqual(monitor.get_idle_seconds(), 80.0)
            self.assertFalse(monitor.is_user_active())


class ActiveBorderBehaviorTests(unittest.TestCase):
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

    def test_active_user_retreats_smoothly_to_top_border_when_closer(self):
        ctx = self.make_context(x=900.0, y=260.0)
        with patch.object(animations, "random", random.Random(42)):
            director = animations.BehaviorDirector("pikachu", ctx)
            director.set_user_active(True)
            self.assertEqual(ctx.behavior, "retreat_to_border")
            # Hover reactions must not interrupt retreating out of the workspace.
            self.assertFalse(director.trigger_hover_play())

            prev_y = ctx.y
            steps = 0
            while ctx.behavior == "retreat_to_border" and steps < 200:
                pose = director.step()
                self.assertEqual(pose.view, "back")
                self.assertLessEqual(ctx.y, prev_y)
                prev_y = ctx.y
                steps += 1

            self.assertGreater(steps, 1)
            self.assertLess(steps, 200)
            self.assertLessEqual(ctx.y, ctx.active_border_top_max_y + 1e-6)
            self.assertTrue(ctx.active_border_constrained)

    def test_active_user_retreats_smoothly_to_left_border_when_closer(self):
        ctx = self.make_context(x=240.0, y=720.0)
        with patch.object(animations, "random", random.Random(99)):
            director = animations.BehaviorDirector("psyduck", ctx)
            director.set_user_active(True)
            self.assertEqual(ctx.behavior, "retreat_to_border")

            prev_x = ctx.x
            steps = 0
            while ctx.behavior == "retreat_to_border" and steps < 200:
                pose = director.step()
                self.assertFalse(pose.facing_right)
                self.assertLessEqual(ctx.x, prev_x)
                prev_x = ctx.x
                steps += 1

            self.assertGreater(steps, 1)
            self.assertLess(steps, 200)
            self.assertLessEqual(ctx.x, ctx.active_border_left_max_x + 1e-6)
            self.assertTrue(ctx.active_border_constrained)

    def test_active_movement_stays_strictly_inside_top_and_left_5cm_band(self):
        ctx = self.make_context(x=30.0, y=30.0, left_max_x=61.0, top_max_y=61.0)
        with patch.object(animations, "random", random.Random(1234)):
            director = animations.BehaviorDirector("charmander", ctx)
            director.set_user_active(True)

            visited_top_only = False
            visited_left_only = False
            behaviors_seen = set()
            for _ in range(2000):
                director.step()
                behaviors_seen.add(ctx.behavior)
                self.assertTrue(
                    animations.is_in_active_border(ctx.x, ctx.y, 61.0, 61.0),
                    f"escaped 5cm border at ({ctx.x}, {ctx.y}) during {ctx.behavior}",
                )
                self.assertGreaterEqual(ctx.x, ctx.min_x)
                self.assertLessEqual(ctx.x, ctx.max_x)
                self.assertGreaterEqual(ctx.y, ctx.min_y)
                self.assertLessEqual(ctx.y, ctx.max_y)
                if ctx.x > 100.0 and ctx.y <= 61.0 + 1e-6:
                    visited_top_only = True
                if ctx.y > 100.0 and ctx.x <= 61.0 + 1e-6:
                    visited_left_only = True

            self.assertTrue(visited_top_only, "expected pet to patrol along top 5cm band")
            self.assertTrue(visited_left_only, "expected pet to patrol along left 5cm band")
            self.assertTrue(behaviors_seen.intersection(animations.MOVEMENT_BEHAVIORS))

    def test_idle_restores_full_screen_roaming(self):
        ctx = self.make_context(x=30.0, y=30.0, left_max_x=61.0, top_max_y=61.0)
        with patch.object(animations, "random", random.Random(7)):
            director = animations.BehaviorDirector("pikachu", ctx)
            director.set_user_active(True)
            self.assertTrue(ctx.active_border_constrained)

            # Transitioning to idle must immediately steer out of the 5cm border into the full screen.
            director.set_user_active(False)
            self.assertFalse(ctx.active_border_constrained)
            self.assertIn(ctx.behavior, ("walk", "sprint"))
            self.assertGreater(ctx.dx, 0.0)
            self.assertGreater(ctx.dy, 0.0)

            exited_border_quickly = False
            max_x_seen = ctx.x
            max_y_seen = ctx.y
            for tick in range(1000):
                director.step()
                max_x_seen = max(max_x_seen, ctx.x)
                max_y_seen = max(max_y_seen, ctx.y)
                if tick < 120 and not animations.is_in_active_border(ctx.x, ctx.y, 61.0, 61.0):
                    exited_border_quickly = True
            self.assertTrue(exited_border_quickly, "expected pet to leave 5cm border right after going idle")
            self.assertGreater(max_x_seen, 300.0)
            self.assertGreater(max_y_seen, 250.0)

    def test_dragged_outside_border_while_active_returns_to_border(self):
        ctx = self.make_context(x=30.0, y=30.0, left_max_x=61.0, top_max_y=61.0)
        with patch.object(animations, "random", random.Random(15)):
            director = animations.BehaviorDirector("bulbasaur", ctx)
            director.set_user_active(True)
            # Simulate user dragging pet to center in interactive mode.
            ctx.x, ctx.y = 500.0, 400.0
            director.step()
            self.assertEqual(ctx.behavior, "retreat_to_border")

    def test_reduced_motion_remains_static_when_active(self):
        ctx = self.make_context(x=500.0, y=400.0)
        cfg = dict(pet_config.default_config(), reduced_motion=True)
        director = animations.BehaviorDirector("snorlax", ctx, config=cfg)
        director.set_user_active(True)
        pose = director.step()
        self.assertEqual((ctx.x, ctx.y), (500.0, 400.0))
        self.assertEqual(pose.frame_speed, 0.0)


class OverlayActivityIntegrationTests(unittest.TestCase):
    def test_linux_overlay_spawns_in_border_when_active_and_transitions_on_idle(self):
        gtk, gdk, glib = Mock(), Mock(), Mock()
        gdk.Display.get_default.return_value = None
        window = gtk.Window.return_value
        window.get_window.return_value = None
        callbacks = deque()

        def timeout_add(interval, callback):
            callbacks.append((interval, callback))
            return len(callbacks)

        def drive_gtk():
            active_ticks = 0
            for _ in range(120):
                if not callbacks or active_ticks >= 10:
                    break
                interval, callback = callbacks.popleft()
                if interval == 120:
                    continue
                repeat = callback()
                if interval == 50:
                    active_ticks += 1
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
        x11.PointerTracker.return_value.get_position.return_value = (10, 10)
        x11.apply_overlay_hints = Mock()

        monitor_instance = Mock()
        # Start active, then become idle on tick 5, then active again on tick 10.
        monitor_instance.is_user_active.side_effect = [True, False, True]

        captured_ctx = []
        captured_directors = []

        def make_director(pokemon, ctx, **kwargs):
            captured_ctx.append(ctx)
            d = Mock()
            d.step.return_value = animations.Pose(view="front", frame_speed=1.0)
            captured_directors.append(d)
            return d

        director_factory = Mock(side_effect=make_director)
        frames = ((object(), 70), (object(), 90))

        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {
                "gi": gi, "gi.repository": gi.repository, "x11_overlay": x11,
            }))
            stack.enter_context(patch.dict(os.environ, {"DISPLAY": ""}))
            stack.enter_context(patch.object(signal, "signal"))
            stack.enter_context(patch.object(activity_monitor, "UserActivityMonitor", return_value=monitor_instance))
            stack.enter_context(patch.object(animations, "BehaviorDirector", director_factory))
            stack.enter_context(patch.object(main, "get_xrandr_desktop_size", Mock(return_value=(0, 0, 1920, 1080))))
            stack.enter_context(patch.object(main, "load_pil_frames", Mock(return_value=frames)))
            stack.enter_context(patch.object(main, "composite_pose_image", Mock()))
            stack.enter_context(patch.object(main, "pil_to_pixbuf", Mock()))
            border_cfg = dict(pet_config.default_config(), active_border_enabled=True)
            main.run_pet_window("pikachu", config=border_cfg)

        self.assertEqual(len(captured_ctx), 1)
        ctx = captured_ctx[0]
        self.assertTrue(
            animations.is_in_active_border(
                ctx.x, ctx.y, ctx.active_border_left_max_x, ctx.active_border_top_max_y
            )
        )
        director = captured_directors[0]
        calls = [c.args for c in director.set_user_active.call_args_list]
        self.assertEqual(calls, [(True,), (False,), (True,)])
        monitor_instance.close.assert_called_once()

    def test_default_config_unrestricts_movement_to_whole_screen(self):
        gtk, gdk, glib = Mock(), Mock(), Mock()
        gdk.Display.get_default.return_value = None
        window = gtk.Window.return_value
        window.get_window.return_value = None
        callbacks = deque()

        def timeout_add(interval, callback):
            callbacks.append((interval, callback))
            return len(callbacks)

        def drive_gtk():
            active_ticks = 0
            for _ in range(120):
                if not callbacks or active_ticks >= 10:
                    break
                interval, callback = callbacks.popleft()
                if interval == 120:
                    continue
                repeat = callback()
                if interval == 50:
                    active_ticks += 1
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
        x11.PointerTracker.return_value.get_position.return_value = (10, 10)
        x11.apply_overlay_hints = Mock()

        monitor_cls = Mock()
        captured_ctx = []
        captured_directors = []

        def make_director(pokemon, ctx, **kwargs):
            captured_ctx.append(ctx)
            d = Mock()
            d.step.return_value = animations.Pose(view="front", frame_speed=1.0)
            captured_directors.append(d)
            return d

        frames = ((object(), 70), (object(), 90))
        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {
                "gi": gi, "gi.repository": gi.repository, "x11_overlay": x11,
            }))
            stack.enter_context(patch.dict(os.environ, {"DISPLAY": ""}))
            stack.enter_context(patch.object(signal, "signal"))
            stack.enter_context(patch.object(activity_monitor, "UserActivityMonitor", monitor_cls))
            stack.enter_context(patch.object(animations, "BehaviorDirector", Mock(side_effect=make_director)))
            stack.enter_context(patch.object(main, "get_xrandr_desktop_size", Mock(return_value=(0, 0, 1920, 1080))))
            stack.enter_context(patch.object(main, "load_pil_frames", Mock(return_value=frames)))
            stack.enter_context(patch.object(main, "composite_pose_image", Mock()))
            stack.enter_context(patch.object(main, "pil_to_pixbuf", Mock()))
            main.run_pet_window("pikachu")

        self.assertEqual(len(captured_ctx), 1)
        ctx = captured_ctx[0]
        self.assertIsNone(ctx.active_border_left_max_x)
        self.assertIsNone(ctx.active_border_top_max_y)
        self.assertFalse(ctx.active_border_constrained)
        captured_directors[0].set_user_active.assert_not_called()
        monitor_cls.assert_not_called()

    def test_macos_overlay_propagates_activity_transitions_and_closes_monitor(self):
        appkit, foundation, objc = map(ModuleType, ("AppKit", "Foundation", "objc"))

        class FakeNSObject:
            @classmethod
            def alloc(cls):
                return cls()

            def init(self):
                return self

        class FakeNSView(FakeNSObject):
            def initWithFrame_(self, rect):
                self.rect = rect
                self.setNeedsDisplay_ = Mock()
                self.addTrackingArea_ = Mock()
                return self

            def bounds(self):
                return self.rect

        appkit.NSView = FakeNSView
        for name in ("NSApplication", "NSScreen", "NSPanel", "NSColor", "NSTrackingArea", "NSEvent"):
            setattr(appkit, name, Mock())
        for i, name in enumerate((
            "NSApplicationActivationPolicyAccessory", "NSWindowStyleMaskBorderless",
            "NSWindowStyleMaskNonactivatingPanel", "NSBackingStoreBuffered",
            "NSFloatingWindowLevel", "NSWindowCollectionBehaviorCanJoinAllSpaces",
            "NSWindowCollectionBehaviorStationary", "NSWindowCollectionBehaviorFullScreenAuxiliary",
            "NSTrackingMouseEnteredAndExited", "NSTrackingActiveAlways", "NSTrackingInVisibleRect",
        )):
            setattr(appkit, name, 1 << i)
        appkit.NSScreen.mainScreen.return_value = None
        appkit.NSEvent.mouseLocation.return_value = SimpleNamespace(x=10, y=800)
        app = appkit.NSApplication.sharedApplication.return_value
        foundation.NSObject = FakeNSObject
        foundation.NSMakeRect = lambda *rect: rect
        foundation.NSTimer = Mock()
        foundation.NSRunLoop = Mock()
        foundation.NSRunLoopCommonModes = object()
        objc.typedSelector = lambda _signature: lambda method: method
        schedule = foundation.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_

        def drive_app():
            controller = schedule.call_args.args[1]
            # 21 intro ticks + 10 active ticks -> polls on active ticks 5 and 10
            for _ in range(31):
                controller.onTick_(schedule.return_value)

        app.run.side_effect = drive_app

        monitor_instance = Mock()
        monitor_instance.is_user_active.side_effect = [False, True, False]
        director_factory = Mock()
        director_factory.return_value.step.return_value = animations.Pose(view="front", frame_speed=1.0)
        frames = ((object(), 70), (object(), 90))

        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {
                "AppKit": appkit, "Foundation": foundation, "objc": objc,
            }))
            stack.enter_context(patch.object(signal, "signal"))
            stack.enter_context(patch.object(mac_overlay, "_pil_to_nsimage"))
            stack.enter_context(patch.object(mac_overlay, "UserActivityMonitor", return_value=monitor_instance))
            stack.enter_context(patch.object(mac_overlay, "BehaviorDirector", director_factory))
            border_cfg = dict(pet_config.default_config(), active_border_enabled=True)
            mac_overlay.run_mac_pet_window(
                "pikachu",
                interactive=False,
                assets_dir="unused",
                pokemon_map={"pikachu": ("front.gif", "back.gif")},
                canvas_size=128,
                base_sprite_size=76,
                pokeball_size=44,
                load_pil_frames=Mock(return_value=frames),
                composite_pose_image=Mock(),
                config=border_cfg,
            )

        calls = [c.args for c in director_factory.return_value.set_user_active.call_args_list]
        self.assertEqual(calls, [(True,), (False,)])
        monitor_instance.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
