"""Win32 window helpers, high-res timer, Obsidian Glass context menu & Layered Pet host."""

from collections import deque
import ctypes
from ctypes import wintypes
import math
import os
import time
from typing import List, Optional, Tuple

_HWND_TOPMOST = -1
_HWND_NOTOPMOST = -2
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010

_GWL_EXSTYLE = -20
_WS_EX_LAYERED = 0x00080000
_LWA_ALPHA = 0x00000002

_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWCP_ROUND = 2
_DWMWA_BORDER_COLOR = 34
# COLORREF is 0x00BBGGRR; #2a314a -> R=0x2a, G=0x31, B=0x4a -> 0x004a312a
_DARK_BORDER_COLORREF = 0x004A312A

_CLICK_ACTION_CYCLE = ("affection", "celebrate", "sneeze", "elemental_cast")
_high_res_timer_active = False


def set_high_res_timer(enable: bool) -> None:
    """Balances Win32 timeBeginPeriod(1)/timeEndPeriod(1) so 60Hz pet motion has zero 15.6ms stutter."""
    global _high_res_timer_active
    if not hasattr(ctypes, "windll"):
        return
    try:
        want = bool(enable)
        if want and not _high_res_timer_active:
            if ctypes.windll.winmm.timeBeginPeriod(1) == 0:
                _high_res_timer_active = True
        elif not want and _high_res_timer_active:
            ctypes.windll.winmm.timeEndPeriod(1)
            _high_res_timer_active = False
    except Exception:
        pass


def get_window_hwnd(window) -> Optional[int]:
    """Extracts the Win32 HWND from a PyWebView window object, falling back to FindWindowW."""
    if window is None:
        return None
    try:
        native = getattr(window, "native", None)
        if native is not None and hasattr(native, "Handle"):
            handle = int(native.Handle.ToInt64())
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


def get_window_rect(hwnd: Optional[int]) -> Optional[Tuple[int, int, int, int]]:
    """Returns (x, y, w, h) in physical screen pixels for a Win32 HWND."""
    if not hwnd or not hasattr(ctypes, "windll"):
        return None
    try:
        rc = wintypes.RECT()
        if ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rc)):
            w = int(rc.right - rc.left)
            h = int(rc.bottom - rc.top)
            if w > 0 and h > 0:
                return (int(rc.left), int(rc.top), w, h)
    except Exception:
        pass
    return None


def is_window_visible_and_normal(hwnd: Optional[int]) -> bool:
    """True if HWND exists, is visible, and is not minimized (safe for negative multi-monitor coords)."""
    if not hwnd or not hasattr(ctypes, "windll"):
        return False
    try:
        u32 = ctypes.windll.user32
        h = wintypes.HWND(hwnd)
        return bool(u32.IsWindowVisible(h)) and not bool(u32.IsIconic(h))
    except Exception:
        return False


def get_foreground_perch_rect(
    exclude_hwnds: Tuple[int, ...] = (),
) -> Optional[Tuple[int, int, int, int]]:
    """Returns (x, y, w, h) of a normal foreground window on any monitor suitable for pet perching."""
    if not hasattr(ctypes, "windll"):
        return None
    try:
        u32 = ctypes.windll.user32
        fg = int(u32.GetForegroundWindow() or 0)
        if not fg or fg in exclude_hwnds:
            return None
        if not is_window_visible_and_normal(fg):
            return None
        rc = get_window_rect(fg)
        if rc is None:
            return None
        x, y, w, h = rc
        cx, cy = x + w // 2, y + h // 2
        mx, my, mw, mh = get_monitor_rect_at_point(cx, cy, work_area=True)
        dpi = get_dpi_scale_at_point(cx, cy)
        if (
            (w >= mw - int(12 * dpi) and h >= mh - int(48 * dpi))
            or y < my + int(64 * dpi)
            or w < int(220 * dpi)
            or h < int(120 * dpi)
        ):
            return None
        return (x, y, w, h)
    except Exception:
        return None


def apply_windows11_rounded_corners(hwnd: int) -> bool:
    """Applies Windows 11 rounded corners and subtle dark border via DwmSetWindowAttribute."""
    if not hwnd or not hasattr(ctypes, "windll"):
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
    if not hwnd or not hasattr(ctypes, "windll"):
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

def activate_window_foreground(hwnd: int) -> bool:
    """Brings a popup HWND to foreground so Windows Deactivate/blur fires when clicking outside."""
    if not hwnd or not hasattr(ctypes, "windll"):
        return False
    try:
        u32 = ctypes.windll.user32
        u32.AllowSetForegroundWindow(-1)
        return bool(u32.SetForegroundWindow(wintypes.HWND(hwnd)))
    except Exception:
        return False


def bring_window_to_front(hwnd: int) -> bool:
    """Restores a minimized/tray window and brings it reliably to the foreground."""
    if not hwnd or not hasattr(ctypes, "windll"):
        return False
    try:
        u32 = ctypes.windll.user32
        k32 = ctypes.windll.kernel32
        h = wintypes.HWND(hwnd)
        sw_show = 5
        sw_restore = 9
        if u32.IsIconic(h):
            u32.ShowWindow(h, sw_restore)
        else:
            u32.ShowWindow(h, sw_show)

        fg = u32.GetForegroundWindow()
        fg_tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
        cur_tid = k32.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(u32.AttachThreadInput(cur_tid, fg_tid, True))
        try:
            u32.AllowSetForegroundWindow(-1)
            u32.BringWindowToTop(h)
            u32.SetForegroundWindow(h)
        finally:
            if attached:
                u32.AttachThreadInput(cur_tid, fg_tid, False)
        return True
    except Exception:
        return False


def set_window_opacity(hwnd: int, alpha: float) -> bool:
    """Sets window layered alpha (0.30..1.00) via WS_EX_LAYERED + SetLayeredWindowAttributes."""
    if not hwnd or not hasattr(ctypes, "windll"):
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
    """Creates/updates a clean Desktop shortcut pointing to target_exe."""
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


