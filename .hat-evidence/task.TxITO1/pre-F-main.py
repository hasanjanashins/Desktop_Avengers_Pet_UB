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
    "pikachu": ("pikachu.gif", "pikachu_back.gif"),
    "bulbasaur": ("bulbasaur.gif", "bulbasaur_back.gif"),
    "charmander": ("charmander.gif", "charmander_back.gif"),
    "jigglypuff": ("jigglypuff.gif", "jigglypuff_back.gif"),
    "psyduck": ("psyduck.gif", "psyduck_back.gif"),
    "snorlax": ("snorlax.gif", "snorlax_back.gif"),
}
POKEBALL_FILE = "poke-ball.png"

# Keep these command names as requested, including their spelling.
COMMAND_POKEMON = {
    "spawn-pikachu": "pikachu",
    "spawn-jigglypuff": "jigglypuff",
    "spawn-bulbasaur": "bulbasaur",
    "spawn-charmander": "charmander",
    "spawn-psyduck": "psyduck",
    "spawn-snorlax": "snorlax",
    "spawn-snoarlax": "snorlax",
    "spwan-pikachu": "pikachu",
    "spwan-giglipuff": "jigglypuff",
    "spwan-bulbasaur": "bulbasaur",
    "spwan-charmender": "charmander",
    "spwan-psyduck": "psyduck",
    "spwan-snorlax": "snorlax",
    "spwan-snoarlax": "snorlax",
}

CANVAS_SIZE = 128
BASE_SPRITE_SIZE = 76
POKEBALL_SIZE = 44
TICK_MS = 50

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


def stop_running_pets(target_pokemon=None):
    """Stop running PokeDeskBuddy instances cleanly (all or one Pokemon)."""
    from x11_overlay import find_descendant_pids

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


