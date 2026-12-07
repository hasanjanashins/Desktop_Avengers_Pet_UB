#!/usr/bin/env python3
"""PokeDeskBuddy - Native Linux transparent 3D-style desktop pet overlay.

Uses GTK3 + GdkPixbuf + Pillow with an RGBA visual, undecorated frameless
window, and transparent CSS so ONLY the animated pixel-art Pokemon sprite is
visible (zero square window outline, zero titlebar, zero drop shadow).

Features separate modular animation functions (in pet_animations.py):
  - Walking & sprinting gestures with rhythmic bounce, waddle, and dust puffs
  - 3D front-and-back sprite switching + depth perspective scaling
  - Playful stationary & cursor-hover animations (happy hops, 3D spin dance,
    curious look-around, playful wiggle with music notes, cozy nap with zZ)
  - Randomized non-predictable BehaviorDirector combining all states

By default, pets run as always-on-top, click-through, non-focus-stealing
overlays that still react playfully when your cursor hovers over them without
blocking clicks, drags, typing, or scrolling in other apps.
"""

import argparse
import atexit
import os
import random
import re
import signal
import struct
import subprocess
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image
    from pet_animations import Pose

POKEMON = {
    "ironman": ("ironman.gif", "ironman_back.gif"),
    "captainamerica": ("captainamerica.gif", "captainamerica_back.gif"),
    "thor": ("thor.gif", "thor_back.gif"),
    "hulk": ("hulk.gif", "hulk_back.gif"),
    "spiderman": ("spiderman.gif", "spiderman_back.gif"),
    "blackwidow": ("blackwidow.gif", "blackwidow_back.gif"),
    "hawkeye": ("hawkeye.gif", "hawkeye_back.gif"),
    "doctorstrange": ("doctorstrange.gif", "doctorstrange_back.gif"),
    "blackpanther": ("blackpanther.gif", "blackpanther_back.gif"),
    "scarletwitch": ("scarletwitch.gif", "scarletwitch_back.gif"),
    "mario": ("mario.gif", "mario_back.gif", "mario_dance.gif", "mario_jump.gif"),
    "luigi": ("luigi.gif", "luigi_back.gif", "luigi_dance.gif", "luigi_jump.gif"),
    "dexter": ("dexter.gif", "dexter_back.gif"),
    "johnnybravo": ("johnnybravo.gif", "johnnybravo_back.gif", "johnnybravo_dance.gif", "johnnybravo_jump.gif"),
}
POKEBALL_FILE = "poke-ball.png"

# Keep these command names as requested, including their spelling.
COMMAND_POKEMON = {
    "spawn-ironman": "ironman",
    "spawn-iron-man": "ironman",
    "spwan-ironman": "ironman",
    "spwan-iron-man": "ironman",
    "spawn-captainamerica": "captainamerica",
    "spawn-captain-america": "captainamerica",
    "spawn-cap": "captainamerica",
    "spwan-captainamerica": "captainamerica",
    "spwan-captain-america": "captainamerica",
    "spawn-thor": "thor",
    "spwan-thor": "thor",
    "spawn-hulk": "hulk",
    "spwan-hulk": "hulk",
    "spawn-spiderman": "spiderman",
    "spawn-spider-man": "spiderman",
    "spwan-spiderman": "spiderman",
    "spwan-spider-man": "spiderman",
    "spawn-blackwidow": "blackwidow",
    "spawn-black-widow": "blackwidow",
    "spwan-blackwidow": "blackwidow",
    "spwan-black-widow": "blackwidow",
    "spawn-hawkeye": "hawkeye",
    "spawn-hawk-eye": "hawkeye",
    "spwan-hawkeye": "hawkeye",
    "spawn-doctorstrange": "doctorstrange",
    "spawn-doctor-strange": "doctorstrange",
    "spawn-drstrange": "doctorstrange",
    "spawn-dr-strange": "doctorstrange",
    "spwan-doctorstrange": "doctorstrange",
    "spwan-doctor-strange": "doctorstrange",
    "spawn-blackpanther": "blackpanther",
    "spawn-black-panther": "blackpanther",
    "spwan-blackpanther": "blackpanther",
    "spwan-black-panther": "blackpanther",
    "spawn-scarletwitch": "scarletwitch",
    "spawn-scarlet-witch": "scarletwitch",
    "spwan-scarletwitch": "scarletwitch",
    "spwan-scarlet-witch": "scarletwitch",
    "spawn-mario": "mario",
    "spawn-luigi": "luigi",
    "spawn-lugie": "luigi",
    "spawn-dexter": "dexter",
    "spawn-johnnybravo": "johnnybravo",
    "spawn-johnny-bravo": "johnnybravo",
    "spawn-jhony-bravo": "johnnybravo",
    "spwan-mario": "mario",
    "spwan-luigi": "luigi",
    "spwan-lugie": "luigi",
    "spwan-dexter": "dexter",
    "spwan-johnnybravo": "johnnybravo",
    "spwan-johnny-bravo": "johnnybravo",
    "spwan-jhony-bravo": "johnnybravo",
}

