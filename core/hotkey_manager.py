import ctypes
import threading
from ctypes import wintypes
from typing import Callable, Optional

import keyboard


def is_game_or_emulator_foreground() -> bool:
    """Returns True if the active foreground window belongs to Play Together, an emulator, or AutoFishingBot."""
    try:
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False

        cls_buf = ctypes.create_unicode_buffer(256)
        root_hwnd = user32.GetAncestor(hwnd, 2) or hwnd  # GA_ROOT = 2

        for h in {hwnd, root_hwnd}:
            user32.GetClassNameW(h, cls_buf, 256)
            cls_name = cls_buf.value.strip()
            if cls_name in (
                "LDPlayerMainFrame",
                "RenderWindow",
                "subWin",
                "Qt5154QWindowOwnDCIcon",
                "UnityWndClass",
                "TkTopLevel",
            ):
                return True
            tlen = user32.GetWindowTextLengthW(h)
            if tlen > 0:
                tbuf = ctypes.create_unicode_buffer(tlen + 1)
                user32.GetWindowTextW(h, tbuf, tlen + 1)
                title = tbuf.value.strip().lower()
                if any(
                    k in title
                    for k in ("ldplayer", "dnplayer", "bluestacks", "play together", "playtogether", "auto fishing bot")
                ):
                    return True
        return False
    except Exception:
        return False


class HotkeyManager:
    """
    Registers and listens for global hotkeys across the entire operating system.
    Supports non-blocking async dispatch and conditional key suppression so hotkeys
    like F1/F2 do not leak into emulators (e.g., LDPlayer 9 F2 = Recent Apps).
    """

    def __init__(self):
        self._registered_hotkeys = []
        self._unhook_fns = []
        self._down_keys = set()
        self._lock = threading.Lock()

    def register(
        self,
        hotkey: str,
        callback: Callable[[], None],
        suppress: bool = False,
        suppress_when: Optional[Callable[[], bool]] = None,
    ):
        """
        Registers a global hotkey with a callback.

        Args:
            hotkey: Key name or combination, e.g., 'f1', 'f2'
            callback: Function to invoke when pressed (dispatched async on daemon thread)
            suppress: Always suppress key event from passing to other apps
            suppress_when: Optional predicate evaluated on hook; returns True to swallow key event
        """
        key_norm = hotkey.strip().lower()
        try:
            if "+" not in key_norm and (suppress or suppress_when is not None):
                def _handler(event):
                    etype = getattr(event, "event_type", "down")
                    do_block = bool(suppress or (suppress_when is not None and suppress_when()))
                    if etype == "up":
                        with self._lock:
                            self._down_keys.discard(key_norm)
                        return not do_block
                    with self._lock:
                        already_down = key_norm in self._down_keys
                        self._down_keys.add(key_norm)
                    if not already_down:
                        threading.Thread(target=callback, daemon=True).start()
                    return not do_block

                rm = keyboard.hook_key(key_norm, _handler, suppress=True)
                self._unhook_fns.append(rm)
            else:
                keyboard.add_hotkey(
                    key_norm,
                    lambda: threading.Thread(target=callback, daemon=True).start(),
                    suppress=suppress,
                )
            self._registered_hotkeys.append(key_norm)
        except Exception as e:
            print(f"[LỖI HOTKEY] Không thể đăng ký phím tắt '{hotkey}': {e}")
            print("Gợi ý: Hãy thử chạy terminal bằng quyền Administrator nếu bị chặn.")

    def unregister_all(self):
        """Unregisters all hook listeners."""
        for rm in self._unhook_fns:
            try:
                rm()
            except Exception:
                pass
        self._unhook_fns.clear()
        with self._lock:
            self._down_keys.clear()
        try:
            keyboard.unhook_all()
            self._registered_hotkeys.clear()
        except Exception:
            pass
