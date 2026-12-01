"""Native Windows (Win32 layered window) transparent desktop pet overlay backend.

Uses only Python's standard-library ``ctypes`` (user32 / gdi32 / kernel32) plus
Pillow with a borderless, shadowless, 32-bit per-pixel alpha layered window
(``WS_EX_LAYERED`` + ``UpdateLayeredWindow``) so ONLY the animated sprite and
anti-aliased cartoon effects float above other apps:
  - True 32-bit premultiplied BGRA per-pixel transparency (no chroma-key halos)
  - Always on top (``WS_EX_TOPMOST``)
  - Hidden from Taskbar and Alt+Tab (``WS_EX_TOOLWINDOW``)
  - Never steals focus (``WS_EX_NOACTIVATE`` + ``SW_SHOWNOACTIVATE``)
  - 100% click-through & scroll-through by default (``WS_EX_TRANSPARENT``)
  - Passive cursor avoidance & hover reactions via ``GetCursorPos``
  - Activity-aware 5 cm top/left border mode via ``GetLastInputInfo``
  - Optional ``--interactive`` mode (drag, hover-pause, double-click Poke Ball,
    right-click or red ``×`` close badge)
"""

from __future__ import annotations

import ctypes
import math
import os
import random
import signal
import sys
from ctypes import POINTER, Structure, byref, c_int, c_long, c_size_t, c_ssize_t, c_uint, c_uint16, c_uint32, c_void_p, c_wchar_p
from typing import Optional, Tuple

from PIL import Image, ImageDraw

from activity_monitor import (
    UserActivityMonitor,
    compute_active_border_limits,
    get_windows_display_size_mm,
)
from pet_animations import (
    BehaviorDirector,
    MotionContext,
    Pose,
    advance_sprite_frames,
    compute_depth_scale,
    pick_active_border_position,
)

TICK_MS = 50

# Win32 constants
_CS_HREDRAW = 0x0002
_CS_VREDRAW = 0x0001
_CS_DBLCLKS = 0x0008

_WS_POPUP = 0x80000000
_WS_VISIBLE = 0x10000000

_WS_EX_TOPMOST = 0x00000008
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_LAYERED = 0x00080000
_WS_EX_NOACTIVATE = 0x08000000

_SW_SHOWNOACTIVATE = 4
_SW_SHOWNORMAL = 1

_WM_DESTROY = 0x0002
_WM_CLOSE = 0x0010
_WM_NCLBUTTONDOWN = 0x00A1
_WM_TIMER = 0x0113
_WM_MOUSEMOVE = 0x0200
_WM_LBUTTONDOWN = 0x0201
_WM_LBUTTONDBLCLK = 0x0203
_WM_RBUTTONUP = 0x0205
_WM_MOUSELEAVE = 0x02A3

_HTCAPTION = 2
_TME_LEAVE = 0x00000002

_ULW_ALPHA = 0x00000002
_AC_SRC_OVER = 0x00
_AC_SRC_ALPHA = 0x01
_DIB_RGB_COLORS = 0
_BI_RGB = 0

_SPI_GETWORKAREA = 0x0030
_SM_CXSCREEN = 0
_SM_CYSCREEN = 1
_IDC_ARROW = 32512
_TIMER_ID = 1


def pil_rgba_to_premultiplied_bgra(canvas: Image.Image, alpha_scale: float = 1.0) -> bytes:
    """Convert an RGBA PIL Image to top-down 32-bit premultiplied BGRA bytes for UpdateLayeredWindow."""
    rgba = canvas if canvas.mode == "RGBA" else canvas.convert("RGBA")
    r, g, b, a = rgba.split()
    clamped = max(0.0, min(1.0, float(alpha_scale)))
    if clamped < 0.999:
        a = a.point(lambda v: int(round(v * clamped)))
    # Premultiply RGB by alpha in fast C-level Pillow paste over solid black.
    premul = Image.new("RGB", rgba.size, (0, 0, 0))
    premul.paste(Image.merge("RGB", (r, g, b)), mask=a)
    pr, pg, pb = premul.split()
    return Image.merge("RGBA", (pb, pg, pr, a)).tobytes()