def set_tool_window_style(hwnd: int) -> bool:
    """Marks a floating overlay HWND as WS_EX_TOOLWINDOW so it stays off Taskbar & Alt+Tab."""
    if not hwnd or not hasattr(ctypes, "windll"):
        return False
    try:
        user32 = ctypes.windll.user32
        ws_ex_toolwindow = 0x00000080
        ws_ex_appwindow = 0x00040000
        ex_style = user32.GetWindowLongW(wintypes.HWND(hwnd), _GWL_EXSTYLE)
        new_style = (ex_style | ws_ex_toolwindow) & ~ws_ex_appwindow
        user32.SetWindowLongW(wintypes.HWND(hwnd), _GWL_EXSTYLE, new_style)
        return True
    except Exception:
        return False


def move_window_pos(
    hwnd: int,
    x: int,
    y: int,
    w: Optional[int] = None,
    h: Optional[int] = None,
    topmost: bool = False,
) -> bool:
    """Moves (and optionally resizes) an overlay HWND without stealing focus."""
    if not hwnd or not hasattr(ctypes, "windll"):
        return False
    try:
        flags = _SWP_NOACTIVATE
        if not topmost:
            flags |= _SWP_NOZORDER
        insert_after = _HWND_TOPMOST if topmost else 0
        if w is None or h is None:
            flags |= _SWP_NOSIZE
            rw, rh = 0, 0
        else:
            rw, rh = max(40, int(w)), max(40, int(h))
        return bool(
            ctypes.windll.user32.SetWindowPos(
                wintypes.HWND(hwnd),
                wintypes.HWND(insert_after),
                int(x),
                int(y),
                rw,
                rh,
                flags,
            )
        )
    except Exception:
        return False


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", wintypes.RECT),
        ("rcWork", wintypes.RECT),
        ("dwFlags", wintypes.DWORD),
    ]


def get_primary_screen_wh() -> Tuple[int, int]:
    """Returns (width, height) of the primary monitor in physical pixels."""
    if not hasattr(ctypes, "windll"):
        return (1920, 1080)
    try:
        u32 = ctypes.windll.user32
        return (int(u32.GetSystemMetrics(0)) or 1920, int(u32.GetSystemMetrics(1)) or 1080)
    except Exception:
        return (1920, 1080)


def get_virtual_screen_rect() -> Tuple[int, int, int, int]:
    """Returns (x, y, w, h) bounding box covering all attached monitors in physical pixels."""
    if not hasattr(ctypes, "windll"):
        return (0, 0, 1920, 1080)
    try:
        u32 = ctypes.windll.user32
        vx = int(u32.GetSystemMetrics(76))  # SM_XVIRTUALSCREEN
        vy = int(u32.GetSystemMetrics(77))  # SM_YVIRTUALSCREEN
        vw = int(u32.GetSystemMetrics(78))  # SM_CXVIRTUALSCREEN
        vh = int(u32.GetSystemMetrics(79))  # SM_CYVIRTUALSCREEN
        if vw > 0 and vh > 0:
            return (vx, vy, vw, vh)
    except Exception:
        pass
    sw, sh = get_primary_screen_wh()
    return (0, 0, sw, sh)


def get_all_monitor_rects(work_area: bool = False) -> List[Tuple[int, int, int, int]]:
    """Enumerates (x, y, w, h) in physical pixels for every active monitor."""
    if not hasattr(ctypes, "windll"):
        return [(0, 0, 1920, 1080)]
    results: List[Tuple[int, int, int, int]] = []
    try:
        u32 = ctypes.windll.user32
        u32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
        u32.GetMonitorInfoW.restype = wintypes.BOOL

        monitor_enum_proc = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            wintypes.HMONITOR,
            wintypes.HDC,
            ctypes.POINTER(wintypes.RECT),
            wintypes.LPARAM,
        )
        u32.EnumDisplayMonitors.argtypes = [
            wintypes.HDC,
            ctypes.POINTER(wintypes.RECT),
            monitor_enum_proc,
            wintypes.LPARAM,
        ]
        u32.EnumDisplayMonitors.restype = wintypes.BOOL

        def _cb(hmon, _hdc, _lprc, _data):
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            if u32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                r = mi.rcWork if work_area else mi.rcMonitor
                w = int(r.right - r.left)
                h = int(r.bottom - r.top)
                if w > 0 and h > 0:
                    results.append((int(r.left), int(r.top), w, h))
            return True

        u32.EnumDisplayMonitors(None, None, monitor_enum_proc(_cb), 0)
    except Exception:
        pass
    if results:
        return results
    return [get_virtual_screen_rect()]


def get_monitor_rect_at_point(
    x: int,
    y: int,
    work_area: bool = False,
) -> Tuple[int, int, int, int]:
    """Returns (x, y, w, h) of the monitor nearest to physical screen point (x, y)."""
    if not hasattr(ctypes, "windll"):
        return (0, 0, 1920, 1080)
    try:
        u32 = ctypes.windll.user32
        u32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        u32.MonitorFromPoint.restype = wintypes.HMONITOR
        u32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MONITORINFO)]
        u32.GetMonitorInfoW.restype = wintypes.BOOL

        hmon = u32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)  # MONITOR_DEFAULTTONEAREST
        if hmon:
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            if u32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                r = mi.rcWork if work_area else mi.rcMonitor
                w = int(r.right - r.left)
                h = int(r.bottom - r.top)
                if w > 0 and h > 0:
                    return (int(r.left), int(r.top), w, h)
    except Exception:
        pass
    sw, sh = get_primary_screen_wh()
    return (0, 0, sw, sh)


