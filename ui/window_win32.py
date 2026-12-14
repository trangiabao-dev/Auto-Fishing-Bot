"""Win32 window helpers for frameless PyWebView windows (rounded corners, topmost, opacity)."""

import ctypes
from ctypes import wintypes
import os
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


def set_app_user_model_id(app_id: str = "AutoFishingBot.Pro.v2.6") -> None:
    """Separates this process from the default Python taskbar icon on Windows."""
    if not hasattr(ctypes, "windll"):
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        pass


def set_window_icon(hwnd: int, icon_path: str) -> bool:
    """Sets big (Taskbar/Alt+Tab) and small (Titlebar) Win32 icons with 64-bit safe ctypes."""
    if not hwnd or not icon_path or not os.path.isfile(icon_path) or not hasattr(ctypes, "windll"):
        return False
    try:
        user32 = ctypes.windll.user32

        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE,
            wintypes.LPCWSTR,
            wintypes.UINT,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE

        user32.SendMessageW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.SendMessageW.restype = ctypes.c_ssize_t

        image_icon = 1
        lr_loadfromfile = 0x0010
        wm_seticon = 0x0080
        icon_small = 0
        icon_big = 1
        sm_cxicon, sm_cyicon = 11, 12
        sm_cxsmicon, sm_cysmicon = 49, 50

        big_w = user32.GetSystemMetrics(sm_cxicon) or 32
        big_h = user32.GetSystemMetrics(sm_cyicon) or 32
        sm_w = user32.GetSystemMetrics(sm_cxsmicon) or 16
        sm_h = user32.GetSystemMetrics(sm_cysmicon) or 16

        hicon_big = user32.LoadImageW(None, icon_path, image_icon, big_w, big_h, lr_loadfromfile)
        hicon_small = user32.LoadImageW(None, icon_path, image_icon, sm_w, sm_h, lr_loadfromfile)

        if hicon_big:
            user32.SendMessageW(hwnd, wm_seticon, icon_big, hicon_big)
        if hicon_small:
            user32.SendMessageW(hwnd, wm_seticon, icon_small, hicon_small)
        return bool(hicon_big or hicon_small)
    except Exception:
        return False


def ensure_desktop_shortcut(
    target_exe: str,
    icon_path: str = "",
    shortcut_name: str = "Auto Fishing Pro.lnk",
) -> bool:
    """Creates/updates a clean Desktop shortcut (without '- Shortcut' suffix) pointing to target_exe."""
    if not hasattr(ctypes, "windll") or not target_exe or not os.path.isfile(target_exe):
        return False
    try:
        import subprocess

        target_abs = os.path.abspath(target_exe)
        work_dir = os.path.dirname(target_abs)
        icon_loc = (
            f"{os.path.abspath(icon_path)},0"
            if icon_path and os.path.isfile(icon_path)
            else f"{target_abs},0"
        )
        t_esc = target_abs.replace("'", "''")
        w_esc = work_dir.replace("'", "''")
        i_esc = icon_loc.replace("'", "''")
        s_esc = shortcut_name.replace("'", "''")
        ps = (
            "$ws = New-Object -ComObject WScript.Shell; "
            "$desk = [Environment]::GetFolderPath([Environment+SpecialFolder]::Desktop); "
            f"$lnk = $ws.CreateShortcut((Join-Path $desk '{s_esc}')); "
            f"$lnk.TargetPath = '{t_esc}'; "
            f"$lnk.WorkingDirectory = '{w_esc}'; "
            f"$lnk.IconLocation = '{i_esc}'; "
            "$lnk.Description = 'Auto Fishing Pro'; "
            "$lnk.Save()"
        )
        res = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps],
            capture_output=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.returncode == 0
    except Exception:
        return False
