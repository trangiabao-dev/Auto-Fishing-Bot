"""Win32 window helpers for frameless PyWebView windows (rounded corners, topmost, opacity)."""

import ctypes
from ctypes import wintypes
from typing import Optional

_HWND_TOPMOST = -1
_HWND_NOTOPMOST = -2
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010

_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000
_LWA_ALPHA = 0x00000002

_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWCP_ROUND = 2
_DWMWA_BORDER_COLOR = 34
# COLORREF is 0x00BBGGRR; #2a314a -> R=0x2a, G=0x31, B=0x4a -> 0x004a312a
_DARK_BORDER_COLORREF = 0x004A312A


def get_window_hwnd(window) -> Optional[int]:
    """Extracts the Win32 HWND from a PyWebView window object, falling back to FindWindowW."""
    if window is None:
        return None
    try:
        native = getattr(window, "native", None)
        if native is not None and hasattr(native, "Handle"):
            handle = int(native.Handle.ToInt32())
            if handle:
                return handle
    except Exception:
        pass

    try:
        title = getattr(window, "title", None)
        if title:
            hwnd = ctypes.windll.user32.FindWindowW(None, str(title))
            if hwnd:
                return int(hwnd)
    except Exception:
        pass
    return None


def apply_windows11_rounded_corners(hwnd: int) -> bool:
    """Applies Windows 11 rounded corners and subtle dark border via DwmSetWindowAttribute."""
    if not hwnd:
        return False
    try:
        dwmapi = ctypes.windll.dwmapi
        pref = ctypes.c_int(_DWMWCP_ROUND)
        res1 = dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            ctypes.c_uint(_DWMWA_WINDOW_CORNER_PREFERENCE),
            ctypes.byref(pref),
            ctypes.sizeof(pref),
        )
        border = ctypes.c_uint(_DARK_BORDER_COLORREF)
        dwmapi.DwmSetWindowAttribute(
            wintypes.HWND(hwnd),
            ctypes.c_uint(_DWMWA_BORDER_COLOR),
            ctypes.byref(border),
            ctypes.sizeof(border),
        )
        return res1 == 0
    except Exception:
        return False


def set_window_topmost(hwnd: int, topmost: bool) -> bool:
    """Toggles HWND_TOPMOST without activating or moving the window."""
    if not hwnd:
        return False
    try:
        insert_after = _HWND_TOPMOST if topmost else _HWND_NOTOPMOST
        ok = ctypes.windll.user32.SetWindowPos(
            wintypes.HWND(hwnd),
            wintypes.HWND(insert_after),
            0,
            0,
            0,
            0,
            _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE,
        )
        return bool(ok)
    except Exception:
        return False


def set_window_opacity(hwnd: int, alpha: float) -> bool:
    """Sets window layered alpha (0.30..1.00) via WS_EX_LAYERED + SetLayeredWindowAttributes."""
    if not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        clamped = max(0.30, min(1.0, float(alpha)))
        byte_alpha = int(round(clamped * 255))

        ex_style = user32.GetWindowLongW(wintypes.HWND(hwnd), _GWL_EXSTYLE)
        if not (ex_style & _WS_EX_LAYERED):
            user32.SetWindowLongW(
                wintypes.HWND(hwnd),
                _GWL_EXSTYLE,
                ex_style | _WS_EX_LAYERED,
            )

        ok = user32.SetLayeredWindowAttributes(
            wintypes.HWND(hwnd),
            0,
            ctypes.c_ubyte(byte_alpha),
            _LWA_ALPHA,
        )
        return bool(ok)
    except Exception:
        return False
