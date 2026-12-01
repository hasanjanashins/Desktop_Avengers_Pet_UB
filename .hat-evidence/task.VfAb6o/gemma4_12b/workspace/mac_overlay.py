"""Native macOS (AppKit / Cocoa) transparent desktop pet overlay backend.

Uses PyObjC (pyobjc-framework-Cocoa) with a borderless, shadowless, non-activating
NSPanel so ONLY the animated pixel-art Pokemon sprite floats above other apps:
  - 100% per-pixel transparency (opaque=False, clearColor, hasShadow=False)
  - Always on top across all Spaces & fullscreen apps
  - Hidden from Dock and Cmd+Tab (NSApplicationActivationPolicyAccessory)
  - 100% click-through by default (ignoresMouseEvents=True)
  - Passive cursor-hover reactions via NSEvent.mouseLocation() without blocking clicks
  - Optional --interactive mode (drag, hover-pause, double-click Poke Ball, right-click or × close)
"""

import io
import math
import os
import random
import signal

from PIL import Image

from pet_animations import (
    BehaviorDirector,
    MotionContext,
    Pose,
    compute_depth_scale,
)

TICK_INTERVAL_SEC = 0.05


def _pil_to_nsimage(canvas: Image.Image, AppKit, Foundation):
    """Convert a PIL RGBA image to an NSImage preserving exact alpha pixels."""
    buf = io.BytesIO()
    canvas.save(buf, format="PNG", compress_level=0)
    raw = buf.getvalue()
    data = Foundation.NSData.dataWithBytes_length_(raw, len(raw))
    return AppKit.NSImage.alloc().initWithData_(data)


