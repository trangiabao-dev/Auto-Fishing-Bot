"""
Windows Registry auto-start helper for Auto Fishing Pro (--tray background pet mode).
Uses HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run (no Admin rights required).
"""
from __future__ import annotations

import os
import sys
from typing import Callable, Optional

try:
    import winreg
except ImportError:  # pragma: no cover - non-Windows fallback
    winreg = None  # type: ignore

STARTUP_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
STARTUP_VALUE_NAME = "AutoFishingPro"

_CONSOLE_PYTHON_NAMES = frozenset({"python.exe", "python3.exe"})
_ALL_PYTHON_NAMES = frozenset({"python.exe", "python3.exe", "pythonw.exe", "pythonw3.exe"})


def resolve_gui_python_executable(
    executable: Optional[str] = None,
    path_exists: Callable[[str], bool] = os.path.isfile,
) -> str:
    """
    Maps console `python.exe` to sibling GUI `pythonw.exe` when available so
    background `--tray` startup and relaunches never spawn a Console/CMD window.
    """
    exe = os.path.abspath(executable or sys.executable)
    base = os.path.basename(exe).lower()
    if base in _CONSOLE_PYTHON_NAMES:
        candidate = os.path.join(os.path.dirname(exe), "pythonw.exe")
        if path_exists(candidate):
            return candidate
    return exe


def _extract_command_executable(command: str) -> str:
    """Extracts the leading executable path from a Windows Run Registry command."""
    text = (command or "").strip()
    if not text:
        return ""
    if text.startswith('"'):
        end = text.find('"', 1)
        return text[1:end] if end > 1 else text.strip('"')
    return text.split(None, 1)[0]


def build_startup_command(
    executable: Optional[str] = None,
    script_path: Optional[str] = None,
    is_frozen: Optional[bool] = None,
    path_exists: Callable[[str], bool] = os.path.isfile,
) -> str:
    """Builds the Windows Run command string with `--tray` flag (always windowless)."""
    frozen = getattr(sys, "frozen", False) if is_frozen is None else bool(is_frozen)
    exe = executable or sys.executable
    if frozen:
        return f'"{os.path.abspath(exe)}" --tray'

    gui_exe = resolve_gui_python_executable(exe, path_exists=path_exists)
    script = script_path or os.path.abspath(
        os.path.join(os.path.dirname(os.path.dirname(__file__)), "app_gui.py")
    )
    return f'"{gui_exe}" "{os.path.abspath(script)}" --tray'


def get_windows_startup_command() -> Optional[str]:
    """Reads the current HKCU Run command for AutoFishingPro, or None if not registered."""
    if winreg is None:
        return None
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, STARTUP_REG_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, STARTUP_VALUE_NAME)
            cleaned = str(val).strip()
            return cleaned or None
    except FileNotFoundError:
        return None
    except Exception:
        return None


def is_windows_startup_enabled() -> bool:
    """Returns True if AutoFishingPro is registered in HKCU Run."""
    return bool(get_windows_startup_command())


def set_windows_startup(
    enabled: bool,
    executable: Optional[str] = None,
    script_path: Optional[str] = None,
    is_frozen: Optional[bool] = None,
    path_exists: Callable[[str], bool] = os.path.isfile,
) -> bool:
    """Enables or disables automatic background startup on Windows login."""
    if winreg is None:
        return False
    try:
        if enabled:
            cmd = build_startup_command(
                executable=executable,
                script_path=script_path,
                is_frozen=is_frozen,
                path_exists=path_exists,
            )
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


def sync_windows_startup_command(
    executable: Optional[str] = None,
    script_path: Optional[str] = None,
    is_frozen: Optional[bool] = None,
    path_exists: Callable[[str], bool] = os.path.isfile,
) -> bool:
    """
    Self-heals an existing Startup Registry entry (e.g. legacy `python.exe` -> `pythonw.exe`).
    Returns True if the Registry value was updated, False if disabled or already up to date.
    """
    current = get_windows_startup_command()
    if not current:
        return False

    frozen = getattr(sys, "frozen", False) if is_frozen is None else bool(is_frozen)
    if not frozen:
        # Preserve a valid packaged `.exe` startup entry when briefly testing from dev Python.
        cur_exe = _extract_command_executable(current)
        cur_base = os.path.basename(cur_exe).lower()
        if cur_exe and cur_base.endswith(".exe") and cur_base not in _ALL_PYTHON_NAMES and path_exists(cur_exe):
            return False

    expected = build_startup_command(
        executable=executable,
        script_path=script_path,
        is_frozen=frozen,
        path_exists=path_exists,
    )
    if current.strip() == expected.strip():
        return False

    return set_windows_startup(
        True,
        executable=executable,
        script_path=script_path,
        is_frozen=frozen,
        path_exists=path_exists,
    )