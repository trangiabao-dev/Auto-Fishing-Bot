"""Platform & infrastructure services: paths, audit logging, error catalog, startup, single-instance."""
from core.platform.audit_logger import AuditLogger
from core.platform.error_catalog import ERROR_SPECS, ErrorReporter, ErrorSpec
from core.platform.path_utils import (
    get_base_dir,
    get_config_path,
    get_digits_dir,
    get_farm_assets_dir,
    get_farm_config_path,
    get_logs_dir,
    get_pet_state_path,
    get_ui_dir,
)
from core.platform.single_instance import SingleInstanceGuard
from core.platform.startup_win32 import (
    build_startup_command,
    is_windows_startup_enabled,
    resolve_gui_python_executable,
    set_windows_startup,
    sync_windows_startup_command,
)

__all__ = [
    "AuditLogger",
    "ERROR_SPECS",
    "ErrorReporter",
    "ErrorSpec",
    "SingleInstanceGuard",
    "build_startup_command",
    "get_base_dir",
    "get_config_path",
    "get_digits_dir",
    "get_farm_assets_dir",
    "get_farm_config_path",
    "get_logs_dir",
    "get_pet_state_path",
    "get_ui_dir",
    "is_windows_startup_enabled",
    "resolve_gui_python_executable",
    "set_windows_startup",
    "sync_windows_startup_command",
]