def get_dpi_scale_at_point(x: int, y: int) -> float:
    """Returns effective DPI scale factor (e.g. 1.0, 1.25, 1.5, 2.0, 3.0) for monitor at (x, y)."""
    if not hasattr(ctypes, "windll"):
        return 1.0
    try:
        u32 = ctypes.windll.user32
        u32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        u32.MonitorFromPoint.restype = wintypes.HMONITOR
        hmon = u32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)
        if hmon:
            shcore = ctypes.windll.shcore
            shcore.GetDpiForMonitor.argtypes = [
                wintypes.HMONITOR,
                ctypes.c_int,
                ctypes.POINTER(wintypes.UINT),
                ctypes.POINTER(wintypes.UINT),
            ]
            shcore.GetDpiForMonitor.restype = ctypes.c_long
            dpi_x = wintypes.UINT(96)
            dpi_y = wintypes.UINT(96)
            if shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0:
                if dpi_x.value >= 72:
                    return max(0.75, min(4.0, float(dpi_x.value) / 96.0))
    except Exception:
        pass
    try:
        dpi_sys = int(ctypes.windll.user32.GetDpiForSystem())
        if dpi_sys >= 72:
            return max(0.75, min(4.0, float(dpi_sys) / 96.0))
    except Exception:
        pass
    return 1.0