def draw_interactive_close_badge(canvas: Image.Image, close_cx: float, close_cy: float, close_r: float) -> Image.Image:
    """Return a copy of `canvas` with a smooth red circular close badge in the top-right corner."""
    out = canvas.copy()
    w, h = out.size
    S = 4
    badge = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(badge, "RGBA")
    draw.ellipse(
        ((close_cx - close_r) * S, (close_cy - close_r) * S, (close_cx + close_r) * S, (close_cy + close_r) * S),
        fill=(235, 60, 72, 235),
        outline=(255, 255, 255, 220),
        width=max(1, int(round(1.2 * S))),
    )
    d = close_r * 0.42
    lw = max(2, int(round(2.0 * S)))
    draw.line(
        [((close_cx - d) * S, (close_cy - d) * S), ((close_cx + d) * S, (close_cy + d) * S)],
        fill=(255, 255, 255, 255),
        width=lw,
    )
    draw.line(
        [((close_cx - d) * S, (close_cy + d) * S), ((close_cx + d) * S, (close_cy - d) * S)],
        fill=(255, 255, 255, 255),
        width=lw,
    )
    out.alpha_composite(badge.resize((w, h), Image.Resampling.LANCZOS))
    return out


class _POINT(Structure):
    _fields_ = [("x", c_long), ("y", c_long)]


class _SIZE(Structure):
    _fields_ = [("cx", c_long), ("cy", c_long)]


class _RECT(Structure):
    _fields_ = [("left", c_long), ("top", c_long), ("right", c_long), ("bottom", c_long)]


class _MSG(Structure):
    _fields_ = [
        ("hwnd", c_void_p),
        ("message", c_uint),
        ("wParam", c_size_t),
        ("lParam", c_ssize_t),
        ("time", c_uint32),
        ("pt", _POINT),
    ]


