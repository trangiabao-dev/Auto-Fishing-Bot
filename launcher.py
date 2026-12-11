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
    """Tự động gỡ cờ chặn Mark of the Web (Zone.Identifier) của Windows trước khi nạp pythonnet."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    base_dir = _resolve_base_dir()
    for root, _, files in os.walk(base_dir):
        for fname in files:
            if fname.lower().endswith((".dll", ".pyd", ".exe")):
                zone_stream = os.path.join(root, fname) + ":Zone.Identifier"
                try:
                    if os.path.exists(zone_stream):
                        os.remove(zone_stream)
                except OSError:
                    pass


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