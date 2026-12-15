"""Backward-compatible re-export shim for `core.platform.path_utils`."""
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

__all__ = [
    "get_base_dir",
    "get_config_path",
    "get_digits_dir",
    "get_farm_assets_dir",
    "get_farm_config_path",
    "get_logs_dir",
    "get_pet_state_path",
    "get_ui_dir",
]