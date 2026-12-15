"""
Path resolution utilities for Auto Fishing Pro.
Resolves project root reliably across source mode, subpackages, and PyInstaller builds.
"""
from __future__ import annotations

import os
import sys


def get_base_dir() -> str:
    """
    Returns the project root directory.
    - Frozen PyInstaller build: directory containing the executable.
    - Source mode: walks upward to locate the root marker (`app_gui.py` or `ui/`).
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))

    cur = os.path.dirname(os.path.abspath(__file__))
    for _ in range(5):
        if os.path.isfile(os.path.join(cur, "app_gui.py")) or os.path.isdir(os.path.join(cur, "ui")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get_config_path() -> str:
    """Returns the absolute path to root config.json."""
    return os.path.join(get_base_dir(), "config.json")


def get_pet_state_path() -> str:
    """Returns the absolute path to config/pet_state.json."""
    return os.path.join(get_base_dir(), "config", "pet_state.json")


def get_ui_dir() -> str:
    """Returns the absolute path to ui/ directory."""
    return os.path.join(get_base_dir(), "ui")


def get_farm_assets_dir() -> str:
    """Returns the absolute path to assets/farm."""
    base = get_base_dir()
    target = os.path.join(base, "assets", "farm")
    if os.path.exists(target):
        return target
    internal_target = os.path.join(base, "_internal", "assets", "farm")
    if os.path.exists(internal_target):
        return internal_target
    return target


def get_farm_config_path() -> str:
    """Returns the absolute path to config/farm_config.json."""
    return os.path.join(get_base_dir(), "config", "farm_config.json")


def get_digits_dir() -> str:
    """Returns the absolute path to digits templates."""
    return os.path.join(get_farm_assets_dir(), "digits")


def get_logs_dir() -> str:
    """Returns the absolute path to the logs directory."""
    return os.path.join(get_base_dir(), "logs")