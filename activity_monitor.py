"""Cross-platform user activity (mouse/keyboard idle) monitor and physical 5cm margin math.

Tracks system-wide keyboard and mouse inactivity without intercepting input:
  - Linux: GNOME Mutter IdleMonitor via Gio DBus (covers Wayland + XWayland)
    and/or X11 MIT-SCREEN-SAVER extension (libXss.so.1).
  - macOS: CoreGraphics CGEventSourceSecondsSinceLastEventType.

When user input has occurred within the last 60 seconds (i.e. idle <= 60s),
the user is considered active and pets are guided into the top/left 5cm screen
margin band. Once mouse and keyboard remain inactive for more than 1 minute
(idle > 60s), full-screen animations and roaming resume normally.
"""

from __future__ import annotations

import ctypes
import math
import os
import sys
from ctypes import POINTER, Structure, byref, c_char_p, c_double, c_int, c_int32, c_uint32, c_ulong, c_void_p
from typing import Optional, Tuple

IDLE_THRESHOLD_SEC = 60.0
ACTIVE_BORDER_BAND_CM = 5.0
DEFAULT_DPI = 96.0
CM_PER_INCH = 2.54
_MIN_VALID_DPI = 48.0
_MAX_VALID_DPI = 400.0

_CG_EVENT_SOURCE_COMBINED_SESSION_STATE = 0
_CG_ANY_INPUT_EVENT_TYPE = 0xFFFFFFFF


class _XScreenSaverInfo(Structure):
    _fields_ = [
        ("window", c_ulong),
        ("state", c_int),
        ("kind", c_int),
        ("til_or_since", c_ulong),
        ("idle", c_ulong),
        ("eventMask", c_ulong),
    ]


class _CGSize(Structure):
    _fields_ = [
        ("width", c_double),
        ("height", c_double),
    ]


class _LASTINPUTINFO(Structure):
    _fields_ = [
        ("cbSize", c_uint32),
        ("dwTime", c_uint32),
    ]


_XErrorHandler = ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)
_IGNORE_X_ERROR = _XErrorHandler(lambda _dpy, _err: 0)


def cm_to_pixels(
    cm: float,
    pixel_span: Optional[float] = None,
    mm_span: Optional[float] = None,
    default_dpi: float = DEFAULT_DPI,
) -> float:
    """Convert centimeters to logical pixels using physical monitor mm when sane."""
    if (
        isinstance(pixel_span, (int, float))
        and isinstance(mm_span, (int, float))
        and not isinstance(pixel_span, bool)
        and not isinstance(mm_span, bool)
        and math.isfinite(pixel_span)
        and math.isfinite(mm_span)
        and pixel_span > 0.0
        and mm_span > 0.0
    ):
        implied_dpi = pixel_span / (mm_span / 25.4)
        if _MIN_VALID_DPI <= implied_dpi <= _MAX_VALID_DPI:
            return cm * 10.0 * (pixel_span / mm_span)
    return cm * (default_dpi / CM_PER_INCH)


def compute_active_border_limits(
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
    canvas_size: float,
    *,
    band_cm: float = ACTIVE_BORDER_BAND_CM,
    monitor_width_px: Optional[float] = None,
    monitor_height_px: Optional[float] = None,
    monitor_width_mm: Optional[float] = None,
    monitor_height_mm: Optional[float] = None,
    default_dpi: float = DEFAULT_DPI,
) -> Tuple[float, float]:
    """Return (left_max_x, top_max_y) for the L-shaped top/left border band.

    A window positioned at (x, y) fits completely within the left band when
    x <= left_max_x (i.e. x + canvas_size <= min_x + band_x), and within the
    top band when y <= top_max_y (i.e. y + canvas_size <= min_y + band_y).
    """
    band_x = cm_to_pixels(
        band_cm,
        pixel_span=monitor_width_px,
        mm_span=monitor_width_mm,
        default_dpi=default_dpi,
    )
    band_y = cm_to_pixels(
        band_cm,
        pixel_span=monitor_height_px,
        mm_span=monitor_height_mm,
        default_dpi=default_dpi,
    )
    left_max_x = min(max_x, max(min_x, min_x + band_x - canvas_size))
    top_max_y = min(max_y, max(min_y, min_y + band_y - canvas_size))
    return float(left_max_x), float(top_max_y)


def get_macos_display_size_mm(display_id: int) -> Optional[Tuple[float, float]]:
    """Return physical (width_mm, height_mm) for a macOS CGDirectDisplayID."""
    if sys.platform != "darwin":
        return None
    try:
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cg.CGDisplayScreenSize.argtypes = [c_uint32]
        cg.CGDisplayScreenSize.restype = _CGSize
        size = cg.CGDisplayScreenSize(int(display_id))
        if size.width > 0.0 and size.height > 0.0:
            return float(size.width), float(size.height)
    except Exception:
        pass
    return None


