"""Backward-compatible re-export shim for `core.platform.startup_win32`."""
from core.platform.startup_win32 import (
    STARTUP_REG_PATH,
    STARTUP_VALUE_NAME,
    build_startup_command,
    get_windows_startup_command,
    is_windows_startup_enabled,
    resolve_gui_python_executable,
    set_windows_startup,
    sync_windows_startup_command,
    winreg,
)

__all__ = [
    "STARTUP_REG_PATH",
    "STARTUP_VALUE_NAME",
    "build_startup_command",
    "get_windows_startup_command",
    "is_windows_startup_enabled",
    "resolve_gui_python_executable",
    "set_windows_startup",
    "sync_windows_startup_command",
    "winreg",
]