"""
Thin executable launcher for AutoFishingBot.

PyInstaller bundles all heavy third-party & standard-library dependencies into `_internal/`,
while excluding `app_gui`, `bot_engine`, `core`, and `ui` from the frozen archive so that
updates downloaded from GitHub to disk take effect immediately on restart.
"""
import ctypes
import ctypes.wintypes
import dataclasses
import datetime
import enum
import hashlib
import io
import json
import logging
import logging.handlers
import math
import os

_WV2_BG_FLAGS = (
    "--disable-features=CalculateNativeWinOcclusion "
    "--disable-background-timer-throttling "
    "--disable-renderer-backgrounding "
    "--disable-backgrounding-occluded-windows"
)
_cur_wv2 = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "").strip()
if "--disable-background-timer-throttling" not in _cur_wv2:
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"{_cur_wv2} {_WV2_BG_FLAGS}".strip()

import pathlib
import platform
import queue
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import winsound
import zipfile


def _resolve_base_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _unblock_zone_identifiers() -> None:
    """Ép xóa luồng Zone.Identifier (Mark of the Web) bằng Windows API trước khi nạp pythonnet."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    base_dir = _resolve_base_dir()
    delete_file = ctypes.windll.kernel32.DeleteFileW
    for root, _, files in os.walk(base_dir):
        for fname in files:
            if fname.lower().endswith((".dll", ".pyd", ".exe", ".config")):
                zone_stream = os.path.join(root, fname) + ":Zone.Identifier"
                delete_file(zone_stream)


_unblock_zone_identifiers()

# Third-party runtime dependencies frozen into _internal/
import clr  # noqa: F401
import cv2  # noqa: F401
import keyboard  # noqa: F401
import mss  # noqa: F401
import numpy  # noqa: F401
import pydirectinput  # noqa: F401
import webview  # noqa: F401
import webview.platforms.winforms  # noqa: F401


def main() -> None:
    base_dir = _resolve_base_dir()
    if base_dir not in sys.path:
        sys.path.insert(0, base_dir)
    os.chdir(base_dir)

    import app_gui

    app_gui.main()


if __name__ == "__main__":
    main()