CANVAS_SIZE = 128
BASE_SPRITE_SIZE = 76
POKEBALL_SIZE = 44
TICK_MS = 50

# Per-character (canvas_size, base_sprite_size) overrides.
# Mario and Luigi are larger than standard heroes; Hulk is extra big;
# Johnny Bravo remains the biggest widget.
CHARACTER_WIDGET_SIZES = {
    "mario": (154, 94),
    "luigi": (154, 94),
    "hulk": (172, 114),
    "johnnybravo": (192, 128),
}


def get_widget_dimensions(pokemon_name):
    """Return (canvas_size, base_sprite_size) for the requested character."""
    return CHARACTER_WIDGET_SIZES.get(pokemon_name, (CANVAS_SIZE, BASE_SPRITE_SIZE))

_pid_file_path = None


def get_project_dir():
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.abspath(__file__))


def check_assets(*, json_output=False):
    """Validate the bundled sprites without starting a desktop pet."""
    from PIL import Image, ImageSequence

    assets_dir = os.path.join(get_project_dir(), "assets")
    sprites = [(filename, "GIF") for pair in POKEMON.values() for filename in pair]
    sprites.append((POKEBALL_FILE, "PNG"))
    # Pillow may decode an image without checking its complete end marker.
    trailers = {"GIF": b";", "PNG": b"\x00\x00\x00\x00IEND\xaeB`\x82"}
    errors = []
    for filename, image_format in sprites:
        path = os.path.join(assets_dir, filename)
        try:
            with open(path, "rb") as asset:
                trailer = trailers[image_format]
                asset.seek(-len(trailer), os.SEEK_END)
                if asset.read(len(trailer)) != trailer:
                    raise ValueError(f"missing or invalid {image_format} trailer")
                asset.seek(0)
                if image_format == "PNG":
                    # Check chunk integrity before reopening to decode the pixels.
                    with Image.open(asset, formats=["PNG"]) as image:
                        image.verify()
                    asset.seek(0)
                with Image.open(asset, formats=[image_format]) as image:
                    for frame in ImageSequence.Iterator(image):
                        frame.load()
        except (
            OSError, SyntaxError, ValueError, EOFError, IndexError, struct.error,
            Image.DecompressionBombError,
        ) as exc:
            errors.append({"asset": filename, "error": str(exc)})
            if not json_output:
                print(f"{filename}: {exc}", file=sys.stderr)

    if json_output:
        import json

        total = len(sprites)
        invalid = len(errors)
        print(json.dumps({
            "total": total,
            "invalid": invalid,
            "valid": total - invalid,
            "errors": sorted(errors, key=lambda error: error["asset"]),
        }))
    elif not errors:
        print(f"All {len(sprites)} bundled assets are valid.")
    return 1 if errors else 0


def get_pid_dir():
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA") or os.path.join(
            os.path.expanduser("~"), "AppData", "Local"
        )
        return os.path.join(local_app_data, "poke-deskbuddy", "pids")
    state_home = os.environ.get("XDG_STATE_HOME") or os.path.join(
        os.path.expanduser("~"), ".local", "state"
    )
    return os.path.join(state_home, "poke-deskbuddy", "pids")


def register_pid_file(pokemon_name):
    global _pid_file_path
    try:
        pid_dir = get_pid_dir()
        os.makedirs(pid_dir, exist_ok=True)
        path = os.path.join(pid_dir, f"{pokemon_name}.{os.getpid()}.pid")
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"{os.getpid()}\n")
        _pid_file_path = path
        atexit.register(cleanup_pid_file)
    except OSError:
        pass


def cleanup_pid_file():
    global _pid_file_path
    if _pid_file_path:
        try:
            os.remove(_pid_file_path)
        except OSError:
            pass
        _pid_file_path = None


def _terminate_windows_pid(pid):
    """Terminate a Windows process tree cleanly without flashing a console window."""
    kwargs = {
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if create_no_window:
        kwargs["creationflags"] = create_no_window
    try:
        res = subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], **kwargs)
        if res.returncode == 0:
            return True
    except OSError:
        pass
    try:
        os.kill(pid, signal.SIGTERM)
        return True
    except OSError:
        return False


def stop_running_pets(target_pokemon=None):
    """Stop running PokeDeskBuddy instances cleanly (all or one Pokemon)."""
    is_windows = sys.platform == "win32"
    find_descendant_pids = None
    if not is_windows:
        from x11_overlay import find_descendant_pids as _find_descendants

        find_descendant_pids = _find_descendants

    pid_dir = get_pid_dir()
    stopped = 0
    if os.path.isdir(pid_dir):
        for entry in os.listdir(pid_dir):
            if not entry.endswith(".pid"):
                continue
            parts = entry.split(".")
            if len(parts) < 3:
                continue
            pet_name, pid_str = parts[0], parts[1]
            if target_pokemon and pet_name != target_pokemon:
                continue
            path = os.path.join(pid_dir, entry)
            try:
                pid = int(pid_str)
            except ValueError:
                continue
            if pid == os.getpid():
                continue
            if is_windows:
                if _terminate_windows_pid(pid):
                    stopped += 1
            else:
                assert find_descendant_pids is not None
                for child_pid in sorted(find_descendant_pids(pid) - {pid}, reverse=True):
                    try:
                        os.kill(child_pid, signal.SIGTERM)
                    except OSError:
                        pass
                try:
                    os.kill(pid, signal.SIGTERM)
                    stopped += 1
                except ProcessLookupError:
                    pass
                except OSError:
                    pass
            try:
                os.remove(path)
            except OSError:
                pass
    return stopped


