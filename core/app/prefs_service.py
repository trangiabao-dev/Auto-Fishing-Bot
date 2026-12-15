"""UI preferences, theme/mascot discovery, and JSON configuration persistence."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Optional, Set, Tuple

from core.contracts.interfaces import IErrorReporter
from core.platform.path_utils import get_base_dir

VALID_UI_LOGSTYLES: Set[str] = {"dot", "editorial", "glass"}
VALID_FACE_SLOT_IDS: Tuple[str, ...] = ("custom_1", "custom_2", "custom_3")
VALID_PET_MODES: Tuple[str, ...] = ("free", "follow", "region", "idle")

THEME_ACCENT_RGB: Dict[str, Tuple[int, int, int]] = {
    "firefly": (99, 220, 255),
    "sunset": (255, 184, 112),
    "pearl": (108, 234, 226),
    "sakura_night": (244, 158, 192),
    "moon_smoke": (234, 168, 240),
    "lavender_mist": (242, 170, 216),
    "zodiac_cancer": (139, 232, 255),
    "element_pyro": (255, 146, 92),
    "element_electro": (196, 156, 255),
    "element_hydro": (110, 214, 255),
    "element_geo": (245, 204, 108),
    "element_dendro": (164, 240, 130),
    "element_cryo": (156, 226, 255),
    "element_anemo": (116, 236, 210),
}


def discover_ui_themes(base_dir: Optional[str] = None) -> Set[str]:
    """Auto-discovers theme IDs from all CSS files under ui/chu_de/ recursively."""
    base: Set[str] = {
        "firefly",
        "sunset",
        "pearl",
        "sakura_night",
        "moon_smoke",
        "lavender_mist",
        "zodiac_cancer",
    }
    root = base_dir or get_base_dir()
    themes_dir = os.path.join(root, "ui", "chu_de")
    if os.path.isdir(themes_dir):
        for root_dir, _, files in os.walk(themes_dir):
            for fname in files:
                if fname.endswith(".css"):
                    fpath = os.path.join(root_dir, fname)
                    try:
                        with open(fpath, "r", encoding="utf-8") as f:
                            content = f.read()
                        for m in re.finditer(r'\[data-theme=["\']([a-z0-9_]+)["\']\]', content):
                            base.add(m.group(1))
                    except OSError:
                        pass
    return base


def discover_ui_mascots(base_dir: Optional[str] = None) -> Set[str]:
    """Auto-discovers registered mascot IDs from all JS files under ui/pet/ recursively."""
    base: Set[str] = {
        "auto",
        "dragon",
        "seelie",
        "crane",
        "lantern_spirit",
        "jellyfish",
        "koi",
        "kitsune",
        "sakura_bunny",
        "smoke_cat",
        "luna_moth",
        "moon_owl",
        "cloud_panda",
        "star_sheep",
        "electro_cloud",
        "zodiac_cancer",
        "zodiac_libra",
    }
    root = base_dir or get_base_dir()
    pets_dir = os.path.join(root, "ui", "pet")
    if os.path.isdir(pets_dir):
        for root_dir, _, files in os.walk(pets_dir):
            for fname in files:
                if fname.endswith(".js"):
                    fpath = os.path.join(root_dir, fname)
                    try:
                        with open(fpath, "r", encoding="utf-8") as f:
                            content = f.read()
                        for m in re.finditer(r'id:\s*["\']([a-z0-9_]+)["\']', content):
                            base.add(m.group(1))
                    except OSError:
                        pass
    return base


VALID_UI_THEMES: Set[str] = discover_ui_themes()
VALID_UI_MASCOTS: Set[str] = discover_ui_mascots()


def sanitize_face_config(raw: Any) -> Dict[str, Any]:
    """Normalizes mascot face configuration, keeping activeSlot and custom_1..3 slots valid."""
    out: Dict[str, Any] = {"activeSlot": "default", "slots": {}}
    if not isinstance(raw, dict):
        return out
    raw_slots = raw.get("slots")
    if isinstance(raw_slots, dict):
        for sid in VALID_FACE_SLOT_IDS:
            slot_val = raw_slots.get(sid)
            if isinstance(slot_val, dict):
                out["slots"][sid] = slot_val
    act = raw.get("activeSlot")
    if act == "default" or (isinstance(act, str) and act in out["slots"]):
        out["activeSlot"] = act
    return out


def load_config(
    config_path: str = "config.json",
    error_reporter: Optional[IErrorReporter] = None,
) -> Dict[str, Any]:
    """Loads JSON config from disk, returning empty dict if missing or unreadable."""
    if not os.path.exists(config_path):
        return {}
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as exc:
        if error_reporter is not None:
            error_reporter.report("ERR_CFG_LOAD", "PrefsService", "load_config", exc=exc)
        return {}


def save_config(
    config_data: Dict[str, Any],
    config_path: str = "config.json",
    error_reporter: Optional[IErrorReporter] = None,
) -> bool:
    """Persists JSON config to disk safely."""
    try:
        parent = os.path.dirname(os.path.abspath(config_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config_data, f, indent=2, ensure_ascii=False)
        return True
    except Exception as exc:
        if error_reporter is not None:
            error_reporter.report("ERR_CFG_SAVE", "PrefsService", "save_config", exc=exc)
        return False


class PrefsService:
    """Manages persisted UI appearance, mascot selection, and config.json writes."""

    def __init__(
        self,
        config_path: str = "config.json",
        error_reporter: Optional[IErrorReporter] = None,
    ) -> None:
        self.config_path = config_path
        self._errors = error_reporter
        self.config: Dict[str, Any] = load_config(config_path, error_reporter=error_reporter)

        ui_cfg = self.config.get("ui", {}) if isinstance(self.config.get("ui"), dict) else {}
        saved_theme = str(ui_cfg.get("theme", "firefly"))
        saved_logstyle = str(ui_cfg.get("logstyle", "dot"))
        saved_mascot_id = str(ui_cfg.get("mascot_id", "auto"))

        self.ui_theme: str = saved_theme if saved_theme in VALID_UI_THEMES else "firefly"
        self.ui_logstyle: str = saved_logstyle if saved_logstyle in VALID_UI_LOGSTYLES else "dot"
        self.farm_log_hidden: bool = bool(ui_cfg.get("farm_log_hidden", False))
        self.ui_mascots: bool = bool(ui_cfg.get("mascots", True))
        self.ui_mascot_id: str = saved_mascot_id if saved_mascot_id in VALID_UI_MASCOTS else "auto"
        self.ui_mascot_tint: bool = bool(ui_cfg.get("mascot_tint", False))
        self.ui_face_config: Dict[str, Any] = sanitize_face_config(ui_cfg.get("face_config"))

    def get_theme_accent_rgb(self) -> Tuple[int, int, int]:
        return THEME_ACCENT_RGB.get(self.ui_theme, (255, 146, 92))

    def persist(self) -> bool:
        return save_config(self.config, self.config_path, error_reporter=self._errors)

    def save_ui_prefs(
        self,
        theme: Optional[str] = None,
        logstyle: Optional[str] = None,
        farm_log_hidden: Optional[bool] = None,
        mascots: Optional[bool] = None,
        mascot_id: Optional[str] = None,
        mascot_tint: Optional[bool] = None,
        face_config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Updates and persists UI preferences into config.json."""
        if theme in VALID_UI_THEMES:
            self.ui_theme = str(theme)
        if logstyle in VALID_UI_LOGSTYLES:
            self.ui_logstyle = str(logstyle)
        if isinstance(farm_log_hidden, bool):
            self.farm_log_hidden = farm_log_hidden
        if isinstance(mascots, bool):
            self.ui_mascots = mascots
        if mascot_id in VALID_UI_MASCOTS:
            self.ui_mascot_id = str(mascot_id)
        if isinstance(mascot_tint, bool):
            self.ui_mascot_tint = mascot_tint
        if isinstance(face_config, dict):
            self.ui_face_config = sanitize_face_config(face_config)

        ui_sec = self.config.setdefault("ui", {})
        if not isinstance(ui_sec, dict):
            ui_sec = {}
            self.config["ui"] = ui_sec
        ui_sec["theme"] = self.ui_theme
        ui_sec["logstyle"] = self.ui_logstyle
        ui_sec["farm_log_hidden"] = self.farm_log_hidden
        ui_sec["mascots"] = self.ui_mascots
        ui_sec["mascot_id"] = self.ui_mascot_id
        ui_sec["mascot_tint"] = self.ui_mascot_tint
        ui_sec["face_config"] = self.ui_face_config
        self.persist()

        return {
            "ok": True,
            "ui_theme": self.ui_theme,
            "ui_logstyle": self.ui_logstyle,
            "farm_log_hidden": self.farm_log_hidden,
            "ui_mascots": self.ui_mascots,
            "ui_mascot_id": self.ui_mascot_id,
            "ui_mascot_tint": self.ui_mascot_tint,
            "ui_face_config": self.ui_face_config,
        }