class _BLENDFUNCTION(Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


class _BITMAPINFOHEADER(Structure):
    _fields_ = [
        ("biSize", c_uint32),
        ("biWidth", c_long),
        ("biHeight", c_long),
        ("biPlanes", c_uint16),
        ("biBitCount", c_uint16),
        ("biCompression", c_uint32),
        ("biSizeImage", c_uint32),
        ("biXPelsPerMeter", c_long),
        ("biYPelsPerMeter", c_long),
        ("biClrUsed", c_uint32),
        ("biClrImportant", c_uint32),
    ]


class _BITMAPINFO(Structure):
    _fields_ = [
        ("bmiHeader", _BITMAPINFOHEADER),
        ("bmiColors", c_uint32 * 3),
    ]


class _TRACKMOUSEEVENT(Structure):
    _fields_ = [
        ("cbSize", c_uint32),
        ("dwFlags", c_uint32),
        ("hwndTrack", c_void_p),
        ("dwHoverTime", c_uint32),
    ]


def _enable_windows_dpi_awareness(user32) -> None:
    """Enable per-monitor DPI awareness on Windows 10/11 so coordinates match desktop pixels."""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = (DPI_AWARENESS_CONTEXT)-4
        user32.SetProcessDpiAwarenessContext.argtypes = [c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = c_int
        if user32.SetProcessDpiAwarenessContext(c_void_p(-4 & ((1 << (ctypes.sizeof(c_void_p) * 8)) - 1))):
            return
    except Exception:
        pass
    try:
        user32.SetProcessDPIAware.argtypes = []
        user32.SetProcessDPIAware.restype = c_int
        user32.SetProcessDPIAware()
    except Exception:
        pass


def _get_windows_workarea(user32) -> Tuple[int, int, int, int, int, int]:
    """Return (area_x, area_y, area_w, area_h, screen_w, screen_h)."""
    rect = _RECT()
    screen_w = int(user32.GetSystemMetrics(_SM_CXSCREEN)) or 1920
    screen_h = int(user32.GetSystemMetrics(_SM_CYSCREEN)) or 1080
    if user32.SystemParametersInfoW(_SPI_GETWORKAREA, 0, byref(rect), 0):
        aw = max(1, int(rect.right - rect.left))
        ah = max(1, int(rect.bottom - rect.top))
        return int(rect.left), int(rect.top), aw, ah, screen_w, screen_h
    return 0, 0, screen_w, screen_h, screen_w, screen_h


def run_win_pet_window(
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
    config=None,
):
    """Launch a native 32-bit per-pixel transparent desktop pet overlay on Windows."""
    if sys.platform != "win32":
        raise RuntimeError("win_overlay.run_win_pet_window requires Windows (win32)")

    from pet_config import default_config, get_config_value

    settings = default_config() if config is None else config
    interactive = interactive and settings["interaction_enabled"]

    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    gdi32 = ctypes.windll.gdi32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

    _WNDPROC = ctypes.WINFUNCTYPE(c_ssize_t, c_void_p, c_uint, c_size_t, c_ssize_t)

    class _WNDCLASSEXW(Structure):
        _fields_ = [
            ("cbSize", c_uint),
            ("style", c_uint),
            ("lpfnWndProc", _WNDPROC),
            ("cbClsExtra", c_int),
            ("cbWndExtra", c_int),
            ("hInstance", c_void_p),
            ("hIcon", c_void_p),
            ("hCursor", c_void_p),
            ("hbrBackground", c_void_p),
            ("lpszMenuName", c_wchar_p),
            ("lpszClassName", c_wchar_p),
            ("hIconSm", c_void_p),
        ]

    # Configure explicit 64-bit safe signatures.
    kernel32.GetModuleHandleW.argtypes = [c_wchar_p]
    kernel32.GetModuleHandleW.restype = c_void_p

    user32.LoadCursorW.argtypes = [c_void_p, c_void_p]
    user32.LoadCursorW.restype = c_void_p
    user32.RegisterClassExW.argtypes = [POINTER(_WNDCLASSEXW)]
    user32.RegisterClassExW.restype = c_uint16
    user32.UnregisterClassW.argtypes = [c_wchar_p, c_void_p]
    user32.UnregisterClassW.restype = c_int
    user32.CreateWindowExW.argtypes = [
        c_uint32, c_wchar_p, c_wchar_p, c_uint32,
        c_int, c_int, c_int, c_int,
        c_void_p, c_void_p, c_void_p, c_void_p,
    ]
    user32.CreateWindowExW.restype = c_void_p
    user32.DefWindowProcW.argtypes = [c_void_p, c_uint, c_size_t, c_ssize_t]
    user32.DefWindowProcW.restype = c_ssize_t
    user32.ShowWindow.argtypes = [c_void_p, c_int]
    user32.ShowWindow.restype = c_int
    user32.DestroyWindow.argtypes = [c_void_p]
    user32.DestroyWindow.restype = c_int
    user32.PostQuitMessage.argtypes = [c_int]
    user32.PostQuitMessage.restype = None
    user32.SetTimer.argtypes = [c_void_p, c_size_t, c_uint, c_void_p]
    user32.SetTimer.restype = c_size_t
    user32.KillTimer.argtypes = [c_void_p, c_size_t]
    user32.KillTimer.restype = c_int
    user32.GetMessageW.argtypes = [POINTER(_MSG), c_void_p, c_uint, c_uint]
    user32.GetMessageW.restype = c_int
    user32.TranslateMessage.argtypes = [POINTER(_MSG)]
    user32.TranslateMessage.restype = c_int
    user32.DispatchMessageW.argtypes = [POINTER(_MSG)]
    user32.DispatchMessageW.restype = c_ssize_t
    user32.GetCursorPos.argtypes = [POINTER(_POINT)]
    user32.GetCursorPos.restype = c_int
    user32.GetWindowRect.argtypes = [c_void_p, POINTER(_RECT)]
    user32.GetWindowRect.restype = c_int
    user32.ReleaseCapture.argtypes = []
    user32.ReleaseCapture.restype = c_int
    user32.SendMessageW.argtypes = [c_void_p, c_uint, c_size_t, c_ssize_t]
    user32.SendMessageW.restype = c_ssize_t
    user32.TrackMouseEvent.argtypes = [POINTER(_TRACKMOUSEEVENT)]
    user32.TrackMouseEvent.restype = c_int
    user32.SystemParametersInfoW.argtypes = [c_uint, c_uint, c_void_p, c_uint]
    user32.SystemParametersInfoW.restype = c_int
    user32.GetSystemMetrics.argtypes = [c_int]
    user32.GetSystemMetrics.restype = c_int
    user32.GetDC.argtypes = [c_void_p]
    user32.GetDC.restype = c_void_p
    user32.ReleaseDC.argtypes = [c_void_p, c_void_p]
    user32.ReleaseDC.restype = c_int
    user32.UpdateLayeredWindow.argtypes = [
        c_void_p, c_void_p, POINTER(_POINT), POINTER(_SIZE),
        c_void_p, POINTER(_POINT), c_uint32, POINTER(_BLENDFUNCTION), c_uint32,
    ]
    user32.UpdateLayeredWindow.restype = c_int

    gdi32.CreateCompatibleDC.argtypes = [c_void_p]
    gdi32.CreateCompatibleDC.restype = c_void_p
    gdi32.DeleteDC.argtypes = [c_void_p]
    gdi32.DeleteDC.restype = c_int
    gdi32.CreateDIBSection.argtypes = [
        c_void_p, POINTER(_BITMAPINFO), c_uint, POINTER(c_void_p), c_void_p, c_uint32,
    ]
    gdi32.CreateDIBSection.restype = c_void_p
    gdi32.SelectObject.argtypes = [c_void_p, c_void_p]
    gdi32.SelectObject.restype = c_void_p
    gdi32.DeleteObject.argtypes = [c_void_p]
    gdi32.DeleteObject.restype = c_int

    _enable_windows_dpi_awareness(user32)

    # Load sprite frames
    sprite_entry = pokemon_map[pokemon_name]
    front_file, back_file = sprite_entry[0], sprite_entry[1]
    dance_file = sprite_entry[2] if len(sprite_entry) > 2 else None
    jump_file = sprite_entry[3] if len(sprite_entry) > 3 else None
    front_frames = load_pil_frames(os.path.join(assets_dir, front_file))
    back_path = os.path.join(assets_dir, back_file)
    back_frames = load_pil_frames(back_path) if os.path.isfile(back_path) else front_frames
    dance_path = os.path.join(assets_dir, dance_file) if dance_file else None
    dance_frames = load_pil_frames(dance_path) if dance_path and os.path.isfile(dance_path) else None
    jump_path = os.path.join(assets_dir, jump_file) if jump_file else None
    jump_frames = load_pil_frames(jump_path) if jump_path and os.path.isfile(jump_path) else None
    ball_frames = load_pil_frames(os.path.join(assets_dir, "poke-ball.png"))

    area_x, area_y, area_w, area_h, screen_w, screen_h = _get_windows_workarea(user32)
    size_mm = get_windows_display_size_mm()
    mon_w_mm = size_mm[0] if size_mm else None
    mon_h_mm = size_mm[1] if size_mm else None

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
            monitor_width_px=float(screen_w),
            monitor_height_px=float(screen_h),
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

    ball_canvas = composite_pose_image(
        ball_frames[0][0],
        Pose(view="front", facing_right=False),
        target_base=pokeball_size,
        canvas_size=canvas_size,
    )

    close_cx = canvas_size - 14.0
    close_cy = 14.0
    close_r = 10.0

    state = {
        "phase": "ball_fade_in",
        "phase_ticks": 0,
        "alpha": 0.0,
        "is_withdrawn": True,
        "frame_idx": 0,
        "frame_elapsed_ms": 0.0,
        "last_view": "front",
        "hovered": False,
        "tracking_leave": False,
        "cursor_was_inside": False,
        "hover_poll_counter": 0,
        "activity_poll_counter": 0,
        "user_active": initial_active,
        "stop_requested": False,
        "pose": Pose(depth_scale=compute_depth_scale(ctx.y, min_y, max_y)),
        "current_canvas": ball_canvas,
    }

    # Persistent reusable GDI DIB for flicker-free UpdateLayeredWindow frames
    screen_dc = user32.GetDC(None)
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    bmi = _BITMAPINFO()
    bmi.bmiHeader.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
    bmi.bmiHeader.biWidth = canvas_size
    bmi.bmiHeader.biHeight = -canvas_size  # top-down DIB
    bmi.bmiHeader.biPlanes = 1
    bmi.bmiHeader.biBitCount = 32
    bmi.bmiHeader.biCompression = _BI_RGB
    dib_bits = c_void_p()
    hbitmap = gdi32.CreateDIBSection(mem_dc, byref(bmi), _DIB_RGB_COLORS, byref(dib_bits), None, 0)
    old_bitmap = gdi32.SelectObject(mem_dc, hbitmap)
    user32.ReleaseDC(None, screen_dc)

    win_size = _SIZE(canvas_size, canvas_size)
    src_pt = _POINT(0, 0)
    blend = _BLENDFUNCTION(_AC_SRC_OVER, 0, 255, _AC_SRC_ALPHA)
    hwnd_holder: list[Optional[int]] = [None]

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
            state["current_canvas"] = ball_canvas
            return
        frames = frames_for_view(pose.view)
        if pose.view != state["last_view"]:
            state["frame_idx"] = state["frame_idx"] % len(frames)
            state["frame_elapsed_ms"] = 0.0
            state["last_view"] = pose.view
        frame_rgba, _ = frames[state["frame_idx"] % len(frames)]
        state["current_canvas"] = composite_pose_image(
            frame_rgba, pose, target_base=base_sprite_size, canvas_size=canvas_size
        )

    def present_window():
        hwnd = hwnd_holder[0]
        if not hwnd or not dib_bits.value:
            return
        img = state["current_canvas"]
        if interactive and state["hovered"] and state["phase"] != "closing":
            img = draw_interactive_close_badge(img, close_cx, close_cy, close_r)
        bgra = pil_rgba_to_premultiplied_bgra(img, state["alpha"])
        ctypes.memmove(dib_bits.value, bgra, len(bgra))
        dst_pt = _POINT(round(ctx.x), round(ctx.y))
        user32.UpdateLayeredWindow(
            hwnd,
            None,
            byref(dst_pt),
            byref(win_size),
            mem_dc,
            byref(src_pt),
            0,
            byref(blend),
            _ULW_ALPHA,
        )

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

    def on_tick(hwnd):
        if state["stop_requested"] and state["phase"] != "closing":
            request_close()

        phase = state["phase"]
        state["phase_ticks"] += 1

        if phase == "ball_fade_in":
            state["alpha"] = min(1.0, state["phase_ticks"] / 5.0)
            if state["phase_ticks"] >= 5:
                state["phase"] = "ball_hold"
                state["phase_ticks"] = 0
            present_window()
            return

        if phase == "ball_hold":
            if state["phase_ticks"] >= 5:
                state["phase"] = "ball_fade_out"
                state["phase_ticks"] = 0
            return

        if phase == "ball_fade_out":
            state["alpha"] = max(0.0, 1.0 - state["phase_ticks"] / 5.0)
            if state["phase_ticks"] >= 5:
                state["is_withdrawn"] = False
                state["frame_idx"] = 0
                state["frame_elapsed_ms"] = 0.0
                director.pick_next_behavior()
                render_current_frame(state["pose"])
                state["phase"] = "pet_fade_in"
                state["phase_ticks"] = 0
            present_window()
            return

        if phase == "pet_fade_in":
            state["alpha"] = min(1.0, state["phase_ticks"] / 6.0)
            if state["phase_ticks"] >= 6:
                state["phase"] = "active"
                state["phase_ticks"] = 0
            present_window()
            return

        if phase == "withdraw_fade_out":
            state["alpha"] = max(0.0, 1.0 - state["phase_ticks"] / 5.0)
            if state["phase_ticks"] >= 5:
                state["is_withdrawn"] = True
                state["current_canvas"] = ball_canvas
                state["phase"] = "withdraw_fade_in"
                state["phase_ticks"] = 0
            present_window()
            return

        if phase == "withdraw_fade_in":
            state["alpha"] = min(1.0, state["phase_ticks"] / 5.0)
            if state["phase_ticks"] >= 5:
                state["phase"] = "withdrawn_idle"
                state["phase_ticks"] = 0
            present_window()
            return

        if phase == "withdrawn_idle":
            return

        if phase == "closing":
            state["alpha"] = max(0.0, state["alpha"] - 0.25)
            present_window()
            if state["alpha"] <= 0.01:
                user32.KillTimer(hwnd, _TIMER_ID)
                user32.DestroyWindow(hwnd)
            return

        # Active roaming & animation tick
        state["hover_poll_counter"] += 1
        if state["hover_poll_counter"] >= 2:
            state["hover_poll_counter"] = 0
            if not interactive and settings["interaction_enabled"]:
                pt = _POINT()
                if user32.GetCursorPos(byref(pt)):
                    px, py = float(pt.x), float(pt.y)
                    margin = round(16 * (canvas_size / 128.0))
                    inside = (
                        ctx.x + margin <= px <= ctx.x + canvas_size - margin
                        and ctx.y + margin <= py <= ctx.y + canvas_size - margin
                    )
                    if inside and not state["cursor_was_inside"]:
                        director.trigger_hover_play()
                    state["cursor_was_inside"] = inside
                    director.evade_pointer(px, py, canvas_size=canvas_size)

        if activity_monitor is not None:
            state["activity_poll_counter"] += 1
            if state["activity_poll_counter"] >= 5:
                state["activity_poll_counter"] = 0
                is_active = activity_monitor.is_user_active()
                if is_active != state["user_active"]:
                    state["user_active"] = is_active
                    director.set_user_active(is_active)

        if interactive and state["hovered"]:
            saved_x, saved_y = ctx.x, ctx.y
            pose = director.step()
            ctx.x, ctx.y = saved_x, saved_y
        else:
            pose = director.step()

        state["pose"] = pose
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
        present_window()

    def wnd_proc(hwnd, msg, wparam, lparam):
        if msg == _WM_TIMER and wparam == _TIMER_ID:
            on_tick(hwnd)
            return 0
        if msg == _WM_CLOSE:
            request_close()
            return 0
        if msg == _WM_DESTROY:
            user32.KillTimer(hwnd, _TIMER_ID)
            user32.PostQuitMessage(0)
            return 0
        if interactive:
            if msg == _WM_MOUSEMOVE:
                if not state["hovered"]:
                    state["hovered"] = True
                    director.trigger_hover_play()
                    present_window()
                if not state["tracking_leave"]:
                    tme = _TRACKMOUSEEVENT(ctypes.sizeof(_TRACKMOUSEEVENT), _TME_LEAVE, hwnd, 0)
                    user32.TrackMouseEvent(byref(tme))
                    state["tracking_leave"] = True
                return 0
            if msg == _WM_MOUSELEAVE:
                state["hovered"] = False
                state["tracking_leave"] = False
                present_window()
                return 0
            if msg == _WM_LBUTTONDBLCLK:
                toggle_pokeball()
                return 0
            if msg == _WM_RBUTTONUP:
                request_close()
                return 0
            if msg == _WM_LBUTTONDOWN:
                lx = float(lparam & 0xFFFF)
                ly = float((lparam >> 16) & 0xFFFF)
                if math.hypot(lx - close_cx, ly - close_cy) <= close_r + 2.0:
                    request_close()
                    return 0
                user32.ReleaseCapture()
                user32.SendMessageW(hwnd, _WM_NCLBUTTONDOWN, _HTCAPTION, 0)
                rect = _RECT()
                if user32.GetWindowRect(hwnd, byref(rect)):
                    ctx.x = float(rect.left)
                    ctx.y = float(rect.top)
                return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    wndproc_cb = _WNDPROC(wnd_proc)
    hinstance = kernel32.GetModuleHandleW(None)
    class_name = f"PokeDeskBuddyOverlay_{os.getpid()}_{pokemon_name}"
    wnd_class = _WNDCLASSEXW()
    wnd_class.cbSize = ctypes.sizeof(_WNDCLASSEXW)
    wnd_class.style = _CS_HREDRAW | _CS_VREDRAW | _CS_DBLCLKS
    wnd_class.lpfnWndProc = wndproc_cb
    wnd_class.hInstance = hinstance
    wnd_class.hCursor = user32.LoadCursorW(None, c_void_p(_IDC_ARROW))
    wnd_class.lpszClassName = class_name

    atom = user32.RegisterClassExW(byref(wnd_class))
    if not atom:
        raise OSError("RegisterClassExW failed for PokeDeskBuddy Windows overlay")

    ex_style = _WS_EX_LAYERED | _WS_EX_TOPMOST | _WS_EX_TOOLWINDOW
    if not interactive:
        ex_style |= _WS_EX_TRANSPARENT | _WS_EX_NOACTIVATE

    hwnd = user32.CreateWindowExW(
        ex_style,
        class_name,
        f"Poke-DeskBuddy - {pokemon_name.title()}",
        _WS_POPUP | _WS_VISIBLE,
        round(ctx.x),
        round(ctx.y),
        canvas_size,
        canvas_size,
        None,
        None,
        hinstance,
        None,
    )
    if not hwnd:
        user32.UnregisterClassW(class_name, hinstance)
        raise OSError("CreateWindowExW failed for PokeDeskBuddy Windows overlay")

    hwnd_holder[0] = hwnd

    def on_signal(_signum, _frame):
        state["stop_requested"] = True

    signal.signal(signal.SIGINT, on_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, on_signal)

    user32.ShowWindow(hwnd, _SW_SHOWNORMAL if interactive else _SW_SHOWNOACTIVATE)
    present_window()
    user32.SetTimer(hwnd, _TIMER_ID, TICK_MS, None)

    msg = _MSG()
    try:
        while user32.GetMessageW(byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(byref(msg))
            user32.DispatchMessageW(byref(msg))
    finally:
        if activity_monitor is not None:
            activity_monitor.close()
        if old_bitmap and mem_dc:
            gdi32.SelectObject(mem_dc, old_bitmap)
        if hbitmap:
            gdi32.DeleteObject(hbitmap)
        if mem_dc:
            gdi32.DeleteDC(mem_dc)
        user32.UnregisterClassW(class_name, hinstance)