def composite_pose_image(frame_rgba, pose: "Pose", target_base=BASE_SPRITE_SIZE):
    """Composite a sprite frame with 3D depth scaling, walk bounce, tilt & emotes.

    Gen V front sprites naturally face left; back sprites naturally face right.
    """
    from PIL import Image
    from pet_animations import draw_pixel_emote

    needs_flip = (pose.view == "front" and pose.facing_right) or (
        pose.view == "back" and not pose.facing_right
    )
    img = (
        frame_rgba.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        if needs_flip
        else frame_rgba
    )

    fw, fh = img.size
    base_scale = min(target_base / fw, target_base / fh) * pose.depth_scale
    nw = max(4, min(CANVAS_SIZE - 8, round(fw * base_scale * pose.scale_x)))
    nh = max(4, min(CANVAS_SIZE - 8, round(fh * base_scale * pose.scale_y)))
    scaled = img.resize((nw, nh), Image.Resampling.NEAREST)

    if abs(pose.tilt_deg) >= 1.0:
        scaled = scaled.rotate(
            -pose.tilt_deg,
            resample=Image.Resampling.NEAREST,
            expand=True,
        )

    sw, sh = scaled.size
    canvas = Image.new("RGBA", (CANVAS_SIZE, CANVAS_SIZE), (0, 0, 0, 0))
    # Anchor feet near the bottom of the canvas so squash/stretch stays grounded
    # and hops rise smoothly upward without clipping.
    ground_y = CANVAS_SIZE - 14
    paste_x = round((CANVAS_SIZE - sw) / 2.0 + pose.offset_x)
    paste_y = round(ground_y - sh + pose.offset_y)
    paste_x = max(0, min(CANVAS_SIZE - sw, paste_x))
    paste_y = max(0, min(CANVAS_SIZE - sh, paste_y))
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
    from pet_animations import (
        BehaviorDirector,
        MotionContext,
        Pose,
        advance_sprite_frames,
        compute_depth_scale,
    )
    from pet_config import default_config
    from x11_overlay import PointerTracker, apply_overlay_hints

    settings = default_config() if config is None else config
    interactive = interactive and settings["interaction_enabled"]

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

    assets_dir = os.path.join(get_project_dir(), "assets")
    front_file, back_file = POKEMON[pokemon_name]
    front_frames = load_pil_frames(os.path.join(assets_dir, front_file))
    back_path = os.path.join(assets_dir, back_file)
    back_frames = (
        load_pil_frames(back_path) if os.path.isfile(back_path) else front_frames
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
    window.set_default_size(CANVAS_SIZE, CANVAS_SIZE)
    window.set_size_request(CANVAS_SIZE, CANVAS_SIZE)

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

    def get_workarea():
        display = Gdk.Display.get_default()
        if display is not None:
            monitor = display.get_primary_monitor() or display.get_monitor(0)
            if monitor is not None:
                geo = monitor.get_workarea()
                if geo.width > 0 and geo.height > 0:
                    return geo.x, geo.y, geo.width, geo.height
        return get_xrandr_desktop_size()

    area_x, area_y, area_w, area_h = get_workarea()
    min_x = float(area_x)
    min_y = float(area_y)
    max_x = float(max(area_x, area_x + area_w - CANVAS_SIZE))
    max_y = float(max(area_y, area_y + area_h - CANVAS_SIZE))

    ctx = MotionContext(
        x=random.uniform(min_x, max_x),
        y=random.uniform(min_y, max_y),
        min_x=min_x,
        min_y=min_y,
        max_x=max_x,
        max_y=max_y,
    )
    director = BehaviorDirector(pokemon_name, ctx, config=settings)
    pointer_tracker = PointerTracker()

    state = {
        "is_withdrawn": True,
        "alpha": 0.0,
        "frame_idx": 0,
        "frame_elapsed_ms": 0.0,
        "last_view": "front",
        "paused_by_interactive": False,
        "cursor_was_inside": False,
        "hover_poll_counter": 0,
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
        ball_frames[0][0], Pose(view="front", facing_right=False), target_base=POKEBALL_SIZE
    )
    ball_pixbuf = pil_to_pixbuf(ball_canvas, GdkPixbuf, GLib)
    image.set_from_pixbuf(ball_pixbuf)

    def render_current_frame(pose: Pose):
        if state["is_withdrawn"]:
            image.set_from_pixbuf(ball_pixbuf)
            return
        frames = back_frames if pose.view == "back" else front_frames
        if pose.view != state["last_view"]:
            state["frame_idx"] = state["frame_idx"] % len(frames)
            state["frame_elapsed_ms"] = 0.0
            state["last_view"] = pose.view
        frame_rgba, _dur = frames[state["frame_idx"] % len(frames)]
        canvas = composite_pose_image(frame_rgba, pose, target_base=BASE_SPRITE_SIZE)
        image.set_from_pixbuf(pil_to_pixbuf(canvas, GdkPixbuf, GLib))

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

    def check_passive_cursor_hover():
        """Detect cursor hovering over the pet passively (without blocking clicks)."""
        pos = pointer_tracker.get_position()
        if pos is None:
            return
        px, py = pos
        margin = 16
        inside = (
            ctx.x + margin <= px <= ctx.x + CANVAS_SIZE - margin
            and ctx.y + margin <= py <= ctx.y + CANVAS_SIZE - margin
        )
        if inside and not state["cursor_was_inside"]:
            director.trigger_hover_play()
        state["cursor_was_inside"] = inside

    def main_loop_tick():
        if state["closing"] or state["is_withdrawn"]:
            state["loop_source"] = None
            return False

        # Passively check if cursor hovered over the pet every 150ms.
        state["hover_poll_counter"] += 1
        if state["hover_poll_counter"] >= 3:
            state["hover_poll_counter"] = 0
            if not interactive and settings["interaction_enabled"]:
                check_passive_cursor_hover()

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
        frames = back_frames if pose.view == "back" else front_frames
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


def parse_args():
    parser = argparse.ArgumentParser(description="Launch a Pokemon desktop buddy.")
    command_pokemon = COMMAND_POKEMON.get(os.path.basename(sys.argv[0]))
    parser.add_argument(
        "pokemon",
        nargs="?",
        default=None,
        choices=POKEMON,
        help="Pokemon to launch (default: inferred from the command, or pikachu)",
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
    args.resolved_pokemon = args.pokemon or command_pokemon or "pikachu"
    return args


def launch_all(interactive=False):
    command = [sys.executable, os.path.abspath(__file__)]
    extra_flags = ["--interactive"] if interactive else []
    for pokemon_name in POKEMON:
        subprocess.Popen(command + [pokemon_name] + extra_flags)


if __name__ == "__main__":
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
        sys.exit(0)
    if args.check_assets:
        sys.exit(check_assets(json_output=args.json))
    if args.stop:
        target = None if args.all else (args.pokemon or args.command_pokemon)
        count = stop_running_pets(target)
        label = target or "all"
        print(f"Stopped {count} Poke-DeskBuddy instance(s) ({label}).")
    elif args.all:
        launch_all(interactive=args.interactive)
    else:
        register_pid_file(args.resolved_pokemon)
        if sys.platform == "darwin":
            from mac_overlay import run_mac_pet_window

            run_mac_pet_window(
                args.resolved_pokemon,
                interactive=args.interactive,
                assets_dir=os.path.join(get_project_dir(), "assets"),
                pokemon_map=POKEMON,
                canvas_size=CANVAS_SIZE,
                base_sprite_size=BASE_SPRITE_SIZE,
                pokeball_size=POKEBALL_SIZE,
                load_pil_frames=load_pil_frames,
                composite_pose_image=composite_pose_image,
            )
        elif sys.platform.startswith("linux"):
            run_pet_window(args.resolved_pokemon, interactive=args.interactive)
        else:
            sys.exit(f"Unsupported platform: {sys.platform} (supported: Linux, macOS)")