def get_windows_display_size_mm() -> Optional[Tuple[float, float]]:
    """Return physical (width_mm, height_mm) for the primary Windows display."""
    if sys.platform != "win32":
        return None
    try:
        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        gdi32 = ctypes.windll.gdi32  # type: ignore[attr-defined]
        hdc = user32.GetDC(0)
        if not hdc:
            return None
        try:
            horz_mm = int(gdi32.GetDeviceCaps(hdc, 4))  # HORZSIZE
            vert_mm = int(gdi32.GetDeviceCaps(hdc, 6))  # VERTSIZE
            if horz_mm > 0 and vert_mm > 0:
                return float(horz_mm), float(vert_mm)
        finally:
            user32.ReleaseDC(0, hdc)
    except Exception:
        pass
    return None


class UserActivityMonitor:
    """Passively queries system-wide mouse and keyboard idle duration."""

    def __init__(self, idle_threshold_sec: float = IDLE_THRESHOLD_SEC):
        self.idle_threshold_sec = float(idle_threshold_sec)
        self._x11 = None
        self._xss = None
        self._dpy = None
        self._root = 0
        self._xss_info = None
        self._mutter_proxy = None
        self._mutter_disabled = False
        self._mutter_failures = 0
        self._cg = None
        self._win_user32 = None
        self._win_kernel32 = None

        if sys.platform.startswith("linux"):
            self._init_mutter_dbus()
            # Only use X11 MIT-SCREEN-SAVER when Mutter DBus is unavailable.
            # Under XWayland (e.g. GNOME Wayland), XScreenSaverQueryInfo can
            # stay stuck at 0ms while Mutter accurately tracks Wayland + XWayland
            # mouse and keyboard inactivity.
            if self._mutter_proxy is None or self._query_mutter_idle_seconds() is None:
                self._init_x11_xss()
        elif sys.platform == "darwin":
            self._init_macos_cg()
        elif sys.platform == "win32":
            self._init_windows_input()

    def _init_x11_xss(self) -> None:
        if not os.environ.get("DISPLAY"):
            return
        try:
            x11 = ctypes.CDLL("libX11.so.6")
            xss = ctypes.CDLL("libXss.so.1")
        except OSError:
            return

        x11.XOpenDisplay.argtypes = [c_char_p]
        x11.XOpenDisplay.restype = c_void_p
        x11.XCloseDisplay.argtypes = [c_void_p]
        x11.XCloseDisplay.restype = c_int
        x11.XDefaultRootWindow.argtypes = [c_void_p]
        x11.XDefaultRootWindow.restype = c_ulong
        x11.XFree.argtypes = [c_void_p]
        x11.XFree.restype = c_int
        x11.XSetErrorHandler.argtypes = [_XErrorHandler]
        x11.XSetErrorHandler.restype = c_void_p

        xss.XScreenSaverQueryExtension.argtypes = [c_void_p, POINTER(c_int), POINTER(c_int)]
        xss.XScreenSaverQueryExtension.restype = c_int
        xss.XScreenSaverAllocInfo.argtypes = []
        xss.XScreenSaverAllocInfo.restype = POINTER(_XScreenSaverInfo)
        xss.XScreenSaverQueryInfo.argtypes = [c_void_p, c_ulong, POINTER(_XScreenSaverInfo)]
        xss.XScreenSaverQueryInfo.restype = c_int

        x11.XSetErrorHandler(_IGNORE_X_ERROR)
        dpy = x11.XOpenDisplay(None)
        if not dpy:
            return

        ev_base = c_int(0)
        err_base = c_int(0)
        if not xss.XScreenSaverQueryExtension(dpy, byref(ev_base), byref(err_base)):
            x11.XCloseDisplay(dpy)
            return

        info = xss.XScreenSaverAllocInfo()
        if not info:
            x11.XCloseDisplay(dpy)
            return

        self._x11 = x11
        self._xss = xss
        self._dpy = dpy
        self._root = x11.XDefaultRootWindow(dpy)
        self._xss_info = info

    def _init_mutter_dbus(self) -> None:
        if not os.environ.get("DBUS_SESSION_BUS_ADDRESS") and not os.environ.get("XDG_RUNTIME_DIR"):
            self._mutter_disabled = True
            return
        try:
            from gi.repository import Gio  # type: ignore

            if not hasattr(Gio, "DBusProxy"):
                self._mutter_disabled = True
                return

            flags = (
                Gio.DBusProxyFlags.DO_NOT_AUTO_START
                | Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES
                | Gio.DBusProxyFlags.DO_NOT_CONNECT_SIGNALS
            )
            self._mutter_proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION,
                flags,
                None,
                "org.gnome.Mutter.IdleMonitor",
                "/org/gnome/Mutter/IdleMonitor/Core",
                "org.gnome.Mutter.IdleMonitor",
                None,
            )
        except Exception:
            self._mutter_proxy = None
            self._mutter_disabled = True

    def _init_macos_cg(self) -> None:
        try:
            cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
            cg.CGEventSourceSecondsSinceLastEventType.argtypes = [c_int32, c_uint32]
            cg.CGEventSourceSecondsSinceLastEventType.restype = c_double
            self._cg = cg
        except OSError:
            self._cg = None

    def _init_windows_input(self) -> None:
        try:
            user32 = ctypes.windll.user32  # type: ignore[attr-defined]
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            user32.GetLastInputInfo.argtypes = [POINTER(_LASTINPUTINFO)]
            user32.GetLastInputInfo.restype = c_int
            kernel32.GetTickCount.argtypes = []
            kernel32.GetTickCount.restype = c_uint32
            self._win_user32 = user32
            self._win_kernel32 = kernel32
        except Exception:
            self._win_user32 = None
            self._win_kernel32 = None

    def _query_x11_idle_seconds(self) -> Optional[float]:
        if not self._dpy or not self._xss or not self._xss_info:
            return None
        try:
            ok = self._xss.XScreenSaverQueryInfo(self._dpy, self._root, self._xss_info)
            if ok:
                return float(self._xss_info.contents.idle) / 1000.0
        except Exception:
            pass
        return None

    def _query_mutter_idle_seconds(self) -> Optional[float]:
        if self._mutter_disabled or self._mutter_proxy is None:
            return None
        try:
            from gi.repository import Gio  # type: ignore

            res = self._mutter_proxy.call_sync(
                "GetIdletime",
                None,
                Gio.DBusCallFlags.NO_AUTO_START,
                500,
                None,
            )
            if res is not None:
                unpacked = res.unpack()
                if unpacked and isinstance(unpacked[0], (int, float)):
                    self._mutter_failures = 0
                    return float(unpacked[0]) / 1000.0
        except Exception:
            self._mutter_failures += 1
            if self._mutter_failures >= 5:
                self._mutter_proxy = None
                self._mutter_disabled = True
                if self._dpy is None:
                    self._init_x11_xss()
        return None

    def _query_macos_idle_seconds(self) -> Optional[float]:
        if self._cg is None:
            return None
        try:
            sec = float(
                self._cg.CGEventSourceSecondsSinceLastEventType(
                    _CG_EVENT_SOURCE_COMBINED_SESSION_STATE,
                    _CG_ANY_INPUT_EVENT_TYPE,
                )
            )
            if math.isfinite(sec) and sec >= 0.0:
                return sec
        except Exception:
            pass
        return None

    def _query_windows_idle_seconds(self) -> Optional[float]:
        if self._win_user32 is None or self._win_kernel32 is None:
            return None
        try:
            info = _LASTINPUTINFO()
            info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
            if self._win_user32.GetLastInputInfo(byref(info)):
                now_ms = int(self._win_kernel32.GetTickCount())
                elapsed_ms = (now_ms - int(info.dwTime)) & 0xFFFFFFFF
                return float(elapsed_ms) / 1000.0
        except Exception:
            pass
        return None

    def get_idle_seconds(self) -> Optional[float]:
        """Return seconds since the last mouse or keyboard input, or None if unavailable."""
        if sys.platform.startswith("linux"):
            # Prefer GNOME Mutter IdleMonitor when available; it tracks all
            # Wayland and XWayland input without XWayland's XScreenSaver quirks.
            mutter_sec = self._query_mutter_idle_seconds()
            if mutter_sec is not None:
                return mutter_sec
            return self._query_x11_idle_seconds()
        if sys.platform == "darwin":
            return self._query_macos_idle_seconds()
        if sys.platform == "win32":
            return self._query_windows_idle_seconds()
        return None

    def is_user_active(self) -> bool:
        """Return True if mouse/keyboard activity occurred within the idle threshold.

        When mouse and keyboard have been inactive for more than idle_threshold_sec
        (default 60 seconds), returns False so full-screen roaming resumes.
        """
        idle_sec = self.get_idle_seconds()
        if idle_sec is None:
            return False
        return idle_sec <= self.idle_threshold_sec

    def close(self) -> None:
        if self._xss_info and self._x11:
            try:
                self._x11.XFree(self._xss_info)
            except Exception:
                pass
            self._xss_info = None
        if self._dpy and self._x11:
            try:
                self._x11.XCloseDisplay(self._dpy)
            except Exception:
                pass
            self._dpy = None
        self._x11 = None
        self._xss = None
        self._mutter_proxy = None
        self._cg = None
