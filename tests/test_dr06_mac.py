import signal
import sys
import unittest
from contextlib import ExitStack
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import mac_overlay
import pet_animations as animations
import pet_config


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


class MacConfigTests(unittest.TestCase):
    def run_window(self, **settings):
        appkit, foundation, objc = map(ModuleType, ("AppKit", "Foundation", "objc"))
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
        appkit.NSEvent.mouseLocation.return_value = SimpleNamespace(x=64, y=808)
        panel = appkit.NSPanel.alloc.return_value.initWithContentRect_styleMask_backing_defer_.return_value
        app = appkit.NSApplication.sharedApplication.return_value
        foundation.NSObject = FakeNSObject
        foundation.NSMakeRect = lambda *rect: rect
        foundation.NSTimer = Mock()
        foundation.NSRunLoop = Mock()
        foundation.NSRunLoopCommonModes = object()
        objc.typedSelector = lambda _signature: lambda method: method
        schedule = foundation.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_

        def drive_app():
            schedule.assert_called_once()
            controller = schedule.call_args.args[1]
            for _ in range(26):
                controller.onTick_(schedule.return_value)

        app.run.side_effect = drive_app
        director_factory = Mock()
        director_factory.return_value.step.return_value = animations.Pose(view="front", frame_speed=1.0)
        timing = Mock(wraps=getattr(animations, "advance_sprite_frames", None))
        frames = ((object(), 70), (object(), 90))
        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {
                "AppKit": appkit, "Foundation": foundation, "objc": objc,
            }))
            stack.enter_context(patch.object(signal, "signal"))
            stack.enter_context(patch.object(mac_overlay, "_pil_to_nsimage"))
            stack.enter_context(patch.object(mac_overlay, "random", SimpleNamespace(
                uniform=lambda lo, hi: lo
            )))
            for name, replacement in (
                ("BehaviorDirector", director_factory), ("advance_sprite_frames", timing),
            ):
                stack.enter_context(patch.object(animations, name, replacement, create=True))
                if hasattr(mac_overlay, name):
                    stack.enter_context(patch.object(mac_overlay, name, replacement))
            mac_overlay.run_mac_pet_window(
                "pikachu", assets_dir="unused-assets",
                pokemon_map={"pikachu": ("front.gif", "back.gif")},
                canvas_size=128, base_sprite_size=76, pokeball_size=44,
                load_pil_frames=Mock(return_value=frames), composite_pose_image=Mock(),
                **{"interactive": False, **settings},
            )

        self.assertEqual(schedule.call_args.args[0], 0.05)
        self.assertGreaterEqual(director_factory.return_value.step.call_count, 3)
        director_factory.assert_called_once()
        return appkit, panel, director_factory, timing

    def assert_timing(self, spy, speed):
        self.assertGreaterEqual(spy.call_count, 3)
        names = ("frames", "frame_idx", "elapsed_ms", "tick_ms", "frame_speed", "animation_speed")
        for call in spy.call_args_list:
            inputs = dict(zip(names, call.args), **call.kwargs)
            self.assertEqual(
                (inputs["tick_ms"], inputs["frame_speed"], inputs["animation_speed"]),
                (50, 1.0, speed),
            )

    def test_default_overlay_ignores_clicks_but_polls_with_legacy_timing(self):
        appkit, panel, factory, timing = self.run_window()
        panel.setIgnoresMouseEvents_.assert_called_with(True)
        appkit.NSEvent.mouseLocation.assert_called()
        factory.return_value.trigger_hover_play.assert_called_once_with()
        supplied = factory.call_args.kwargs.get("config")
        if supplied is not None:
            self.assertEqual(supplied, pet_config.default_config())
        self.assert_timing(timing, 1.0)

    def test_custom_settings_reach_director_and_shared_timing(self):
        settings = dict(pet_config.default_config(), animation_speed=1.75,
                        movement_speed=2.0, roaming_enabled=False, reduced_motion=True)
        _, _, factory, timing = self.run_window(config=settings)
        self.assertEqual(factory.call_args.kwargs.get("config"), settings)
        self.assert_timing(timing, 1.75)

    def test_disabled_interaction_overrides_interactive_without_polling_or_tracking(self):
        settings = dict(pet_config.default_config(), interaction_enabled=False)
        appkit, panel, factory, _ = self.run_window(interactive=True, config=settings)
        panel.setIgnoresMouseEvents_.assert_called_with(True)
        view = panel.setContentView_.call_args.args[0]
        self.assertFalse(view.acceptsFirstMouse_(None))
        view.addTrackingArea_.assert_not_called()
        appkit.NSEvent.mouseLocation.assert_not_called()
        factory.return_value.trigger_hover_play.assert_not_called()
