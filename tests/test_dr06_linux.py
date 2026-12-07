import os
import signal
import sys
import unittest
from collections import deque
from contextlib import ExitStack
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import main
import pet_animations as animations
import pet_config


class LinuxConfigTests(unittest.TestCase):
    def run_window(self, **kwargs):
        gtk, gdk, glib = Mock(), Mock(), Mock()
        gdk.Display.get_default.return_value = None
        gdk.EventMask = SimpleNamespace(
            BUTTON_PRESS_MASK=1, ENTER_NOTIFY_MASK=2, LEAVE_NOTIFY_MASK=4
        )
        window = gtk.Window.return_value
        window.get_window.return_value = None
        callbacks = deque()
        intervals = []

        def timeout_add(interval, callback):
            intervals.append(interval)
            callbacks.append((interval, callback))
            return len(intervals)

        def drive_gtk():
            active_ticks = 0
            for _ in range(100):
                if not callbacks or active_ticks >= 5:
                    break
                interval, callback = callbacks.popleft()
                if interval == 120:  # Native-hint retries are not the animation loop.
                    continue
                repeat = callback()
                if interval == 50:
                    self.assertTrue(repeat)
                    active_ticks += 1
                if repeat:
                    callbacks.append((interval, callback))
            self.assertGreaterEqual(active_ticks, 3)

        glib.timeout_add.side_effect = timeout_add
        gtk.main.side_effect = drive_gtk
        gi = ModuleType("gi")
        gi.require_version = Mock()
        gi.repository = ModuleType("gi.repository")
        gi.repository.Gtk, gi.repository.Gdk = gtk, gdk
        gi.repository.GLib, gi.repository.GdkPixbuf = glib, Mock()
        x11 = ModuleType("x11_overlay")
        x11.PointerTracker = Mock()
        x11.apply_overlay_hints = Mock()
        tracker = x11.PointerTracker.return_value
        tracker.get_position.return_value = (64, 64)

        director_factory = Mock()
        director = director_factory.return_value
        director.step.return_value = animations.Pose(view="front", frame_speed=1.0)
        timing = Mock(wraps=getattr(animations, "advance_sprite_frames", None))
        frames = ((object(), 70), (object(), 90))
        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {
                "gi": gi, "gi.repository": gi.repository, "x11_overlay": x11,
            }))
            stack.enter_context(patch.dict(os.environ, {"DISPLAY": ""}))
            stack.enter_context(patch.object(signal, "signal"))
            for name, replacement in {
                "random": SimpleNamespace(uniform=lambda lo, hi: lo),
                "get_xrandr_desktop_size": Mock(return_value=(0, 0, 500, 400)),
                "load_pil_frames": Mock(return_value=frames),
                "composite_pose_image": Mock(),
                "pil_to_pixbuf": Mock(),
            }.items():
                stack.enter_context(patch.object(main, name, replacement))
            for name, replacement in (
                ("BehaviorDirector", director_factory), ("advance_sprite_frames", timing),
            ):
                stack.enter_context(patch.object(animations, name, replacement, create=True))
                if hasattr(main, name):
                    stack.enter_context(patch.object(main, name, replacement))
            main.run_pet_window("ironman", **kwargs)

        self.assertGreaterEqual(director.step.call_count, 3)
        self.assertIn(50, intervals)
        director_factory.assert_called_once()
        return gtk, window, tracker, director_factory, timing

    def assert_no_direct_input(self, gtk, window):
        gtk.Button.assert_not_called()
        connected = {call.args[0] for call in window.connect.call_args_list}
        self.assertTrue(connected.isdisjoint({
            "button-press-event", "enter-notify-event", "leave-notify-event",
        }))

    def assert_timing(self, spy, speed):
        self.assertGreaterEqual(spy.call_count, 3)
        names = ("frames", "frame_idx", "elapsed_ms", "tick_ms", "frame_speed", "animation_speed")
        for call in spy.call_args_list:
            inputs = dict(zip(names, call.args), **call.kwargs)
            self.assertEqual(
                (inputs["tick_ms"], inputs["frame_speed"], inputs["animation_speed"]),
                (50, 1.0, speed),
            )

    def test_default_overlay_passes_through_and_polls_with_legacy_timing(self):
        gtk, window, tracker, factory, timing = self.run_window()
        window.get_window.assert_called()
        window.set_accept_focus.assert_called_with(False)
        window.set_focus_on_map.assert_called_with(False)
        self.assert_no_direct_input(gtk, window)
        tracker.get_position.assert_called()
        factory.return_value.trigger_hover_play.assert_called_once_with()
        supplied = factory.call_args.kwargs.get("config")
        if supplied is not None:
            self.assertEqual(supplied, pet_config.default_config())
        self.assert_timing(timing, 1.0)

    def test_custom_settings_reach_director_and_shared_timing(self):
        settings = dict(pet_config.default_config(), animation_speed=1.75,
                        movement_speed=2.0, roaming_enabled=False, reduced_motion=True)
        _, _, _, factory, timing = self.run_window(config=settings)
        self.assertEqual(factory.call_args.kwargs.get("config"), settings)
        self.assert_timing(timing, 1.75)

    def test_disabled_interaction_overrides_interactive_without_polling(self):
        settings = dict(pet_config.default_config(), interaction_enabled=False)
        gtk, window, tracker, factory, _ = self.run_window(interactive=True, config=settings)
        window.set_accept_focus.assert_called_with(False)
        self.assert_no_direct_input(gtk, window)
        tracker.get_position.assert_not_called()
        factory.return_value.trigger_hover_play.assert_not_called()
