"""Linux X11/XWayland overlay helpers for non-intrusive desktop pets.

Flet 0.26's Linux window_manager plugin does not implement click-through
(setIgnoreMouseEvents) or no-focus hints. This module uses standard libX11
and libXfixes via ctypes to configure:
  - Input click-through (empty ShapeInput region) so mouse clicks, drags,
    and scrolling pass straight through the pet to underlying apps.
  - No keyboard focus stealing (WM_HINTS.input = False, no WM_TAKE_FOCUS).
  - EWMH states: always-on-top, skip-taskbar, skip-pager, and sticky.
"""

import ctypes
import os
import sys
from ctypes import POINTER, Structure, Union, byref, c_char_p, c_int, c_long, c_short, c_ubyte, c_uint, c_ulong, c_ushort, c_void_p

SHAPE_INPUT = 2
INPUT_HINT = 1 << 0
CLIENT_MESSAGE = 33
NET_WM_STATE_ADD = 1
SUBSTRUCTURE_NOTIFY_MASK = 1 << 19
SUBSTRUCTURE_REDIRECT_MASK = 1 << 20
XA_ATOM = 4
XA_CARDINAL = 6
XA_STRING = 31


class XWMHints(Structure):
    _fields_ = [
        ("flags", c_long),
        ("input", c_int),
        ("initial_state", c_int),
        ("icon_pixmap", c_ulong),
        ("icon_window", c_ulong),
        ("icon_x", c_int),
        ("icon_y", c_int),
        ("icon_mask", c_ulong),
        ("window_group", c_ulong),
    ]


class _ClientMessageData(Union):
    _fields_ = [
        ("b", ctypes.c_char * 20),
        ("s", c_short * 10),
        ("l", c_long * 5),
    ]


class XClientMessageEvent(Structure):
    _fields_ = [
        ("type", c_int),
        ("serial", c_ulong),
        ("send_event", c_int),
        ("display", c_void_p),
        ("window", c_ulong),
        ("message_type", c_ulong),
        ("format", c_int),
        ("data", _ClientMessageData),
    ]


class XEvent(Union):
    _fields_ = [
        ("type", c_int),
        ("xclient", XClientMessageEvent),
        ("pad", c_long * 24),
    ]


_XErrorHandler = ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)
_IGNORE_ERROR_CB = _XErrorHandler(lambda _dpy, _err: 0)


def _load_x11_libs():
    if not sys.platform.startswith("linux") or not os.environ.get("DISPLAY"):
        return None, None
    try:
        x11 = ctypes.CDLL("libX11.so.6")
        xfixes = ctypes.CDLL("libXfixes.so.3")
    except OSError:
        return None, None

    x11.XOpenDisplay.argtypes = [c_char_p]
    x11.XOpenDisplay.restype = c_void_p
    x11.XCloseDisplay.argtypes = [c_void_p]
    x11.XCloseDisplay.restype = c_int
    x11.XDefaultRootWindow.argtypes = [c_void_p]
    x11.XDefaultRootWindow.restype = c_ulong
    x11.XDefaultScreen.argtypes = [c_void_p]
    x11.XDefaultScreen.restype = c_int
    x11.XDisplayWidth.argtypes = [c_void_p, c_int]
    x11.XDisplayWidth.restype = c_int
    x11.XDisplayHeight.argtypes = [c_void_p, c_int]
    x11.XDisplayHeight.restype = c_int
    x11.XInternAtom.argtypes = [c_void_p, c_char_p, c_int]
    x11.XInternAtom.restype = c_ulong
    x11.XGetWindowProperty.argtypes = [
        c_void_p, c_ulong, c_ulong, c_long, c_long, c_int, c_ulong,
        POINTER(c_ulong), POINTER(c_int), POINTER(c_ulong), POINTER(c_ulong),
        POINTER(POINTER(c_ubyte)),
    ]
    x11.XGetWindowProperty.restype = c_int
    x11.XChangeProperty.argtypes = [
        c_void_p, c_ulong, c_ulong, c_ulong, c_int, c_int, c_void_p, c_int,
    ]
    x11.XChangeProperty.restype = c_int
    x11.XQueryTree.argtypes = [
        c_void_p, c_ulong, POINTER(c_ulong), POINTER(c_ulong),
        POINTER(POINTER(c_ulong)), POINTER(c_uint),
    ]
    x11.XQueryTree.restype = c_int
    x11.XQueryPointer.argtypes = [
        c_void_p, c_ulong, POINTER(c_ulong), POINTER(c_ulong),
        POINTER(c_int), POINTER(c_int), POINTER(c_int), POINTER(c_int),
        POINTER(c_uint),
    ]
    x11.XQueryPointer.restype = c_int
    x11.XGetWMHints.argtypes = [c_void_p, c_ulong]
    x11.XGetWMHints.restype = POINTER(XWMHints)
    x11.XAllocWMHints.argtypes = []
    x11.XAllocWMHints.restype = POINTER(XWMHints)
    x11.XSetWMHints.argtypes = [c_void_p, c_ulong, POINTER(XWMHints)]
    x11.XSetWMHints.restype = c_int
    x11.XSendEvent.argtypes = [c_void_p, c_ulong, c_int, c_long, POINTER(XEvent)]
    x11.XSendEvent.restype = c_int
    x11.XFlush.argtypes = [c_void_p]
    x11.XFlush.restype = c_int
    x11.XSync.argtypes = [c_void_p, c_int]
    x11.XSync.restype = c_int
    x11.XFree.argtypes = [c_void_p]
    x11.XFree.restype = c_int
    x11.XSetErrorHandler.argtypes = [_XErrorHandler]
    x11.XSetErrorHandler.restype = c_void_p

    xfixes.XFixesCreateRegion.argtypes = [c_void_p, c_void_p, c_int]
    xfixes.XFixesCreateRegion.restype = c_ulong
    xfixes.XFixesSetWindowShapeRegion.argtypes = [
        c_void_p, c_ulong, c_int, c_int, c_int, c_ulong,
    ]
    xfixes.XFixesSetWindowShapeRegion.restype = None
    xfixes.XFixesDestroyRegion.argtypes = [c_void_p, c_ulong]
    xfixes.XFixesDestroyRegion.restype = None

    return x11, xfixes