def run_mac_pet_window(
    pokemon_name: str,
    *,
    interactive: bool,
    assets_dir: str,
    pokemon_map: dict,
    canvas_size: int,
    base_sprite_size: int,
    pokeball_size: int,
    load_pil_frames,
    composite_pose_image,
):
    """Launch a transparent animated Pokemon overlay on macOS via AppKit."""
    import AppKit
    import Foundation
    import objc

    front_file, back_file = pokemon_map[pokemon_name]
    front_frames = load_pil_frames(os.path.join(assets_dir, front_file))
    back_path = os.path.join(assets_dir, back_file)
    back_frames = (
        load_pil_frames(back_path) if os.path.isfile(back_path) else front_frames
    )
    ball_frames = load_pil_frames(os.path.join(assets_dir, "poke-ball.png"))

    app = AppKit.NSApplication.sharedApplication()
    # Accessory policy hides the pet from the Dock and Cmd+Tab switcher.
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)

    screen = AppKit.NSScreen.mainScreen()
    if screen is not None:
        full_frame = screen.frame()
        vis_frame = screen.visibleFrame()
        screen_h = float(full_frame.size.height)
        min_x = float(vis_frame.origin.x)
        max_x = float(max(min_x, vis_frame.origin.x + vis_frame.size.width - canvas_size))
        # Convert AppKit bottom-left Y to top-down Y used by MotionContext.
        min_y = float(max(0.0, screen_h - (vis_frame.origin.y + vis_frame.size.height)))
        max_y = float(max(min_y, screen_h - vis_frame.origin.y - canvas_size))
    else:
        screen_h = 900.0
        min_x, min_y, max_x, max_y = 0.0, 28.0, 1440.0 - canvas_size, 900.0 - canvas_size

    def topdown_to_cocoa_y(td_y: float) -> float:
        return screen_h - td_y - canvas_size

    def cocoa_to_topdown_y(cocoa_y: float) -> float:
        return screen_h - cocoa_y - canvas_size

    ctx = MotionContext(
        x=random.uniform(min_x, max_x),
        y=random.uniform(min_y, max_y),
        min_x=min_x,
        min_y=min_y,
        max_x=max_x,
        max_y=max_y,
    )
    director = BehaviorDirector(pokemon_name, ctx)

    ball_canvas = composite_pose_image(
        ball_frames[0][0],
        Pose(view="front", facing_right=False),
        target_base=pokeball_size,
    )
    ball_nsimage = _pil_to_nsimage(ball_canvas, AppKit, Foundation)

    close_cx = canvas_size - 14.0
    close_cy = canvas_size - 14.0  # AppKit view Y=0 is bottom
    close_r = 10.0

    state = {
        "phase": "ball_fade_in",  # ball_fade_in -> ball_hold -> ball_fade_out -> pet_fade_in -> active -> closing
        "phase_ticks": 0,
        "alpha": 0.0,
        "is_withdrawn": True,
        "frame_idx": 0,
        "frame_elapsed_ms": 0.0,
        "last_view": "front",
        "hovered": False,
        "cursor_was_inside": False,
        "hover_poll_counter": 0,
        "stop_requested": False,
        "pose": Pose(depth_scale=compute_depth_scale(ctx.y, min_y, max_y)),
        "current_nsimage": ball_nsimage,
    }

    style_mask = AppKit.NSWindowStyleMaskBorderless | AppKit.NSWindowStyleMaskNonactivatingPanel
    init_rect = Foundation.NSMakeRect(
        round(ctx.x),
        round(topdown_to_cocoa_y(ctx.y)),
        canvas_size,
        canvas_size,
    )
    panel = AppKit.NSPanel.alloc().initWithContentRect_styleMask_backing_defer_(
        init_rect,
        style_mask,
        AppKit.NSBackingStoreBuffered,
        False,
    )
    panel.setTitle_(f"Poke-DeskBuddy - {pokemon_name.title()}")
    panel.setOpaque_(False)
    panel.setBackgroundColor_(AppKit.NSColor.clearColor())
    panel.setHasShadow_(False)
    panel.setLevel_(AppKit.NSFloatingWindowLevel)
    panel.setHidesOnDeactivate_(False)
    panel.setFloatingPanel_(True)
    panel.setIgnoresMouseEvents_(not interactive)
    panel.setCollectionBehavior_(
        AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
        | AppKit.NSWindowCollectionBehaviorStationary
        | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
    )

    def render_current_frame(pose: Pose):
        if state["is_withdrawn"]:
            state["current_nsimage"] = ball_nsimage
            return
        frames = back_frames if pose.view == "back" else front_frames
        if pose.view != state["last_view"]:
            state["frame_idx"] = state["frame_idx"] % len(frames)
            state["frame_elapsed_ms"] = 0.0
            state["last_view"] = pose.view
        frame_rgba, _ = frames[state["frame_idx"] % len(frames)]
        canvas = composite_pose_image(frame_rgba, pose, target_base=base_sprite_size)
        state["current_nsimage"] = _pil_to_nsimage(canvas, AppKit, Foundation)

    def toggle_pokeball():
        if state["phase"] == "closing":
            return
        if state["is_withdrawn"]:
            state["phase"] = "ball_fade_out"
            state["phase_ticks"] = 0
        else:
            state["phase"] = "withdraw_fade_out"
            state["phase_ticks"] = 0

    def request_close():
        if state["phase"] != "closing":
            state["phase"] = "closing"
            state["phase_ticks"] = 0

    class PetOverlayView(AppKit.NSView):
        def isOpaque(self):
            return False

        def acceptsFirstMouse_(self, _event):
            return interactive

        def drawRect_(self, _dirty_rect):
            AppKit.NSColor.clearColor().set()
            AppKit.NSRectFill(self.bounds())

            img = state["current_nsimage"]
            alpha = state["alpha"]
            if img is not None and alpha > 0.0:
                img.drawInRect_fromRect_operation_fraction_(
                    self.bounds(),
                    Foundation.NSZeroRect,
                    AppKit.NSCompositingOperationSourceOver,
                    alpha,
                )

            if interactive and state["hovered"] and state["phase"] != "closing":
                # Subtle floating red circular close badge in top-right corner.
                badge_rect = Foundation.NSMakeRect(
                    close_cx - close_r, close_cy - close_r, close_r * 2, close_r * 2
                )
                AppKit.NSColor.colorWithCalibratedRed_green_blue_alpha_(
                    0.92, 0.24, 0.28, 0.92
                ).set()
                AppKit.NSBezierPath.bezierPathWithOvalInRect_(badge_rect).fill()

                AppKit.NSColor.whiteColor().set()
                path = AppKit.NSBezierPath.bezierPath()
                path.setLineWidth_(2.0)
                path.setLineCapStyle_(AppKit.NSLineCapStyleRound)
                d = 4.0
                path.moveToPoint_((close_cx - d, close_cy - d))
                path.lineToPoint_((close_cx + d, close_cy + d))
                path.moveToPoint_((close_cx + d, close_cy - d))
                path.lineToPoint_((close_cx - d, close_cy + d))
                path.stroke()

        def mouseEntered_(self, _event):
            if interactive:
                state["hovered"] = True
                director.trigger_hover_play()
                self.setNeedsDisplay_(True)

        def mouseExited_(self, _event):
            if interactive:
                state["hovered"] = False
                frame = panel.frame()
                ctx.x = float(frame.origin.x)
                ctx.y = cocoa_to_topdown_y(float(frame.origin.y))
                self.setNeedsDisplay_(True)

        def mouseDown_(self, event):
            if not interactive:
                return
            pt = self.convertPoint_fromView_(event.locationInWindow(), None)
            if state["hovered"] and math.hypot(pt.x - close_cx, pt.y - close_cy) <= close_r + 2:
                request_close()
                return
            if event.clickCount() >= 2:
                toggle_pokeball()
                return
            panel.performWindowDragWithEvent_(event)
            frame = panel.frame()
            ctx.x = float(frame.origin.x)
            ctx.y = cocoa_to_topdown_y(float(frame.origin.y))

        def rightMouseDown_(self, _event):
            if interactive:
                request_close()

    view = PetOverlayView.alloc().initWithFrame_(
        Foundation.NSMakeRect(0, 0, canvas_size, canvas_size)
    )
    if interactive:
        tracking_opts = (
            AppKit.NSTrackingMouseEnteredAndExited
            | AppKit.NSTrackingActiveAlways
            | AppKit.NSTrackingInVisibleRect
        )
        tracking_area = AppKit.NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            view.bounds(), tracking_opts, view, None
        )
        view.addTrackingArea_(tracking_area)

    panel.setContentView_(view)
    panel.orderFrontRegardless()

    class TickController(Foundation.NSObject):
        @objc.typedSelector(b"v@:@")
        def onTick_(self, _timer):
            if state["stop_requested"]:
                app.terminate_(None)
                return

            phase = state["phase"]
            state["phase_ticks"] += 1

            if phase == "ball_fade_in":
                state["alpha"] = min(1.0, state["phase_ticks"] / 5.0)
                if state["alpha"] >= 1.0:
                    state["phase"] = "ball_hold"
                    state["phase_ticks"] = 0
                view.setNeedsDisplay_(True)
                return

            if phase == "ball_hold":
                if state["phase_ticks"] >= 5:
                    state["phase"] = "ball_fade_out"
                    state["phase_ticks"] = 0
                return

            if phase == "ball_fade_out":
                state["alpha"] = max(0.0, 1.0 - state["phase_ticks"] / 5.0)
                if state["alpha"] <= 0.0:
                    state["is_withdrawn"] = False
                    state["frame_idx"] = 0
                    state["frame_elapsed_ms"] = 0.0
                    director.pick_next_behavior()
                    render_current_frame(state["pose"])
                    state["phase"] = "pet_fade_in"
                    state["phase_ticks"] = 0
                view.setNeedsDisplay_(True)
                return

            if phase == "pet_fade_in":
                state["alpha"] = min(1.0, state["phase_ticks"] / 6.0)
                if state["alpha"] >= 1.0:
                    state["phase"] = "active"
                    state["phase_ticks"] = 0
                view.setNeedsDisplay_(True)
                return

            if phase == "withdraw_fade_out":
                state["alpha"] = max(0.0, 1.0 - state["phase_ticks"] / 5.0)
                if state["alpha"] <= 0.0:
                    state["is_withdrawn"] = True
                    state["current_nsimage"] = ball_nsimage
                    state["phase"] = "withdraw_fade_in"
                    state["phase_ticks"] = 0
                view.setNeedsDisplay_(True)
                return

            if phase == "withdraw_fade_in":
                state["alpha"] = min(1.0, state["phase_ticks"] / 5.0)
                if state["alpha"] >= 1.0:
                    state["phase"] = "withdrawn_idle"
                    state["phase_ticks"] = 0
                view.setNeedsDisplay_(True)
                return

            if phase == "withdrawn_idle":
                return

            if phase == "closing":
                state["alpha"] = max(0.0, state["alpha"] - 0.25)
                view.setNeedsDisplay_(True)
                if state["alpha"] <= 0.0:
                    app.terminate_(None)
                return

            # Active animation & roaming phase
            if not interactive:
                state["hover_poll_counter"] += 1
                if state["hover_poll_counter"] >= 3:
                    state["hover_poll_counter"] = 0
                    mouse_pt = AppKit.NSEvent.mouseLocation()
                    px = float(mouse_pt.x)
                    py = screen_h - float(mouse_pt.y)
                    margin = 16.0
                    inside = (
                        ctx.x + margin <= px <= ctx.x + canvas_size - margin
                        and ctx.y + margin <= py <= ctx.y + canvas_size - margin
                    )
                    if inside and not state["cursor_was_inside"]:
                        director.trigger_hover_play()
                    state["cursor_was_inside"] = inside

            if interactive and state["hovered"]:
                pose = director.step()
            else:
                prev_x, prev_y = round(ctx.x), round(ctx.y)
                pose = director.step()
                new_x, new_y = round(ctx.x), round(ctx.y)
                if new_x != prev_x or new_y != prev_y:
                    panel.setFrameOrigin_((new_x, round(topdown_to_cocoa_y(new_y))))

            state["pose"] = pose

            frames = back_frames if pose.view == "back" else front_frames
            _, duration_ms = frames[state["frame_idx"] % len(frames)]
            state["frame_elapsed_ms"] += TICK_INTERVAL_SEC * 1000.0 * pose.frame_speed
            while state["frame_elapsed_ms"] >= duration_ms:
                state["frame_elapsed_ms"] -= duration_ms
                state["frame_idx"] = (state["frame_idx"] + 1) % len(frames)
                _, duration_ms = frames[state["frame_idx"] % len(frames)]

            render_current_frame(pose)
            view.setNeedsDisplay_(True)

    controller = TickController.alloc().init()
    timer = Foundation.NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
        TICK_INTERVAL_SEC, controller, "onTick:", None, True
    )
    Foundation.NSRunLoop.currentRunLoop().addTimer_forMode_(
        timer, Foundation.NSRunLoopCommonModes
    )

    def handle_sig(_signum, _frame):
        state["stop_requested"] = True

    signal.signal(signal.SIGTERM, handle_sig)
    signal.signal(signal.SIGINT, handle_sig)

    app.run()