def get_xrandr_desktop_size():
    """Return the X11 virtual desktop size, with a safe laptop fallback."""
    try:
        output = subprocess.check_output(
            ["xrandr", "--current"], text=True, stderr=subprocess.DEVNULL
        )
        match = re.search(r"current (\d+) x (\d+)", output)
        if match:
            return 0, 0, int(match.group(1)), int(match.group(2))
    except (FileNotFoundError, subprocess.SubprocessError):
        pass
    return 0, 0, 1920, 1080


def load_pil_frames(path):
    """Decode an animated GIF or static PNG into a list of (RGBA Image, duration_ms)."""
    from PIL import Image, ImageSequence

    frames = []
    with Image.open(path) as im:
        for frame in ImageSequence.Iterator(im):
            rgba = frame.convert("RGBA").copy()
            duration = frame.info.get("duration") or 100
            duration = max(30, int(duration))
            frames.append((rgba, duration))
    return frames


def composite_pose_image(
    frame_rgba, pose: "Pose", target_base=BASE_SPRITE_SIZE, canvas_size=CANVAS_SIZE
):
    """Composite a sprite frame with 3D depth scaling, walk bounce, tilt & emotes.

    Gen V front sprites naturally face left; back sprites naturally face right.
    """
    from PIL import Image
    from pet_animations import draw_pixel_emote

    needs_flip = (pose.view != "back" and pose.facing_right) or (
        pose.view == "back" and not pose.facing_right
    )
    img = (
        frame_rgba.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if needs_flip
        else frame_rgba
    )

    fw, fh = img.size
    base_scale = min(target_base / fw, target_base / fh) * pose.depth_scale
    nw = max(4, min(canvas_size - 8, round(fw * base_scale * pose.scale_x)))
    nh = max(4, min(canvas_size - 8, round(fh * base_scale * pose.scale_y)))
    scaled = img.resize((nw, nh), Image.Resampling.NEAREST)

    if abs(pose.tilt_deg) >= 1.0:
        scaled = scaled.rotate(
            -pose.tilt_deg,
            resample=Image.Resampling.NEAREST,
            expand=True,
        )

    sw, sh = scaled.size
    canvas = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    # Anchor feet near the bottom of the canvas so squash/stretch stays grounded
    # and hops rise smoothly upward without clipping.
    offset_scale = canvas_size / float(CANVAS_SIZE)
    ground_y = round(canvas_size * ((CANVAS_SIZE - 14.0) / float(CANVAS_SIZE)))
    paste_x = round((canvas_size - sw) / 2.0 + pose.offset_x * offset_scale)
    paste_y = round(ground_y - sh + pose.offset_y * offset_scale)
    paste_x = max(0, min(canvas_size - sw, paste_x))
    paste_y = max(0, min(canvas_size - sh, paste_y))
    canvas.paste(scaled, (paste_x, paste_y), scaled)

    draw_pixel_emote(canvas, pose.emote, pose.emote_progress, pose.facing_right)
    return canvas


def pil_to_pixbuf(canvas: "Image.Image", GdkPixbuf, GLib):
    w, h = canvas.size
    return GdkPixbuf.Pixbuf.new_from_bytes(
        GLib.Bytes.new(canvas.tobytes("raw", "RGBA")),
        GdkPixbuf.Colorspace.RGB,
        True,
        8,
        w,
        h,
        w * 4,
    )


def _apply_gdk_empty_input_region(gdk_win):
    """Best-effort native GTK/GDK click-through (works on both X11 & Wayland)."""
    try:
        import cairo

        gdk_win.input_shape_combine_region(cairo.Region(), 0, 0)
        return True
    except Exception:
        return False


def _restore_gdk_full_input_region(gdk_win):
    """Restore default GTK/GDK input bounds for Wayland motion-sensor dodge mode."""
    try:
        gdk_win.input_shape_combine_region(None, 0, 0)
        return True
    except Exception:
        return False