def find_descendant_pids(root_pid):
    """Return a set containing root_pid and all its descendant PIDs via /proc."""
    children_map = {}
    try:
        entries = os.listdir("/proc")
    except OSError:
        return {root_pid}

    for entry in entries:
        if not entry.isdigit():
            continue
        pid = int(entry)
        try:
            with open(f"/proc/{pid}/stat", "r", encoding="utf-8", errors="ignore") as f:
                stat = f.read()
            rparen = stat.rfind(")")
            if rparen == -1:
                continue
            fields = stat[rparen + 2:].split()
            if len(fields) >= 2:
                ppid = int(fields[1])
                children_map.setdefault(ppid, []).append(pid)
        except (OSError, ValueError):
            continue

    result = {root_pid}
    stack = [root_pid]
    while stack:
        current = stack.pop()
        for child in children_map.get(current, ()):
            if child not in result:
                result.add(child)
                stack.append(child)
    return result


def _get_property(x11, dpy, win, prop_atom, req_type=0, max_words=1024):
    actual_type = c_ulong(0)
    actual_format = c_int(0)
    nitems = c_ulong(0)
    bytes_after = c_ulong(0)
    data = POINTER(c_ubyte)()
    status = x11.XGetWindowProperty(
        dpy, win, prop_atom, 0, max_words, 0, req_type,
        byref(actual_type), byref(actual_format), byref(nitems),
        byref(bytes_after), byref(data),
    )
    if status != 0 or not data or nitems.value == 0:
        if data:
            x11.XFree(data)
        return None, 0, 0
    try:
        fmt = actual_format.value
        count = nitems.value
        if fmt == 8:
            raw = ctypes.string_at(data, count)
            return raw, fmt, count
        if fmt == 32:
            arr = ctypes.cast(data, POINTER(c_ulong))
            return [arr[i] for i in range(count)], fmt, count
        if fmt == 16:
            arr = ctypes.cast(data, POINTER(c_ushort))
            return [arr[i] for i in range(count)], fmt, count
        return None, 0, 0
    finally:
        x11.XFree(data)


def _get_window_title(x11, dpy, win, atom_net_wm_name, atom_wm_name):
    for atom in (atom_net_wm_name, atom_wm_name):
        raw, fmt, _ = _get_property(x11, dpy, win, atom, req_type=0, max_words=256)
        if fmt == 8 and raw:
            try:
                return raw.decode("utf-8", errors="ignore").strip("\x00")
            except Exception:
                pass
    return ""


