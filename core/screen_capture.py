import ctypes
import os
import time
from ctypes import wintypes
import numpy as np
import mss
from typing import Optional, Tuple, Dict, Any

# Ensure process is Per-Monitor DPI Aware to prevent scaling issues on Windows (125%, 150%)
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


_EMULATOR_BLACKLIST = (
    "antigravity", "vision bot", "toolpt", "auto fishing bot", "auto fishing pro", "auto-fishing-bot",
    "chrome", "firefox", "edge", "visual studio", "code", "github",
    "discord", "explorer", "notepad",
)


def _get_win_text(hwnd: int) -> str:
    user32 = ctypes.windll.user32
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buff = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buff, length + 1)
    return buff.value.strip()


def _get_win_class(hwnd: int) -> str:
    buff = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetClassNameW(hwnd, buff, 256)
    return buff.value.strip()


def _get_win_rect(hwnd: int) -> Tuple[int, int, int, int]:
    rect = wintypes.RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return (int(rect.left), int(rect.top), int(rect.right - rect.left), int(rect.bottom - rect.top))


def has_pc_play_together_window() -> bool:
    """Returns True if a visible, non-minimized PC Steam/Unity Play Together window is open."""
    try:
        user32 = ctypes.windll.user32
        found = False
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def enum_cb(hwnd, _lparam):
            nonlocal found
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            title = _get_win_text(hwnd).lower()
            if not title or any(b in title for b in _EMULATOR_BLACKLIST):
                return True
            cls = _get_win_class(hwnd)
            if cls == "UnityWndClass" and ("play together" in title or "playtogether" in title):
                found = True
                return False
            return True

        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
        return found
    except Exception:
        return False


def find_emulator_window_and_rect() -> Tuple[Optional[int], Optional[Tuple[int, int, int, int]]]:
    """
    Locates the emulator top-level HWND and its inner Android render viewport
    (e.g., LDPlayer 9 'TheRender' / 'RenderWindow' or BlueStacks 'HD-Player').
    """
    try:
        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
        parent_hwnd: Optional[int] = None
        parent_rect: Tuple[int, int, int, int] = (0, 0, 0, 0)

        def enum_top(hwnd, _lparam):
            nonlocal parent_hwnd, parent_rect
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            title = _get_win_text(hwnd).lower()
            cls = _get_win_class(hwnd)
            if any(b in title for b in _EMULATOR_BLACKLIST):
                return True
            is_emu_cls = cls in ("LDPlayerMainFrame", "Qt5154QWindowOwnDCIcon")
            is_emu_title = any(k in title for k in ("ldplayer", "dnplayer", "bluestacks"))
            if is_emu_cls or is_emu_title:
                r = _get_win_rect(hwnd)
                if r[2] >= 320 and r[3] >= 240:
                    parent_hwnd = hwnd
                    parent_rect = r
                    return False
            return True

        user32.EnumWindows(WNDENUMPROC(enum_top), 0)
        if parent_hwnd is None:
            return (None, None)

        preferred_rect: Optional[Tuple[int, int, int, int]] = None
        largest_child: Optional[Tuple[int, int, int, int]] = None
        largest_area = 0
        parent_area = max(1, parent_rect[2] * parent_rect[3])

        def enum_child(ch, _lparam):
            nonlocal preferred_rect, largest_child, largest_area
            if not user32.IsWindowVisible(ch):
                return True
            r = _get_win_rect(ch)
            if r[2] < 320 or r[3] < 240:
                return True
            ctitle = _get_win_text(ch).lower()
            ccls = _get_win_class(ch).lower()
            if ccls in ("renderwindow", "subwin") or ctitle in ("therender", "hd-player", "sub") or "bluestacksapp" in ccls:
                preferred_rect = r
                return False
            area = r[2] * r[3]
            if area > largest_area and area >= 0.50 * parent_area:
                largest_area = area
                largest_child = r
            return True

        user32.EnumChildWindows(parent_hwnd, WNDENUMPROC(enum_child), 0)
        if preferred_rect is not None:
            return (parent_hwnd, preferred_rect)
        if largest_child is not None:
            return (parent_hwnd, largest_child)

        client = wintypes.RECT()
        if user32.GetClientRect(parent_hwnd, ctypes.byref(client)):
            pt = wintypes.POINT(0, 0)
            user32.ClientToScreen(parent_hwnd, ctypes.byref(pt))
            cw = int(client.right - client.left)
            ch = int(client.bottom - client.top)
            if cw >= 320 and ch >= 240:
                return (parent_hwnd, (int(pt.x), int(pt.y), cw, ch))
        return (parent_hwnd, parent_rect)
    except Exception:
        return (None, None)


def find_emulator_render_rect() -> Optional[Tuple[int, int, int, int]]:
    """Returns only the inner render viewport rect of an open emulator window."""
    return find_emulator_window_and_rect()[1]