def run_pet_window(pokemon_name, interactive=False, *, config=None):
    # Force XWayland/X11 when DISPLAY is set (even if the session exports
    # GDK_BACKEND=wayland) so roaming coordinates, always-on-top, XFixes
    # click-through, and passive cursor-hover reactions work reliably.
    if (
        sys.platform.startswith("linux")
        and os.environ.get("DISPLAY")
        and not os.environ.get("POKEDESKBUDDY_ALLOW_WAYLAND")
    ):
        os.environ["GDK_BACKEND"] = "x11"

    import gi
    from activity_monitor import UserActivityMonitor, compute_active_border_limits
    from pet_animations import (
        BehaviorDirector,
        MotionContext,
        Pose,
        advance_sprite_frames,
        compute_depth_scale,
        pick_active_border_position,
    )
    from pet_config import default_config, get_config_value
    from x11_overlay import PointerTracker, apply_overlay_hints

    settings = default_config() if config is None else config
    interactive = interactive and settings["interaction_enabled"]

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

    assets_dir = os.path.join(get_project_dir(), "assets")
    sprite_entry = POKEMON[pokemon_name]
    front_file, back_file = sprite_entry[0], sprite_entry[1]
    dance_file = sprite_entry[2] if len(sprite_entry) > 2 else None
    jump_file = sprite_entry[3] if len(sprite_entry) > 3 else None
    front_frames = load_pil_frames(os.path.join(assets_dir, front_file))
    back_path = os.path.join(assets_dir, back_file)
    back_frames = (
        load_pil_frames(back_path) if os.path.isfile(back_path) else front_frames
    )
    dance_path = os.path.join(assets_dir, dance_file) if dance_file else None
    dance_frames = (
        load_pil_frames(dance_path) if dance_path and os.path.isfile(dance_path) else None
    )
    jump_path = os.path.join(assets_dir, jump_file) if jump_file else None
    jump_frames = (
        load_pil_frames(jump_path) if jump_path and os.path.isfile(jump_path) else None
    )
    ball_frames = load_pil_frames(os.path.join(assets_dir, POKEBALL_FILE))

    # Clear GTK theme background, borders, and drop shadows completely.
    css = b"""
    window, window.background, .pokedeskbuddy-window, .pokedeskbuddy-window * {
        background-color: rgba(0, 0, 0, 0);
        background-image: none;
        border: none;
        border-width: 0;
        border-radius: 0;
        box-shadow: none;
        outline: none;
        margin: 0;
        padding: 0;
    }
    .pokedeskbuddy-close {
        background-color: rgba(235, 60, 72, 0.92);
        color: #ffffff;
        border-radius: 999px;
        min-width: 20px;
        min-height: 20px;
        font-size: 11px;
        font-weight: bold;
    }
    """
    css_provider = Gtk.CssProvider()
    css_provider.load_from_data(css)

    canvas_size, base_sprite_size = get_widget_dimensions(pokemon_name)
    window_title = f"Poke-DeskBuddy - {pokemon_name.title()}"
    window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
    window.set_title(window_title)
    window.set_name("pokedeskbuddy-window")
    window.get_style_context().add_class("pokedeskbuddy-window")
    window.set_decorated(False)
    window.set_resizable(False)
    window.set_keep_above(True)
    window.set_skip_taskbar_hint(True)
    window.set_skip_pager_hint(True)
    window.stick()
    window.set_type_hint(Gdk.WindowTypeHint.UTILITY)
    window.set_default_size(canvas_size, canvas_size)
    window.set_size_request(canvas_size, canvas_size)

    if not interactive:
        window.set_accept_focus(False)
        window.set_focus_on_map(False)

    screen = window.get_screen()
    Gtk.StyleContext.add_provider_for_screen(
        screen, css_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    visual = screen.get_rgba_visual()
    if visual is not None and screen.is_composited():
        window.set_visual(visual)

    def get_workarea_and_metrics():
        display = Gdk.Display.get_default()
        if display is not None:
            monitor = display.get_primary_monitor() or display.get_monitor(0)
            if monitor is not None:
                geo = monitor.get_workarea()
                if geo.width > 0 and geo.height > 0:
                    full_geo = (
                        monitor.get_geometry()
                        if hasattr(monitor, "get_geometry")
                        else geo
                    )
                    mon_w_px = getattr(full_geo, "width", geo.width)
                    mon_h_px = getattr(full_geo, "height", geo.height)
                    mon_w_mm = (
                        monitor.get_width_mm()
                        if hasattr(monitor, "get_width_mm")
                        else None
                    )
                    mon_h_mm = (
                        monitor.get_height_mm()
                        if hasattr(monitor, "get_height_mm")
                        else None
                    )
                    return (
                        geo.x,
                        geo.y,
                        geo.width,
                        geo.height,
                        mon_w_px,
                        mon_h_px,
                        mon_w_mm,
                        mon_h_mm,
                    )
        x, y, w, h = get_xrandr_desktop_size()
        return x, y, w, h, w, h, None, None

    (
        area_x,
        area_y,
        area_w,
        area_h,
        mon_w_px,
        mon_h_px,
        mon_w_mm,
        mon_h_mm,
    ) = get_workarea_and_metrics()
    min_x = float(area_x)
    min_y = float(area_y)
    max_x = float(max(area_x, area_x + area_w - canvas_size))
    max_y = float(max(area_y, area_y + area_h - canvas_size))
    active_border_enabled = bool(get_config_value(settings, "active_border_enabled"))
    left_max_x, top_max_y = (
        compute_active_border_limits(
            min_x,
            min_y,
            max_x,
            max_y,
            canvas_size,
            band_cm=float(get_config_value(settings, "active_border_band_cm")),
            monitor_width_px=mon_w_px,
            monitor_height_px=mon_h_px,
            monitor_width_mm=mon_w_mm,
            monitor_height_mm=mon_h_mm,
        )
        if active_border_enabled
        else (None, None)
    )

    activity_monitor = (
        UserActivityMonitor(
            idle_threshold_sec=float(get_config_value(settings, "idle_timeout_seconds"))
        )
        if active_border_enabled
        else None
    )
    initial_active = (
        activity_monitor.is_user_active() if activity_monitor is not None else False
    )
    if initial_active and left_max_x is not None and top_max_y is not None:
        start_x, start_y = pick_active_border_position(
            min_x, min_y, max_x, max_y, left_max_x, top_max_y
        )
    else:
        start_x = random.uniform(min_x, max_x)
        start_y = random.uniform(min_y, max_y)

    ctx = MotionContext(
        x=start_x,
        y=start_y,
        min_x=min_x,
        min_y=min_y,
        max_x=max_x,
        max_y=max_y,
        active_border_left_max_x=left_max_x,
        active_border_top_max_y=top_max_y,
    )
    director = BehaviorDirector(pokemon_name, ctx, config=settings)
    if initial_active:
        director.set_user_active(True)
    pointer_tracker = PointerTracker()

    is_wayland_session = bool(
        sys.platform.startswith("linux")
        and os.environ.get("DISPLAY")
        and (
            os.environ.get("WAYLAND_DISPLAY")
            or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
        )
    )
    use_wayland_motion_sensor = (
        is_wayland_session
        and not interactive
        and settings["interaction_enabled"]
        and settings["roaming_enabled"]
        and not settings["reduced_motion"]
        and bool(get_config_value(settings, "pointer_avoid_enabled"))
    )

    state = {
        "is_withdrawn": True,
        "alpha": 0.0,
        "frame_idx": 0,
        "frame_elapsed_ms": 0.0,
        "last_view": "front",
        "paused_by_interactive": False,
        "cursor_was_inside": False,
        "hover_poll_counter": 0,
        "activity_poll_counter": 0,
        "user_active": initial_active,
        "passthrough_override_ticks": 0,
        "closing": False,
        "loop_source": None,
        "pose": Pose(depth_scale=compute_depth_scale(ctx.y, min_y, max_y)),
    }

    image = Gtk.Image()
    image.set_halign(Gtk.Align.CENTER)
    image.set_valign(Gtk.Align.CENTER)
    image.set_opacity(0.0)

    close_btn = None
    if interactive:
        overlay = Gtk.Overlay()
        overlay.add(image)

        close_btn = Gtk.Button(label="×")
        close_btn.get_style_context().add_class("pokedeskbuddy-close")
        close_btn.set_halign(Gtk.Align.END)
        close_btn.set_valign(Gtk.Align.START)
        close_btn.set_no_show_all(True)
        close_btn.set_visible(False)
        overlay.add_overlay(close_btn)
        window.add(overlay)
    else:
        window.add(image)

    ball_canvas = composite_pose_image(
        ball_frames[0][0],
        Pose(view="front", facing_right=False),
        target_base=POKEBALL_SIZE,
        canvas_size=canvas_size,
    )
    ball_pixbuf = pil_to_pixbuf(ball_canvas, GdkPixbuf, GLib)
    image.set_from_pixbuf(ball_pixbuf)

    def frames_for_view(view: str):
        if view == "jump" and jump_frames is not None:
            return jump_frames
        if view == "dance" and dance_frames is not None:
            return dance_frames
        if view == "back":
            return back_frames
        return front_frames

    def render_current_frame(pose: Pose):
        if state["is_withdrawn"]:
            image.set_from_pixbuf(ball_pixbuf)
            return
        frames = frames_for_view(pose.view)
        if pose.view != state["last_view"]:
            state["frame_idx"] = state["frame_idx"] % len(frames)
            state["frame_elapsed_ms"] = 0.0
            state["last_view"] = pose.view
        frame_rgba, _dur = frames[state["frame_idx"] % len(frames)]
        canvas = composite_pose_image(
            frame_rgba, pose, target_base=base_sprite_size, canvas_size=canvas_size
        )
        image.set_from_pixbuf(pil_to_pixbuf(canvas, GdkPixbuf, GLib))

    def _scale_x11_pointer(raw_px, raw_py):
        """Map X11 root pointer coordinates into GDK logical coordinates on HiDPI screens."""
        if hasattr(pointer_tracker, "get_screen_size"):
            x11_size = pointer_tracker.get_screen_size()
            if (
                isinstance(x11_size, tuple)
                and len(x11_size) == 2
                and all(isinstance(v, (int, float)) and v > 0 for v in x11_size)
            ):
                gdk_w = screen.get_width() if hasattr(screen, "get_width") else None
                gdk_h = screen.get_height() if hasattr(screen, "get_height") else None
                if (
                    isinstance(gdk_w, (int, float))
                    and isinstance(gdk_h, (int, float))
                    and gdk_w > 0
                    and gdk_h > 0
                ):
                    return raw_px * (gdk_w / x11_size[0]), raw_py * (gdk_h / x11_size[1])
        return float(raw_px), float(raw_py)

    def apply_window_passthrough():
        gdk_win = window.get_window()
        if gdk_win is None:
            return False
        if hasattr(gdk_win, "set_shadow_width"):
            try:
                gdk_win.set_shadow_width(0, 0, 0, 0)
            except Exception:
                pass
        if not interactive:
            if use_wayland_motion_sensor and state["passthrough_override_ticks"] == 0:
                _restore_gdk_full_input_region(gdk_win)
                return apply_overlay_hints(
                    window_title,
                    click_through=False,
                    restore_input_shape=True,
                    no_focus=True,
                    always_on_top=True,
                    skip_taskbar=True,
                    sticky=True,
                )
            _apply_gdk_empty_input_region(gdk_win)
            return apply_overlay_hints(
                window_title,
                click_through=True,
                no_focus=True,
                always_on_top=True,
                skip_taskbar=True,
                sticky=True,
            )
        return apply_overlay_hints(
            window_title,
            click_through=False,
            no_focus=False,
            always_on_top=True,
            skip_taskbar=True,
            sticky=True,
        )

    def trigger_dodge_passthrough():
        if not use_wayland_motion_sensor:
            return
        was_sensor = state["passthrough_override_ticks"] == 0
        state["passthrough_override_ticks"] = 8  # ~400ms click-through while scurrying away
        if was_sensor:
            apply_window_passthrough()

    def check_passive_cursor_hover():
        """Detect cursor approaching or hovering over the pet passively (without blocking clicks)."""
        pos = pointer_tracker.get_position()
        if pos is None:
            return
        px, py = _scale_x11_pointer(pos[0], pos[1])
        margin = round(16 * (canvas_size / float(CANVAS_SIZE)))
        inside = (
            ctx.x + margin <= px <= ctx.x + canvas_size - margin
            and ctx.y + margin <= py <= ctx.y + canvas_size - margin
        )
        if inside and not state["cursor_was_inside"]:
            director.trigger_hover_play()
        state["cursor_was_inside"] = inside
        if director.evade_pointer(px, py, canvas_size=canvas_size):
            trigger_dodge_passthrough()

    def main_loop_tick():
        if state["closing"] or state["is_withdrawn"]:
            state["loop_source"] = None
            return False

        if use_wayland_motion_sensor and state["passthrough_override_ticks"] > 0:
            state["passthrough_override_ticks"] -= 1
            if state["passthrough_override_ticks"] == 0:
                apply_window_passthrough()

        # Passively check cursor proximity/hover every 100ms.
        state["hover_poll_counter"] += 1
        if state["hover_poll_counter"] >= 2:
            state["hover_poll_counter"] = 0
            if not interactive and settings["interaction_enabled"]:
                check_passive_cursor_hover()

        # Optional activity-aware border polling (disabled by default for full-screen roaming).
        if activity_monitor is not None:
            state["activity_poll_counter"] += 1
            if state["activity_poll_counter"] >= 5:
                state["activity_poll_counter"] = 0
                is_active = activity_monitor.is_user_active()
                if is_active != state["user_active"]:
                    state["user_active"] = is_active
                    director.set_user_active(is_active)

        if state["paused_by_interactive"]:
            # While hovered in interactive mode, still play the hover animation in place!
            pose = director.step()
            # Keep position pinned while user may click the close button or drag.
        else:
            prev_x, prev_y = round(ctx.x), round(ctx.y)
            pose = director.step()
            new_x, new_y = round(ctx.x), round(ctx.y)
            if new_x != prev_x or new_y != prev_y:
                window.move(new_x, new_y)

        state["pose"] = pose

        # Advance GIF frame proportional to current behavior's playback speed.
        frames = frames_for_view(pose.view)
        state["frame_idx"], state["frame_elapsed_ms"] = advance_sprite_frames(
            frames,
            state["frame_idx"],
            state["frame_elapsed_ms"],
            TICK_MS,
            pose.frame_speed,
            settings["animation_speed"],
        )

        render_current_frame(pose)
        return True

    def stop_main_loop():
        if state["loop_source"] is not None:
            GLib.source_remove(state["loop_source"])
            state["loop_source"] = None

    def fade_to(target_alpha, duration_ms, on_done=None):
        steps = max(1, duration_ms // 30)
        start_alpha = state["alpha"]
        step_idx = [0]

        def tick():
            step_idx[0] += 1
            t = min(1.0, step_idx[0] / steps)
            state["alpha"] = start_alpha + (target_alpha - start_alpha) * t
            image.set_opacity(state["alpha"])
            if t >= 1.0:
                if on_done:
                    on_done()
                return False
            return True

        GLib.timeout_add(30, tick)

    def release_pokemon():
        def after_ball_in():
            GLib.timeout_add(
                240,
                lambda: (fade_to(0.0, 220, show_pet), False)[1],
            )

        def show_pet():
            state["is_withdrawn"] = False
            state["frame_idx"] = 0
            state["frame_elapsed_ms"] = 0.0
            director.pick_next_behavior()
            render_current_frame(state["pose"])
            fade_to(1.0, 280, start_pet_activity)

        def start_pet_activity():
            stop_main_loop()
            state["loop_source"] = GLib.timeout_add(TICK_MS, main_loop_tick)
            apply_window_passthrough()

        fade_to(1.0, 220, after_ball_in)

    def withdraw_pokemon(on_done=None):
        stop_main_loop()

        def show_ball():
            state["is_withdrawn"] = True
            image.set_from_pixbuf(ball_pixbuf)
            fade_to(1.0, 240, on_done)

        fade_to(0.0, 240, show_ball)

    def close_pet():
        if state["closing"]:
            return
        state["closing"] = True
        stop_main_loop()
        if close_btn is not None:
            close_btn.set_visible(False)
        fade_to(0.0, 200, Gtk.main_quit)

    def toggle_pokeball():
        if state["closing"]:
            return
        if state["is_withdrawn"]:
            release_pokemon()
        else:
            withdraw_pokemon()

    if interactive:
        window.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.ENTER_NOTIFY_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        close_btn.connect("clicked", lambda _b: close_pet())

        def on_enter(_w, _e):
            state["paused_by_interactive"] = True
            director.trigger_hover_play()
            if not state["closing"]:
                close_btn.set_visible(True)
            return False

        def on_leave(_w, event):
            if event.detail == Gdk.NotifyType.INFERIOR:
                return False
            state["paused_by_interactive"] = False
            close_btn.set_visible(False)
            pos_x, pos_y = window.get_position()
            ctx.x, ctx.y = float(pos_x), float(pos_y)
            return False

        def on_button_press(_w, event):
            if event.button == 3:
                close_pet()
                return True
            if event.button == 1:
                if event.type == Gdk.EventType._2BUTTON_PRESS:
                    toggle_pokeball()
                    return True
                window.begin_move_drag(
                    event.button, int(event.x_root), int(event.y_root), event.time
                )
                return True
            return False

        window.connect("enter-notify-event", on_enter)
        window.connect("leave-notify-event", on_leave)
        window.connect("button-press-event", on_button_press)
    elif use_wayland_motion_sensor:
        window.add_events(Gdk.EventMask.POINTER_MOTION_MASK)

        def on_pointer_motion(_w, event):
            if state["closing"] or state["is_withdrawn"]:
                return False
            px, py = float(event.x_root), float(event.y_root)
            if director.evade_pointer(px, py, canvas_size=canvas_size):
                trigger_dodge_passthrough()
                prev_x, prev_y = round(ctx.x), round(ctx.y)
                pose = director.step()
                state["pose"] = pose
                new_x, new_y = round(ctx.x), round(ctx.y)
                if new_x != prev_x or new_y != prev_y:
                    window.move(new_x, new_y)
                render_current_frame(pose)
            return False

        window.connect("motion-notify-event", on_pointer_motion)

    window.connect("realize", lambda _w: apply_window_passthrough())
    window.connect("map-event", lambda _w, _e: (apply_window_passthrough(), False)[1])
    window.connect("destroy", lambda _w: Gtk.main_quit())

    def on_signal(_signum, _frame):
        GLib.idle_add(Gtk.main_quit)

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    window.move(round(ctx.x), round(ctx.y))
    window.show_all()
    apply_window_passthrough()

    retries = [0]

    def ensure_overlay_applied():
        if state["closing"]:
            return False
        retries[0] += 1
        if apply_window_passthrough() or retries[0] >= 25:
            return False
        return True

    GLib.timeout_add(120, ensure_overlay_applied)
    release_pokemon()
    try:
        Gtk.main()
    finally:
        pointer_tracker.close()
        if activity_monitor is not None:
            activity_monitor.close()


def parse_args():
    parser = argparse.ArgumentParser(description="Launch a Pokemon desktop buddy.")
    prog_name = os.path.basename(sys.argv[0].replace("\\", "/"))
    command_pokemon = COMMAND_POKEMON.get(prog_name)
    if command_pokemon is None:
        prog_stem = os.path.splitext(prog_name)[0].lower()
        command_pokemon = COMMAND_POKEMON.get(prog_stem)
    parser.add_argument(
        "pokemon",
        nargs="?",
        default=None,
        choices=POKEMON,
        help="Desktop buddy to launch (default: inferred from the command, or ironman)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="launch one widget for every available Pokemon",
    )
    parser.add_argument(
        "--interactive",
        action="store_true",
        help="enable mouse dragging, hover-pause, double-click Poke Ball toggle, and close button (disables click-through)",
    )
    parser.add_argument(
        "--stop",
        action="store_true",
        help="stop running Pokemon buddies (pass a name to stop just one, or omit for all)",
    )
    parser.add_argument(
        "--check-assets",
        action="store_true",
        help="validate the bundled GIF and PNG files and exit without launching a pet",
    )
    parser.add_argument(
        "--list-pets",
        action="store_true",
        help="list available Pokemon names and exit",
    )
    parser.add_argument(
        "--count",
        action="store_true",
        help="print the number of available pets with --list-pets",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="output the --list-pets catalog or --check-assets report as JSON",
    )
    parser.add_argument("--config", metavar="PATH", default=None, help="path to the pet configuration file")
    parser.add_argument("--co", dest="count", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.count and args.json:
        parser.error("--count cannot be combined with --json")
    if args.count and not args.list_pets:
        parser.error("--count requires --list-pets")
    if args.json and not (args.list_pets or args.check_assets):
        parser.error("--json requires --list-pets or --check-assets")
    if args.list_pets and (
        args.pokemon or args.all or args.interactive or args.stop or args.check_assets
    ):
        parser.error(
            "--list-pets cannot be combined with a Pokemon name, --all, "
            "--interactive, --stop, or --check-assets"
        )
    if args.check_assets and (args.pokemon or args.all or args.interactive or args.stop):
        parser.error("--check-assets cannot be combined with a Pokemon name, --all, --interactive, or --stop")
    args.command_pokemon = command_pokemon
    args.resolved_pokemon = args.pokemon or command_pokemon or "ironman"
    return args


def launch_all(interactive=False, *, config_path=None):
    executable = sys.executable
    popen_kwargs = {}
    if sys.platform == "win32":
        pythonw = os.path.join(os.path.dirname(executable), "pythonw.exe")
        if os.path.basename(executable).lower() == "python.exe" and os.path.isfile(pythonw):
            executable = pythonw
        create_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if create_no_window:
            popen_kwargs["creationflags"] = create_no_window
    command = [executable, os.path.abspath(__file__)]
    extra_flags = ["--interactive"] if interactive else []
    if config_path is not None:
        extra_flags.extend(["--config", config_path])
    for pokemon_name in POKEMON:
        subprocess.Popen(command + [pokemon_name] + extra_flags, **popen_kwargs)


def main():
    args = parse_args()
    if args.list_pets:
        if args.count:
            print(len(POKEMON))
        elif args.json:
            import json

            print(json.dumps(sorted(POKEMON)))
        else:
            for pokemon_name in sorted(POKEMON):
                print(pokemon_name)
        return 0
    if args.check_assets:
        return check_assets(json_output=args.json)
    if args.stop:
        target = None if args.all else (args.pokemon or args.command_pokemon)
        count = stop_running_pets(target)
        label = target or "all"
        print(f"Stopped {count} Poke-DeskBuddy instance(s) ({label}).")
        return 0

    if sys.platform not in ("darwin", "win32") and not sys.platform.startswith("linux"):
        print(
            f"Unsupported platform: {sys.platform} (supported: Linux, macOS, Windows)",
            file=sys.stderr,
        )
        return 1

    from pet_config import default_config_path, load_config

    path = os.path.abspath(args.config) if args.config is not None else default_config_path()
    try:
        config = load_config(path)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Could not load pet configuration {path}: {exc}", file=sys.stderr)
        return 1

    if args.all:
        launch_all(interactive=args.interactive, config_path=path)
        return 0

    register_pid_file(args.resolved_pokemon)
    canvas_size, base_sprite_size = get_widget_dimensions(args.resolved_pokemon)
    if sys.platform == "darwin":
        from mac_overlay import run_mac_pet_window

        run_mac_pet_window(
            args.resolved_pokemon,
            interactive=args.interactive,
            assets_dir=os.path.join(get_project_dir(), "assets"),
            pokemon_map=POKEMON,
            canvas_size=canvas_size,
            base_sprite_size=base_sprite_size,
            pokeball_size=POKEBALL_SIZE,
            load_pil_frames=load_pil_frames,
            composite_pose_image=composite_pose_image,
            config=config,
        )
    elif sys.platform == "win32":
        from win_overlay import run_win_pet_window

        run_win_pet_window(
            args.resolved_pokemon,
            interactive=args.interactive,
            assets_dir=os.path.join(get_project_dir(), "assets"),
            pokemon_map=POKEMON,
            canvas_size=canvas_size,
            base_sprite_size=base_sprite_size,
            pokeball_size=POKEBALL_SIZE,
            load_pil_frames=load_pil_frames,
            composite_pose_image=composite_pose_image,
            config=config,
        )
    else:
        run_pet_window(args.resolved_pokemon, interactive=args.interactive, config=config)
    return 0


if __name__ == "__main__":
    sys.exit(main())