def get_dpi_scale_for_hwnd(hwnd: Optional[int]) -> float:
    """Returns effective DPI scale factor for a Win32 HWND (supports 2K/4K/8K & mixed DPI)."""
    if not hwnd or not hasattr(ctypes, "windll"):
        return 1.0
    try:
        u32 = ctypes.windll.user32
        u32.GetDpiForWindow.argtypes = [wintypes.HWND]
        u32.GetDpiForWindow.restype = wintypes.UINT
        dpi = int(u32.GetDpiForWindow(wintypes.HWND(hwnd)))
        if dpi >= 72:
            return max(0.75, min(4.0, float(dpi) / 96.0))
    except Exception:
        pass
    rc = get_window_rect(hwnd)
    if rc is not None:
        return get_dpi_scale_at_point(rc[0] + rc[2] // 2, rc[1] + rc[3] // 2)
    return 1.0


def get_cursor_pos() -> Tuple[int, int]:
    """Returns current cursor (x, y) in screen coordinates."""
    if not hasattr(ctypes, "windll"):
        return (0, 0)
    try:
        pt = wintypes.POINT()
        ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
        return (int(pt.x), int(pt.y))
    except Exception:
        return (0, 0)


def _create_obsidian_menu_renderer(Drawing, Drawing2D, Forms, accent_rgb: Tuple[int, int, int] = (255, 146, 92)):
    """Custom WinForms ContextMenuStrip renderer using public .NET events (pythonnet-safe)."""
    ar, ag, ab = (int(accent_rgb[0]), int(accent_rgb[1]), int(accent_rgb[2]))
    bg_color = Drawing.Color.FromArgb(255, 20, 23, 38)

    renderer = Forms.ToolStripProfessionalRenderer()
    renderer.RoundedEdges = False

    def _on_bg(_s, e):
        b = Drawing.SolidBrush(bg_color)
        try:
            e.Graphics.FillRectangle(b, e.AffectedBounds)
        finally:
            b.Dispose()

    def _on_margin(_s, e):
        b = Drawing.SolidBrush(bg_color)
        try:
            e.Graphics.FillRectangle(b, e.AffectedBounds)
        finally:
            b.Dispose()

    def _on_border(_s, e):
        rc = e.AffectedBounds
        p_bg = Drawing.Pen(bg_color, 2.0)
        p_ac = Drawing.Pen(Drawing.Color.FromArgb(125, ar, ag, ab), 1.0)
        try:
            e.Graphics.DrawRectangle(p_bg, rc.X, rc.Y, rc.Width - 1, rc.Height - 1)
            e.Graphics.DrawRectangle(p_ac, rc.X, rc.Y, rc.Width - 1, rc.Height - 1)
        finally:
            p_bg.Dispose()
            p_ac.Dispose()

    def _on_item_bg(_s, e):
        g = e.Graphics
        bg_b = Drawing.SolidBrush(bg_color)
        try:
            g.FillRectangle(bg_b, 0, 0, e.Item.Width, e.Item.Height)
        finally:
            bg_b.Dispose()

        if not e.Item.Selected:
            return

        g.SmoothingMode = Drawing2D.SmoothingMode.AntiAlias
        rc = Drawing.Rectangle(6, 2, max(10, e.Item.Width - 12), max(10, e.Item.Height - 4))
        path = Drawing2D.GraphicsPath()
        r = 8
        path.AddArc(rc.X, rc.Y, r, r, 180, 90)
        path.AddArc(rc.Right - r, rc.Y, r, r, 270, 90)
        path.AddArc(rc.Right - r, rc.Bottom - r, r, r, 0, 90)
        path.AddArc(rc.X, rc.Bottom - r, r, r, 90, 90)
        path.CloseFigure()
        fill = Drawing.SolidBrush(Drawing.Color.FromArgb(52, ar, ag, ab))
        border = Drawing.Pen(Drawing.Color.FromArgb(150, ar, ag, ab), 1.0)
        try:
            g.FillPath(fill, path)
            g.DrawPath(border, path)
        finally:
            fill.Dispose()
            border.Dispose()
            path.Dispose()

    def _on_check(_s, e):
        # Xóa sạch ô tick xanh mặc định và vẽ lại nền/hover pill liền mạch trước khi chấm sáng
        _on_item_bg(_s, e)
        g = e.Graphics
        g.SmoothingMode = Drawing2D.SmoothingMode.AntiAlias
        cx = e.ImageRectangle.X + e.ImageRectangle.Width // 2
        cy = e.ImageRectangle.Y + e.ImageRectangle.Height // 2
        glow = Drawing.SolidBrush(Drawing.Color.FromArgb(78, ar, ag, ab))
        dot = Drawing.SolidBrush(Drawing.Color.FromArgb(255, ar, ag, ab))
        try:
            g.FillEllipse(glow, cx - 6, cy - 6, 12, 12)
            g.FillEllipse(dot, cx - 3, cy - 3, 6, 6)
        finally:
            glow.Dispose()
            dot.Dispose()

    def _on_sep(_s, e):
        g = e.Graphics
        bg_b = Drawing.SolidBrush(bg_color)
        p = Drawing.Pen(Drawing.Color.FromArgb(38, 255, 255, 255), 1.0)
        try:
            g.FillRectangle(bg_b, 0, 0, e.Item.Width, e.Item.Height)
            y = e.Item.Height // 2
            g.DrawLine(p, 12, y, max(14, e.Item.Width - 12), y)
        finally:
            bg_b.Dispose()
            p.Dispose()

    renderer.RenderToolStripBackground += _on_bg
    renderer.RenderImageMargin += _on_margin
    renderer.RenderToolStripBorder += _on_border
    renderer.RenderMenuItemBackground += _on_item_bg
    renderer.RenderItemCheck += _on_check
    renderer.RenderSeparator += _on_sep
    return renderer


class WinFormsTrayAndOverlayHost:
    """
    Lightweight WinForms STA thread hosting:
    1) System Tray NotifyIcon & Obsidian Glass context menu,
    2) Native WS_EX_LAYERED Desktop Pet window with click-through alpha, throw-drag & head-petting,
    3) Obsidian Glass right-click menu directly on the Desktop Pet,
    4) Full-screen drag-to-select rectangular flight zone overlay.
    """

    def __init__(self, icon_path: str, callbacks: dict) -> None:
        self._icon_path = icon_path
        self._cb = callbacks
        self._thread = None
        self._ctx_form = None
        self._pet_form = None
        self._pet_hwnd: int = 0
        self._notify_icon = None
        self._ready_evt = None
        self._last_error = ""

        self._drag_down = False
        self._drag_moved = False
        self._drag_start_pt = (0, 0)
        self._drag_samples: deque = deque(maxlen=5)
        self._last_click_ts: float = 0.0
        self._click_cycle_idx: int = 0
        self._rub_last_pt: Optional[Tuple[int, int]] = None
        self._rub_accum: float = 0.0
        self._rub_cooldown_until: float = 0.0
        self._happy_until: float = 0.0
        self._applied_pet_size: int = 220

    @property
    def pet_hwnd(self) -> int:
        return self._pet_hwnd

    @property
    def applied_pet_size(self) -> int:
        return self._applied_pet_size

    def get_happy_remaining(self) -> float:
        return max(0.0, self._happy_until - time.perf_counter())

    def start(self) -> None:
        import threading

        if self._thread is not None:
            return
        self._ready_evt = threading.Event()
        try:
            import clr  # noqa: F401
            import System.Threading as SThread

            t = SThread.Thread(SThread.ThreadStart(self._run_sta))
            t.SetApartmentState(SThread.ApartmentState.STA)
            t.IsBackground = True
            self._thread = t
            t.Start()
            self._ready_evt.wait(timeout=3.0)
        except Exception:
            self._ready_evt.set()

    def _get_accent_rgb(self) -> Tuple[int, int, int]:
        fn = self._cb.get("get_accent_rgb")
        if callable(fn):
            try:
                rgb = fn()
                if isinstance(rgb, (tuple, list)) and len(rgb) == 3:
                    return (int(rgb[0]), int(rgb[1]), int(rgb[2]))
            except Exception:
                pass
        return (255, 146, 92)

    def _run_sta(self) -> None:
        try:
            import clr

            clr.AddReference("System.Windows.Forms")
            clr.AddReference("System.Drawing")
            import System.Drawing as Drawing
            import System.Drawing.Drawing2D as Drawing2D
            import System.Windows.Forms as Forms

            Forms.Application.EnableVisualStyles()
            host = Forms.Form()
            host.ShowInTaskbar = False
            host.FormBorderStyle = Forms.FormBorderStyle.FixedToolWindow
            host.Opacity = 0.0
            host.StartPosition = Forms.FormStartPosition.Manual
            host.Location = Drawing.Point(-32000, -32000)
            host.Size = Drawing.Size(1, 1)
            _ = host.Handle
            self._ctx_form = host

            class _PetLayeredForm(Forms.Form):
                @property
                def CreateParams(self):
                    cp = super().CreateParams
                    cp.ExStyle |= 0x00080000 | 0x00000080 | 0x08000000
                    return cp

            pet_form = _PetLayeredForm()
            pet_form.FormBorderStyle = getattr(Forms.FormBorderStyle, "None")
            pet_form.ShowInTaskbar = False
            pet_form.TopMost = True
            pet_form.StartPosition = Forms.FormStartPosition.Manual
            pet_form.Location = Drawing.Point(-32000, -32000)
            pet_form.Size = Drawing.Size(self._applied_pet_size, self._applied_pet_size)
            pet_form.Cursor = Forms.Cursors.Hand
            pet_hwnd = int(pet_form.Handle.ToInt64())
            self._pet_hwnd = pet_hwnd
            u32_init = ctypes.windll.user32
            ex_cur = u32_init.GetWindowLongW(wintypes.HWND(pet_hwnd), _GWL_EXSTYLE)
            u32_init.SetWindowLongW(
                wintypes.HWND(pet_hwnd),
                _GWL_EXSTYLE,
                (ex_cur | _WS_EX_LAYERED | 0x00000080 | 0x08000000) & ~0x00040000,
            )

            def _pet_mouse_down(_s, e):
                if e.Button == Forms.MouseButtons.Left:
                    now = time.perf_counter()
                    pt = get_cursor_pos()
                    self._drag_down = True
                    self._drag_moved = False
                    self._drag_start_pt = pt
                    self._drag_samples.clear()
                    self._drag_samples.append((now, pt[0], pt[1]))
                    self._rub_last_pt = None
                    self._rub_accum = 0.0
                    self._fire("pet_drag_start")

            def _pet_mouse_move(_s, e):
                now = time.perf_counter()
                cx, cy = get_cursor_pos()
                if self._drag_down:
                    if abs(cx - self._drag_start_pt[0]) > 4 or abs(cy - self._drag_start_pt[1]) > 4:
                        self._drag_moved = True
                    self._drag_samples.append((now, cx, cy))
                    self._fire("pet_drag_move")
                    return

                # Xoa đầu (Hover petting)
                if self._rub_last_pt is not None and now >= self._rub_cooldown_until:
                    step_d = math.hypot(cx - self._rub_last_pt[0], cy - self._rub_last_pt[1])
                    if 1.0 <= step_d <= 48.0:
                        self._rub_accum += step_d
                        if self._rub_accum >= 85.0:
                            self._rub_accum = 0.0
                            self._rub_cooldown_until = now + 1.45
                            self._happy_until = now + 1.5
                            self._fire("pet_action", "affection")
                self._rub_last_pt = (cx, cy)

            def _pet_mouse_leave(_s, _e):
                self._rub_last_pt = None
                self._rub_accum = 0.0

            def _pet_mouse_up(_s, e):
                now = time.perf_counter()
                if e.Button == Forms.MouseButtons.Left and self._drag_down:
                    self._drag_down = False
                    throw_vx, throw_vy = 0.0, 0.0
                    if self._drag_moved and len(self._drag_samples) >= 2:
                        samples = [s for s in self._drag_samples if (now - s[0]) <= 0.16]
                        if len(samples) >= 2:
                            best_mag = 0.0
                            for idx in range(len(samples) - 1):
                                ta, xa, ya = samples[idx]
                                tb, xb, yb = samples[idx + 1]
                                dts = tb - ta
                                if dts >= 0.004:
                                    svx = (xb - xa) / dts
                                    svy = (yb - ya) / dts
                                    mag = math.hypot(svx, svy)
                                    if mag > best_mag:
                                        best_mag = mag
                                        throw_vx = max(-3600.0, min(3600.0, svx))
                                        throw_vy = max(-3600.0, min(3600.0, svy))
                    self._drag_samples.clear()
                    self._fire("pet_drag_end", throw_vx, throw_vy)

                    if not self._drag_moved:
                        is_dbl = (now - self._last_click_ts) < 0.36
                        self._last_click_ts = now
                        self._happy_until = now + 1.45
                        if is_dbl:
                            self._fire("pet_action", "elemental_cast")
                        else:
                            act = _CLICK_ACTION_CYCLE[self._click_cycle_idx % len(_CLICK_ACTION_CYCLE)]
                            self._click_cycle_idx += 1
                            self._fire("pet_action", act)
                elif e.Button == Forms.MouseButtons.Right:
                    cx, cy = get_cursor_pos()
                    get_mode = self._cb.get("get_pet_mode")
                    cur_mode = get_mode() if callable(get_mode) else "free"
                    if callable(self._cb.get("open_pet_menu")):
                        self._fire("open_pet_menu", cx, cy, cur_mode)
                    else:
                        self.show_pet_menu(cx, cy, cur_mode, self._get_accent_rgb())

            pet_form.MouseDown += _pet_mouse_down
            pet_form.MouseMove += _pet_mouse_move
            pet_form.MouseLeave += _pet_mouse_leave
            pet_form.MouseUp += _pet_mouse_up
            self._pet_form = pet_form

            # System Tray Icon & Obsidian Glass Menu
            tray = Forms.NotifyIcon()
            tray.Text = "Auto Fishing Pro"
            if self._icon_path and os.path.isfile(self._icon_path):
                tray.Icon = Drawing.Icon(self._icon_path)
            else:
                tray.Icon = Drawing.SystemIcons.Application

            menu = Forms.ContextMenuStrip()
            menu.BackColor = Drawing.Color.FromArgb(255, 20, 23, 38)
            menu.Renderer = _create_obsidian_menu_renderer(Drawing, Drawing2D, Forms, self._get_accent_rgb())
            menu.ShowImageMargin = True
            menu.Padding = Forms.Padding(2, 6, 2, 6)
            menu.Font = Drawing.Font("Segoe UI", 9.5, Drawing.FontStyle.Regular)
            menu.ForeColor = Drawing.Color.FromArgb(255, 240, 244, 255)

            def _add_tray(text, on_click, danger=False):
                it = Forms.ToolStripMenuItem(text)
                it.Padding = Forms.Padding(4, 4, 12, 4)
                it.ForeColor = (
                    Drawing.Color.FromArgb(255, 255, 134, 158)
                    if danger
                    else Drawing.Color.FromArgb(255, 240, 244, 255)
                )
                it.Click += on_click
                menu.Items.Add(it)
                return it

            _add_tray("Mở Auto Fishing Pro", lambda _s, _e: self._fire("open_app"))
            item_pet = _add_tray("Bật / Tắt Pet ngoài màn hình", lambda _s, _e: self._fire("toggle_pet"))
            item_startup = _add_tray("Tự khởi động cùng Windows", lambda _s, _e: self._fire("toggle_startup"))
            menu.Items.Add(Forms.ToolStripSeparator())
            _add_tray("Thoát hoàn toàn", lambda _s, _e: self._fire("exit_app"), danger=True)

            def _on_tray_opening(_s, _e):
                try:
                    menu.Renderer = _create_obsidian_menu_renderer(Drawing, Drawing2D, Forms, self._get_accent_rgb())
                    get_state = self._cb.get("get_menu_state")
                    st = get_state() if callable(get_state) else {}
                    item_pet.Checked = bool(st.get("pet_enabled", False))
                    item_startup.Checked = bool(st.get("startup_enabled", False))
                except Exception:
                    pass

            menu.Opening += _on_tray_opening
            menu.Opened += lambda _s, _e: apply_windows11_rounded_corners(int(menu.Handle.ToInt64()))
            if callable(self._cb.get("open_tray_menu")):
                def _on_tray_mouse_up(_s, e):
                    if e.Button == Forms.MouseButtons.Right:
                        cx, cy = get_cursor_pos()
                        self._fire("open_tray_menu", cx, cy)

                tray.MouseUp += _on_tray_mouse_up
            else:
                tray.ContextMenuStrip = menu
            tray.DoubleClick += lambda _s, _e: self._fire("open_app")
            tray.Visible = True
            self._notify_icon = tray

            if self._ready_evt is not None:
                self._ready_evt.set()
            Forms.Application.Run(host)
        except Exception as e:
            self._last_error = repr(e)
            if self._ready_evt is not None:
                self._ready_evt.set()

    def _fire(self, name: str, *args) -> None:
        import threading

        fn = self._cb.get(name)
        if callable(fn):
            threading.Thread(target=fn, args=args, daemon=True).start()

    def _invoke(self, fn) -> None:
        if self._ctx_form is None:
            return
        try:
            import System

            if self._ctx_form.InvokeRequired:
                self._ctx_form.BeginInvoke(System.Action(fn))
            else:
                fn()
        except Exception:
            pass

    def show_pet_menu(
        self,
        screen_x: int,
        screen_y: int,
        current_mode: str = "free",
        accent_rgb: Optional[Tuple[int, int, int]] = None,
    ) -> None:
        rgb = accent_rgb if accent_rgb is not None else self._get_accent_rgb()

        def _show():
            try:
                import System.Drawing as Drawing
                import System.Drawing.Drawing2D as Drawing2D
                import System.Windows.Forms as Forms

                menu = Forms.ContextMenuStrip()
                menu.Renderer = _create_obsidian_menu_renderer(Drawing, Drawing2D, Forms, rgb)
                menu.ShowImageMargin = True
                menu.DropShadowEnabled = True
                menu.Padding = Forms.Padding(2, 6, 2, 6)
                menu.Font = Drawing.Font("Segoe UI", 9.5, Drawing.FontStyle.Regular)
                menu.ForeColor = Drawing.Color.FromArgb(255, 240, 244, 255)

                def _add(text, checked=False, on_click=None, danger=False):
                    it = Forms.ToolStripMenuItem(text)
                    it.Checked = checked
                    it.Padding = Forms.Padding(4, 4, 14, 4)
                    it.ForeColor = (
                        Drawing.Color.FromArgb(255, 255, 134, 158)
                        if danger
                        else Drawing.Color.FromArgb(255, 240, 244, 255)
                    )
                    if on_click is not None:
                        it.Click += on_click
                    menu.Items.Add(it)
                    return it

                _add("Bay tự do toàn màn hình", current_mode == "free", lambda _s, _e: self._fire("set_pet_mode", "free"))
                _add("Đuổi theo chuột (Chơi đùa)", current_mode == "follow", lambda _s, _e: self._fire("set_pet_mode", "follow"))
                _add("Khoanh vùng bay (Kéo chuột)", current_mode == "region", lambda _s, _e: self.open_region_selector())
                _add("Đứng yên (Kéo · chọc ghẹo)", current_mode == "idle", lambda _s, _e: self._fire("set_pet_mode", "idle"))

                menu.Items.Add(Forms.ToolStripSeparator())

                _add("✨ Tung chiêu nguyên tố", False, lambda _s, _e: self._fire("pet_action", "elemental_cast"))
                _add("🎵 Ăn mừng / Xoay vòng", False, lambda _s, _e: self._fire("pet_action", "celebrate"))
                _add("💫 Hắt xì vui nhộn", False, lambda _s, _e: self._fire("pet_action", "sneeze"))

                menu.Items.Add(Forms.ToolStripSeparator())

                _add("Mở bảng điều khiển", False, lambda _s, _e: self._fire("open_app"))
                _add("Thu pet về trong app", False, lambda _s, _e: self._fire("disable_pet"))
                _add("Thoát hoàn toàn", False, lambda _s, _e: self._fire("exit_app"), danger=True)

                menu.Opened += lambda _s, _e: apply_windows11_rounded_corners(int(menu.Handle.ToInt64()))
                self._ctx_form.Activate()
                menu.Show(Drawing.Point(int(screen_x), int(screen_y)))
            except Exception:
                pass

        self._invoke(_show)

    def open_region_selector(self) -> None:
        def _open():
            try:
                import System.Drawing as Drawing
                import System.Windows.Forms as Forms

                vx, vy, vw, vh = get_virtual_screen_rect()
                cur_cx, cur_cy = get_cursor_pos()
                amx, amy, _, _ = get_monitor_rect_at_point(cur_cx, cur_cy, work_area=True)

                overlay = Forms.Form()
                overlay.FormBorderStyle = getattr(Forms.FormBorderStyle, "None")
                overlay.TopMost = True
                overlay.ShowInTaskbar = False
                overlay.StartPosition = Forms.FormStartPosition.Manual
                overlay.Bounds = Drawing.Rectangle(vx, vy, vw, vh)
                overlay.BackColor = Drawing.Color.FromArgb(15, 23, 42)
                overlay.Opacity = 0.34
                overlay.Cursor = Forms.Cursors.Cross
                overlay.KeyPreview = True

                sel = {
                    "down": False,
                    "x0": 0, "y0": 0, "x1": 0, "y1": 0,
                    "sx0": 0, "sy0": 0, "sx1": 0, "sy1": 0,
                }

                def _on_down(_s, e):
                    if e.Button == Forms.MouseButtons.Left:
                        sx, sy = get_cursor_pos()
                        sel["down"] = True
                        sel["x0"] = sel["x1"] = int(e.X)
                        sel["y0"] = sel["y1"] = int(e.Y)
                        sel["sx0"] = sel["sx1"] = int(sx)
                        sel["sy0"] = sel["sy1"] = int(sy)
                        overlay.Invalidate()
                    elif e.Button == Forms.MouseButtons.Right:
                        overlay.Close()

                def _on_move(_s, e):
                    if sel["down"]:
                        sx, sy = get_cursor_pos()
                        sel["x1"] = int(e.X)
                        sel["y1"] = int(e.Y)
                        sel["sx1"] = int(sx)
                        sel["sy1"] = int(sy)
                        overlay.Invalidate()

                def _on_up(_s, e):
                    if not sel["down"]:
                        return
                    sel["down"] = False
                    sx, sy = get_cursor_pos()
                    sel["sx1"] = int(sx)
                    sel["sy1"] = int(sy)
                    x0 = min(sel["sx0"], sel["sx1"])
                    y0 = min(sel["sy0"], sel["sy1"])
                    rw = abs(sel["sx1"] - sel["sx0"])
                    rh = abs(sel["sy1"] - sel["sy0"])
                    overlay.Close()
                    if rw >= 80 and rh >= 80:
                        self._fire("set_pet_region", (x0, y0, rw, rh))

                def _on_key(_s, e):
                    if e.KeyCode == Forms.Keys.Escape:
                        overlay.Close()

                def _on_paint(_s, e):
                    g = e.Graphics
                    if sel["down"]:
                        rx = min(sel["x0"], sel["x1"])
                        ry = min(sel["y0"], sel["y1"])
                        rw = max(1, abs(sel["x1"] - sel["x0"]))
                        rh = max(1, abs(sel["y1"] - sel["y0"]))
                        pen = Drawing.Pen(Drawing.Color.FromArgb(56, 189, 248), 3)
                        brush = Drawing.SolidBrush(Drawing.Color.FromArgb(70, 56, 189, 248))
                        try:
                            g.FillRectangle(brush, rx, ry, rw, rh)
                            g.DrawRectangle(pen, rx, ry, rw, rh)
                        finally:
                            pen.Dispose()
                            brush.Dispose()
                    font = Drawing.Font("Segoe UI", 14, Drawing.FontStyle.Bold)
                    txt_brush = Drawing.SolidBrush(Drawing.Color.White)
                    try:
                        pt_local = overlay.PointToClient(Drawing.Point(amx + 40, amy + 32))
                        g.DrawString(
                            "Giữ chuột trái kéo khoanh vùng bay cho Pet trên bất kỳ màn hình nào (ESC hoặc Chuột phải để hủy)",
                            font,
                            txt_brush,
                            Drawing.PointF(float(pt_local.X), float(pt_local.Y)),
                        )
                    finally:
                        font.Dispose()
                        txt_brush.Dispose()

                overlay.MouseDown += _on_down
                overlay.MouseMove += _on_move
                overlay.MouseUp += _on_up
                overlay.KeyDown += _on_key
                overlay.Paint += _on_paint
                overlay.Show()
                ov_hwnd = int(overlay.Handle.ToInt64())
                move_window_pos(ov_hwnd, vx, vy, vw, vh, topmost=True)
                overlay.Activate()
            except Exception:
                pass

        self._invoke(_open)

    def set_pet_visible(self, visible: bool) -> None:
        def _apply():
            try:
                if self._pet_form is None:
                    return
                if visible:
                    if not self._pet_form.Visible:
                        self._pet_form.Show()
                    hwnd = int(self._pet_form.Handle.ToInt64())
                    self._pet_hwnd = hwnd
                    u32 = ctypes.windll.user32
                    ex_cur = u32.GetWindowLongW(wintypes.HWND(hwnd), _GWL_EXSTYLE)
                    if not (ex_cur & _WS_EX_LAYERED):
                        u32.SetWindowLongW(
                            wintypes.HWND(hwnd),
                            _GWL_EXSTYLE,
                            (ex_cur | _WS_EX_LAYERED | 0x00000080 | 0x08000000) & ~0x00040000,
                        )
                    set_window_topmost(hwnd, True)
                else:
                    if self._pet_form.Visible:
                        blank = None
                        try:
                            import System.Drawing as Drawing
                            import System.Drawing.Imaging as Imaging

                            hwnd = int(self._pet_form.Handle.ToInt64())
                            blank = Drawing.Bitmap(4, 4, Imaging.PixelFormat.Format32bppPArgb)
                            _apply_layered_bitmap(hwnd, blank, None, None, 4)
                        except Exception:
                            pass
                        finally:
                            if blank is not None:
                                try:
                                    blank.Dispose()
                                except Exception:
                                    pass
                        self._pet_form.Hide()
            except Exception:
                pass

        self._invoke(_apply)

    def raise_pet_topmost(self) -> None:
        """Re-asserts HWND_TOPMOST without activating so the pet stays visibly above the app window."""
        def _raise():
            try:
                if self._pet_form is None or not self._pet_form.Visible:
                    return
                hwnd = int(self._pet_form.Handle.ToInt64())
                set_window_topmost(hwnd, True)
            except Exception:
                pass

        self._invoke(_raise)

    def move_pet_window(self, x: int, y: int) -> None:
        """Moves the Layered Pet window top-left to (x, y) without repainting its bitmap."""
        def _move():
            try:
                if self._pet_form is None or not self._pet_form.Visible:
                    return
                hwnd = int(self._pet_form.Handle.ToInt64())
                move_window_pos(hwnd, int(x), int(y))
            except Exception:
                pass

        self._invoke(_move)

    def move_pet_center(self, center_x: float, center_y: float, ensure_topmost: bool = False) -> None:
        """Moves the Layered Pet window at 60Hz centered on (center_x, center_y) using _applied_pet_size."""
        def _move():
            try:
                if self._pet_form is None or not self._pet_form.Visible:
                    return
                hwnd = int(self._pet_form.Handle.ToInt64())
                half = self._applied_pet_size / 2.0
                move_window_pos(
                    hwnd,
                    int(round(center_x - half)),
                    int(round(center_y - half)),
                    topmost=bool(ensure_topmost),
                )
            except Exception:
                pass

        self._invoke(_move)

    def update_pet_png_frame(
        self,
        png_bytes: bytes,
        size_px: int,
        center_x: Optional[float] = None,
        center_y: Optional[float] = None,
        force_pos: bool = False,
    ) -> None:
        """
        Blits a 32-bit PArgb Canvas 2D PNG onto the Layered Pet HWND.
        When size bucket changes or force_pos=True, atomically passes center-locked (left, top)
        in the same UpdateLayeredWindow call -> zero resize jitter.
        """
        if not png_bytes:
            return

        def _paint_png():
            if self._pet_form is None or not self._pet_form.Visible:
                return
            ms = None
            src_bmp = None
            pargb_bmp = None
            gfx = None
            try:
                import System.Drawing as Drawing
                import System.Drawing.Drawing2D as Drawing2D
                import System.Drawing.Imaging as Imaging
                import System.IO as IO

                ms = IO.MemoryStream(png_bytes)
                src_bmp = Drawing.Bitmap(ms)
                sz = max(64, int(size_px or src_bmp.Width))
                pargb_bmp = Drawing.Bitmap(sz, sz, Imaging.PixelFormat.Format32bppPArgb)
                gfx = Drawing.Graphics.FromImage(pargb_bmp)
                gfx.Clear(Drawing.Color.Transparent)
                gfx.CompositingMode = Drawing2D.CompositingMode.SourceOver
                gfx.InterpolationMode = Drawing2D.InterpolationMode.HighQualityBicubic
                gfx.DrawImage(src_bmp, 0, 0, sz, sz)
                gfx.Flush()

                need_pos = force_pos or (sz != self._applied_pet_size)
                dst_x: Optional[int] = None
                dst_y: Optional[int] = None
                if need_pos and center_x is not None and center_y is not None:
                    dst_x = int(round(center_x - sz / 2.0))
                    dst_y = int(round(center_y - sz / 2.0))

                hwnd = int(self._pet_form.Handle.ToInt64())
                if _apply_layered_bitmap(hwnd, pargb_bmp, dst_x, dst_y, sz):
                    self._applied_pet_size = sz
            except Exception:
                pass
            finally:
                for obj in (gfx, pargb_bmp, src_bmp, ms):
                    if obj is not None:
                        try:
                            obj.Dispose()
                        except Exception:
                            pass

        self._invoke(_paint_png)

    def update_pet_visual(
        self,
        x: int,
        y: int,
        size_px: int,
        mascot_id: str,
        theme: str,
        mascot_tint: bool,
        t_sec: float,
        yaw: int,
        is_escaping: bool,
        is_idle_sleepy: bool,
        blink: bool,
    ) -> None:
        """Fallback GDI+ renderer used only during cold --tray boot before WebView2 loads."""
        def _paint():
            from core.desktop_pet_renderer import render_pet_bitmap

            if self._pet_form is None or not self._pet_form.Visible:
                return
            bmp = None
            try:
                happy_rem = self.get_happy_remaining()
                bmp = render_pet_bitmap(
                    size_px=size_px,
                    mascot_id=mascot_id,
                    theme=theme,
                    mascot_tint=mascot_tint,
                    t_sec=t_sec,
                    yaw=yaw,
                    happy=happy_rem,
                    is_escaping=is_escaping,
                    is_idle_sleepy=is_idle_sleepy,
                    blink=blink,
                )
                hwnd = int(self._pet_form.Handle.ToInt64())
                if _apply_layered_bitmap(hwnd, bmp, int(x), int(y), int(size_px)):
                    self._applied_pet_size = int(size_px)
            except Exception:
                pass
            finally:
                if bmp is not None:
                    try:
                        bmp.Dispose()
                    except Exception:
                        pass

        self._invoke(_paint)

    def show_tray_balloon(self, title: str, text: str) -> None:
        def _tip():
            try:
                import System.Windows.Forms as Forms

                if self._notify_icon is not None:
                    self._notify_icon.ShowBalloonTip(2500, str(title), str(text), Forms.ToolTipIcon.Info)
            except Exception:
                pass

        self._invoke(_tip)

    def stop(self) -> None:
        def _quit():
            try:
                if self._pet_form is not None:
                    self._pet_form.Close()
                    self._pet_form = None
                if self._notify_icon is not None:
                    self._notify_icon.Visible = False
                    self._notify_icon.Dispose()
                    self._notify_icon = None
                if self._ctx_form is not None:
                    self._ctx_form.Close()
                    self._ctx_form = None
            except Exception:
                pass

        self._invoke(_quit)


class _POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _SIZE(ctypes.Structure):
    _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]