def _list_candidate_windows(x11, dpy, root, atom_client_list):
    wins, fmt, _ = _get_property(x11, dpy, root, atom_client_list, req_type=0, max_words=4096)
    if fmt == 32 and wins:
        return wins

    # Fallback when window manager has not updated _NET_CLIENT_LIST yet.
    root_ret = c_ulong(0)
    parent_ret = c_ulong(0)
    children = POINTER(c_ulong)()
    nchildren = c_uint(0)
    if x11.XQueryTree(dpy, root, byref(root_ret), byref(parent_ret), byref(children), byref(nchildren)) == 0:
        return []
    try:
        return [children[i] for i in range(nchildren.value)]
    finally:
        if children:
            x11.XFree(children)


def _get_child_windows(x11, dpy, win):
    root_ret = c_ulong(0)
    parent_ret = c_ulong(0)
    children = POINTER(c_ulong)()
    nchildren = c_uint(0)
    if x11.XQueryTree(dpy, win, byref(root_ret), byref(parent_ret), byref(children), byref(nchildren)) == 0:
        return []
    try:
        return [children[i] for i in range(nchildren.value)]
    finally:
        if children:
            x11.XFree(children)


def _send_wm_state(x11, dpy, root, win, atom_net_wm_state, state_atom1, state_atom2=0):
    ev = XEvent()
    ev.xclient.type = CLIENT_MESSAGE
    ev.xclient.serial = 0
    ev.xclient.send_event = 1
    ev.xclient.display = dpy
    ev.xclient.window = win
    ev.xclient.message_type = atom_net_wm_state
    ev.xclient.format = 32
    ev.xclient.data.l[0] = NET_WM_STATE_ADD
    ev.xclient.data.l[1] = state_atom1
    ev.xclient.data.l[2] = state_atom2
    ev.xclient.data.l[3] = 1  # normal application source indication
    ev.xclient.data.l[4] = 0
    x11.XSendEvent(
        dpy, root, 0,
        SUBSTRUCTURE_REDIRECT_MASK | SUBSTRUCTURE_NOTIFY_MASK,
        byref(ev),
    )


def _set_no_focus(x11, dpy, win, atom_wm_protocols, atom_take_focus):
    hints = x11.XGetWMHints(dpy, win)
    if not hints:
        hints = x11.XAllocWMHints()
    if hints:
        hints.contents.flags |= INPUT_HINT
        hints.contents.input = 0
        x11.XSetWMHints(dpy, win, hints)
        x11.XFree(hints)

    # Strip WM_TAKE_FOCUS while keeping WM_DELETE_WINDOW intact.
    protocols, fmt, _ = _get_property(x11, dpy, win, atom_wm_protocols, req_type=XA_ATOM)
    if fmt == 32 and protocols and atom_take_focus in protocols:
        filtered = [a for a in protocols if a != atom_take_focus]
        if filtered:
            buf = (c_ulong * len(filtered))(*filtered)
            x11.XChangeProperty(
                dpy, win, atom_wm_protocols, XA_ATOM, 32, 0, buf, len(filtered),
            )


def _set_click_through_recursive(x11, xfixes, dpy, win, region, depth=0):
    xfixes.XFixesSetWindowShapeRegion(dpy, win, SHAPE_INPUT, 0, 0, region)
    if depth >= 3:
        return
    for child in _get_child_windows(x11, dpy, win):
        _set_click_through_recursive(x11, xfixes, dpy, child, region, depth + 1)


