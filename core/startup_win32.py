"""
Windows Registry auto-start helper for Auto Fishing Pro (--tray background pet mode).
Uses HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run (no Admin rights required).
"""
from __future__ import annotations

import os
import sys
from typing import Optional

try:
    import winreg
except ImportError:  # pragma: no cover - non-Windows fallback
    winreg = None  # type: ignore

STARTUP_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_VALUE_NAME = "AutoFishingPro"


def build_startup_command(
    executable: Optional[str] = None,
    script_path: Optional[str] = None,
    is_frozen: Optional[bool] = None,
) -> str:
    """Builds the Windows Run command string with `--tray` flag."""
    frozen = getattr(sys, "frozen", False) if is_frozen is None else bool(is_frozen)
    exe = executable or sys.executable
    if frozen:
        return f'"{os.path.abspath(exe)}" --tray'

    script = script_path or os.path.abspath(os.path.join(os.path.dirname(os.path.dirname(__file__)), "app_gui.py"))
    return f'"{os.path.abspath(exe)}" "{os.path.abspath(script)}" --tray'


def is_windows_startup_enabled() -> bool:
    """Returns True if AutoFishingPro is registered in HKCU Run."""
    if winreg is None:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, STARTUP_VALUE_NAME)
            return bool(str(val).strip())
    except FileNotFoundError:
        return False
    except Exception:
        return False


def set_windows_startup(
    enabled: bool,
    executable: Optional[str] = None,
    script_path: Optional[str] = None,
    is_frozen: Optional[bool] = None,
) -> bool:
    """Enables or disables automatic background startup on Windows login."""
    if winreg is None:
        return False
    try:
        if enabled:
            cmd = build_startup_command(executable=executable, script_path=script_path, is_frozen=is_frozen)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH) as key:
                winreg.SetValueEx(key, STARTUP_VALUE_NAME, 0, winreg.REG_SZ, cmd)
            return True

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH, 0, winreg.KEY_SET_VALUE) as key:
            try:
                winreg.DeleteValue(key, STARTUP_VALUE_NAME)
            except FileNotFoundError:
                pass
        return True
    except Exception:
        return False