class _BLENDFUNCTION(ctypes.Structure):
    _fields_ = [
        ("BlendOp", ctypes.c_ubyte),
        ("BlendFlags", ctypes.c_ubyte),
        ("SourceConstantAlpha", ctypes.c_ubyte),
        ("AlphaFormat", ctypes.c_ubyte),
    ]


def _apply_layered_bitmap(
    hwnd: int,
    bmp,
    x: Optional[int],
    y: Optional[int],
    sz: int,
) -> bool:
    """Blits a 32-bit PArgb GDI+ Bitmap onto a WS_EX_LAYERED window (64-bit safe)."""
    import System

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int

    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL

    user32.UpdateLayeredWindow.argtypes = [
        wintypes.HWND,
        wintypes.HDC,
        ctypes.POINTER(_POINT),
        ctypes.POINTER(_SIZE),
        wintypes.HDC,
        ctypes.POINTER(_POINT),
        wintypes.COLORREF,
        ctypes.POINTER(_BLENDFUNCTION),
        wintypes.DWORD,
    ]
    user32.UpdateLayeredWindow.restype = wintypes.BOOL

    screen_dc = user32.GetDC(None)
    mem_dc = gdi32.CreateCompatibleDC(screen_dc)
    hbitmap = wintypes.HBITMAP(bmp.GetHbitmap(System.Drawing.Color.FromArgb(0)).ToInt64())
    old_obj = gdi32.SelectObject(mem_dc, hbitmap)
    try:
        pt_dst = _POINT(int(x), int(y)) if (x is not None and y is not None) else None
        pt_dst_ptr = ctypes.byref(pt_dst) if pt_dst is not None else None
        size_dst = _SIZE(int(sz), int(sz))
        pt_src = _POINT(0, 0)
        blend = _BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, alpha=255, AC_SRC_ALPHA
        ok = user32.UpdateLayeredWindow(
            wintypes.HWND(hwnd),
            screen_dc,
            pt_dst_ptr,
            ctypes.byref(size_dst),
            mem_dc,
            ctypes.byref(pt_src),
            0,
            ctypes.byref(blend),
            2,  # ULW_ALPHA
        )
        return bool(ok)
    finally:
        gdi32.SelectObject(mem_dc, old_obj)
        gdi32.DeleteObject(hbitmap)
        gdi32.DeleteDC(mem_dc)
        user32.ReleaseDC(None, screen_dc)