def find_bot_window_rect() -> Optional[Tuple[int, int, int, int]]:
    """Returns screen rect (x, y, w, h) of this process's visible Auto Fishing Bot GUI window, if open."""
    try:
        user32 = ctypes.windll.user32
        cur_pid = os.getpid()
        found_rect: Optional[Tuple[int, int, int, int]] = None
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)

        def enum_cb(hwnd, _lparam):
            nonlocal found_rect
            if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return True
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if int(pid.value) != cur_pid:
                return True
            title = _get_win_text(hwnd).lower()
            if "auto fishing bot" in title or "auto fishing pro" in title:
                r = _get_win_rect(hwnd)
                if r[2] >= 180 and r[3] >= 100:
                    found_rect = r
                    return False
            return True

        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
        return found_rect
    except Exception:
        return None


class ScreenCapturer:
    """
    High-performance screen capturer utilizing 'mss'.
    Captures either full screen, an emulator inner viewport, or a specified Region of Interest (ROI).
    """

    def __init__(self, emulator_mode: bool = False):
        self._sct = mss.mss()
        # Default to primary monitor
        self.primary_monitor = self._sct.monitors[1] if len(self._sct.monitors) > 1 else self._sct.monitors[0]
        self._emulator_mode = bool(emulator_mode)
        self._cached_emu_rect: Optional[Tuple[int, int, int, int]] = None
        self._cached_emu_ts: float = 0.0
        self._cached_bot_rect: Optional[Tuple[int, int, int, int]] = None
        self._cached_bot_ts: float = 0.0

    def set_emulator_mode(self, enabled: bool) -> None:
        self._emulator_mode = bool(enabled)
        self._cached_emu_rect = None
        self._cached_emu_ts = 0.0

    def get_bot_window_rect(self, max_age_s: float = 0.5) -> Optional[Tuple[int, int, int, int]]:
        """Returns cached screen rect of the bot's own GUI window (refreshed at most every max_age_s)."""
        now = time.monotonic()
        if (now - self._cached_bot_ts) >= max_age_s:
            self._cached_bot_rect = find_bot_window_rect()
            self._cached_bot_ts = now
        return self._cached_bot_rect

    def get_emulator_viewport(self, max_age_s: float = 0.5) -> Optional[Tuple[int, int, int, int]]:
        """Returns cached emulator inner viewport clamped safely inside virtual desktop bounds."""
        now = time.monotonic()
        if self._cached_emu_rect is None or (now - self._cached_emu_ts) >= max_age_s:
            raw = find_emulator_render_rect()
            if raw is not None:
                vdesk = self._sct.monitors[0]
                vx0, vy0 = int(vdesk["left"]), int(vdesk["top"])
                vx1, vy1 = vx0 + int(vdesk["width"]), vy0 + int(vdesk["height"])
                x0 = max(vx0, raw[0])
                y0 = max(vy0, raw[1])
                x1 = min(vx1, raw[0] + raw[2])
                y1 = min(vy1, raw[1] + raw[3])
                if (x1 - x0) >= 320 and (y1 - y0) >= 240:
                    self._cached_emu_rect = (x0, y0, x1 - x0, y1 - y0)
                else:
                    self._cached_emu_rect = None
            else:
                self._cached_emu_rect = None
            self._cached_emu_ts = now
        return self._cached_emu_rect

    def capture(self, region: Optional[Tuple[int, int, int, int]] = None) -> Tuple[np.ndarray, Tuple[int, int]]:
        """
        Captures the screen, emulator inner viewport (when emulator_mode=True), or specified region.

        Args:
            region: Optional tuple (x, y, width, height). If None, captures emulator viewport or primary monitor.

        Returns:
            Tuple of:
                - frame: np.ndarray in BGR format (ready for OpenCV)
                - offset: (origin_x, origin_y) relative to the screen, used to convert local coords to global coords.
        """
        if region:
            x, y, w, h = region
            monitor_box = {"top": int(y), "left": int(x), "width": int(w), "height": int(h)}
            offset = (int(x), int(y))
        elif self._emulator_mode:
            vp = self.get_emulator_viewport()
            if vp is not None:
                monitor_box = {"top": int(vp[1]), "left": int(vp[0]), "width": int(vp[2]), "height": int(vp[3])}
                offset = (int(vp[0]), int(vp[1]))
            else:
                monitor_box = self.primary_monitor
                offset = (monitor_box["left"], monitor_box["top"])
        else:
            monitor_box = self.primary_monitor
            offset = (monitor_box["left"], monitor_box["top"])

        # Capture raw image (BGRA)
        sct_img = self._sct.grab(monitor_box)
        # Convert to numpy array and drop alpha channel (BGRA -> BGR)
        frame = np.array(sct_img, dtype=np.uint8)[:, :, :3]
        return frame, offset

    def close(self):
        """Release mss instance."""
        if hasattr(self, "_sct") and self._sct:
            self._sct.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()