def apply_overlay_hints(
    window_title,
    *,
    click_through=True,
    restore_input_shape=False,
    no_focus=True,
    always_on_top=True,
    skip_taskbar=True,
    sticky=True,
):
    """Apply non-intrusive X11/XWayland overlay hints to this process's Flet window.

    Returns True if at least one matching X11 window was found and configured.
    """
    x11, xfixes = _load_x11_libs()
    if x11 is None:
        return False

    x11.XSetErrorHandler(_IGNORE_ERROR_CB)
    dpy = x11.XOpenDisplay(None)
    if not dpy:
        return False

    try:
        root = x11.XDefaultRootWindow(dpy)
        atom_client_list = x11.XInternAtom(dpy, b"_NET_CLIENT_LIST", 0)
        atom_wm_pid = x11.XInternAtom(dpy, b"_NET_WM_PID", 0)
        atom_net_wm_name = x11.XInternAtom(dpy, b"_NET_WM_NAME", 0)
        atom_wm_name = x11.XInternAtom(dpy, b"WM_NAME", 0)
        atom_net_wm_state = x11.XInternAtom(dpy, b"_NET_WM_STATE", 0)
        atom_above = x11.XInternAtom(dpy, b"_NET_WM_STATE_ABOVE", 0)
        atom_skip_taskbar = x11.XInternAtom(dpy, b"_NET_WM_STATE_SKIP_TASKBAR", 0)
        atom_skip_pager = x11.XInternAtom(dpy, b"_NET_WM_STATE_SKIP_PAGER", 0)
        atom_sticky = x11.XInternAtom(dpy, b"_NET_WM_STATE_STICKY", 0)
        atom_wm_protocols = x11.XInternAtom(dpy, b"WM_PROTOCOLS", 0)
        atom_take_focus = x11.XInternAtom(dpy, b"WM_TAKE_FOCUS", 0)

        target_pids = find_descendant_pids(os.getpid())
        candidates = _list_candidate_windows(x11, dpy, root, atom_client_list)

        matched = []
        for win in candidates:
            pid_vals, fmt, _ = _get_property(x11, dpy, win, atom_wm_pid, req_type=XA_CARDINAL, max_words=1)
            if fmt == 32 and pid_vals and pid_vals[0] in target_pids:
                matched.append(win)

        if not matched and window_title:
            for win in candidates:
                if _get_window_title(x11, dpy, win, atom_net_wm_name, atom_wm_name) == window_title:
                    matched.append(win)

        if not matched:
            return False

        empty_region = xfixes.XFixesCreateRegion(dpy, None, 0) if click_through else 0
        try:
            for win in matched:
                if click_through and empty_region:
                    _set_click_through_recursive(x11, xfixes, dpy, win, empty_region)
                elif restore_input_shape:
                    _set_click_through_recursive(x11, xfixes, dpy, win, 0)
                if no_focus:
                    _set_no_focus(x11, dpy, win, atom_wm_protocols, atom_take_focus)
                if always_on_top:
                    _send_wm_state(x11, dpy, root, win, atom_net_wm_state, atom_above)
                if skip_taskbar:
                    _send_wm_state(
                        x11, dpy, root, win, atom_net_wm_state,
                        atom_skip_taskbar, atom_skip_pager,
                    )
                if sticky:
                    _send_wm_state(x11, dpy, root, win, atom_net_wm_state, atom_sticky)
        finally:
            if empty_region:
                xfixes.XFixesDestroyRegion(dpy, empty_region)

        x11.XFlush(dpy)
        x11.XSync(dpy, 0)
        return True
    finally:
        x11.XCloseDisplay(dpy)


class PointerTracker:
    """Passively reads global X11 cursor coordinates without intercepting input."""

    def __init__(self):
        self._x11 = None
        self._dpy = None
        self._root = 0
        x11, _ = _load_x11_libs()
        if x11 is not None:
            x11.XSetErrorHandler(_IGNORE_ERROR_CB)
            dpy = x11.XOpenDisplay(None)
            if dpy:
                self._x11 = x11
                self._dpy = dpy
                self._root = x11.XDefaultRootWindow(dpy)

    def get_screen_size(self):
        if not self._dpy or not self._x11:
            return None
        scr = self._x11.XDefaultScreen(self._dpy)
        w = self._x11.XDisplayWidth(self._dpy, scr)
        h = self._x11.XDisplayHeight(self._dpy, scr)
        if w > 0 and h > 0:
            return w, h
        return None

    def get_position(self):
        if not self._dpy:
            return None
        root_ret = c_ulong(0)
        child_ret = c_ulong(0)
        root_x = c_int(0)
        root_y = c_int(0)
        win_x = c_int(0)
        win_y = c_int(0)
        mask = c_uint(0)
        ok = self._x11.XQueryPointer(
            self._dpy, self._root,
            byref(root_ret), byref(child_ret),
            byref(root_x), byref(root_y),
            byref(win_x), byref(win_y),
            byref(mask),
        )
        if not ok:
            return None
        return root_x.value, root_y.value

    def close(self):
        if self._dpy and self._x11:
            self._x11.XCloseDisplay(self._dpy)
            self._dpy = None
            self._x11 = None
