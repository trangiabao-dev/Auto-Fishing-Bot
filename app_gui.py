import base64
import ctypes
import json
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

import math
import queue
import random
import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from bot_engine import BotEngine, BotState
from core.audit_logger import AuditLogger
from core.desktop_pet_avoid import (
    WALL_STUN_DURS,
    PetPhysicsState,
    build_fishing_avoid_rects,
    clamp_pet_to_monitors,
    eval_app_edge_relation,
    next_wall_stun_style,
    step_pet_physics,
)
from core.farm_config_manager import FarmConfigManager
from core.farm_engine import FarmEngine, FarmState
from core.geometry import Rect
from core.hotkey_manager import HotkeyManager, is_game_or_emulator_foreground
from core.path_utils import get_logs_dir
from core.single_instance import SingleInstanceGuard
from core.startup_win32 import (
    is_windows_startup_enabled,
    resolve_gui_python_executable,
    set_windows_startup,
    sync_windows_startup_command,
)
from core.updater import GitHubUpdater
from ui.window_win32 import (
    WinFormsTrayAndOverlayHost,
    activate_window_foreground,
    apply_windows11_rounded_corners,
    bring_window_to_front,
    ensure_desktop_shortcut,
    get_all_monitor_rects,
    get_cursor_pos,
    get_dpi_scale_at_point,
    get_dpi_scale_for_hwnd,
    get_foreground_perch_rect,
    get_monitor_rect_at_point,
    get_primary_screen_wh,
    get_virtual_screen_rect,
    get_window_hwnd,
    get_window_rect,
    is_window_visible_and_normal,
    move_window_pos,
    set_app_user_model_id,
    set_high_res_timer,
    set_tool_window_style,
    set_window_icon,
    set_window_opacity,
    set_window_topmost,
)

for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR = (
    os.path.dirname(os.path.abspath(sys.executable))
    if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
)
os.chdir(BASE_DIR)

EXPANDED_SIZE: Tuple[int, int] = (430, 525)
MINI_SIZE: Tuple[int, int] = (430, 228)

_THEME_ACCENT_RGB: Dict[str, Tuple[int, int, int]] = {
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


def get_app_icon_path() -> str:
    """Returns absolute path to assets/app_icon.ico across dev, onedir, and onefile builds."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = os.path.join(meipass, "assets", "app_icon.ico")
        if os.path.isfile(bundled):
            return bundled
    return os.path.join(BASE_DIR, "assets", "app_icon.ico")


def _discover_ui_themes() -> set:
    """Auto-discovers theme IDs from all CSS files under ui/chu_de/ recursively."""
    base = {
        "firefly",
        "sunset",
        "pearl",
        "sakura_night",
        "moon_smoke",
        "lavender_mist",
        "zodiac_cancer",
    }
    themes_dir = os.path.join(BASE_DIR, "ui", "chu_de")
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
                    except Exception:
                        pass
    return base


VALID_UI_THEMES = _discover_ui_themes()
VALID_UI_LOGSTYLES = {"dot", "editorial", "glass"}


def _discover_ui_mascots() -> set:
    """Auto-discovers registered mascot IDs from all JS files under ui/pet/ recursively."""
    base = {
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
    pets_dir = os.path.join(BASE_DIR, "ui", "pet")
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
                    except Exception:
                        pass
    return base


VALID_UI_MASCOTS = _discover_ui_mascots()
VALID_FACE_SLOT_IDS = ("custom_1", "custom_2", "custom_3")
VALID_PET_MODES = ("free", "follow", "region", "idle")


def _sanitize_face_config(raw: Any) -> Dict[str, Any]:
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


def load_config(config_path: str = "config.json") -> dict:
    """Loads JSON config from disk, returning empty dict if missing."""
    if not os.path.exists(config_path):
        return {}
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_config(config_data: dict, config_path: str = "config.json") -> None:
    """Persists JSON config to disk."""
    try:
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(config_data, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"Error saving config: {e}")


def get_available_characters(
    archive_dir: str = "assets/B2_DangCau/vat_neo_ten/archive",
) -> List[Tuple[str, str]]:
    """Returns list of (display_name, filename) for all valid character templates in archive/."""
    if not os.path.isdir(archive_dir):
        return [("Columbinaa", "columbinaa.png")]
    items: List[Tuple[str, str]] = []
    for f in sorted(os.listdir(archive_dir)):
        fp = os.path.join(archive_dir, f)
        if os.path.isfile(fp) and f.lower().endswith((".png", ".jpg", ".jpeg")):
            name_no_ext = os.path.splitext(f)[0]
            items.append((name_no_ext.capitalize(), f))
    return items or [("Columbinaa", "columbinaa.png")]


def _copy_text_to_clipboard_win32(text: str) -> bool:
    """Copies UTF-16 text to Windows clipboard without requiring Tkinter."""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        cf_unicodetext = 13
        gmem_moveable = 0x0002

        data = (text + "\0").encode("utf-16-le")
        h_mem = kernel32.GlobalAlloc(gmem_moveable, len(data))
        if not h_mem:
            return False
        ptr = kernel32.GlobalLock(h_mem)
        if not ptr:
            kernel32.GlobalFree(h_mem)
            return False
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(h_mem)

        if not user32.OpenClipboard(0):
            kernel32.GlobalFree(h_mem)
            return False
        try:
            user32.EmptyClipboard()
            user32.SetClipboardData(cf_unicodetext, h_mem)
            return True
        finally:
            user32.CloseClipboard()
    except Exception:
        return False


class BotAppController:
    """Headless-testable JS API bridge between Obsidian Glass UI and BotEngine / FarmEngine."""

    def __init__(
        self,
        config_path: str = "config.json",
        farm_config_path: Optional[str] = None,
        logs_dir: Optional[str] = None,
        start_timers: bool = True,
    ):
        self.config_path = config_path
        self.config = load_config(config_path)
        self.audit_logger = AuditLogger(logs_dir=logs_dir or get_logs_dir())
        self.updater = GitHubUpdater(base_dir=os.path.dirname(os.path.abspath(config_path)) or BASE_DIR)
        self._pending_remote_sha: str = ""

        ui_cfg = self.config.get("ui", {}) if isinstance(self.config.get("ui"), dict) else {}
        saved_theme = str(ui_cfg.get("theme", "firefly"))
        saved_logstyle = str(ui_cfg.get("logstyle", "dot"))
        self.ui_theme: str = saved_theme if saved_theme in VALID_UI_THEMES else "firefly"
        self.ui_logstyle: str = saved_logstyle if saved_logstyle in VALID_UI_LOGSTYLES else "dot"
        self.farm_log_hidden: bool = bool(ui_cfg.get("farm_log_hidden", False))
        self.ui_mascots: bool = bool(ui_cfg.get("mascots", True))
        saved_mascot_id = str(ui_cfg.get("mascot_id", "auto"))
        self.ui_mascot_id: str = saved_mascot_id if saved_mascot_id in VALID_UI_MASCOTS else "auto"
        self.ui_mascot_tint: bool = bool(ui_cfg.get("mascot_tint", False))
        self.ui_face_config: Dict[str, Any] = _sanitize_face_config(ui_cfg.get("face_config"))
        self.desktop_pet_enabled: bool = bool(ui_cfg.get("desktop_pet_enabled", False))
        self.desktop_pet_scale: float = max(0.6, min(2.0, float(ui_cfg.get("desktop_pet_scale", 1.0))))
        pet_mode = str(ui_cfg.get("desktop_pet_mode", "free"))
        self.desktop_pet_mode: str = pet_mode if pet_mode in VALID_PET_MODES else "free"
        raw_reg = ui_cfg.get("desktop_pet_region")
        self.desktop_pet_region: Optional[List[int]] = (
            [int(raw_reg[0]), int(raw_reg[1]), max(80, int(raw_reg[2])), max(80, int(raw_reg[3]))]
            if isinstance(raw_reg, (list, tuple)) and len(raw_reg) == 4
            else None
        )
        self.windows_startup: bool = is_windows_startup_enabled()
        self.is_in_tray: bool = False
        self._force_exiting: bool = False

        sw0, sh0 = get_primary_screen_wh()
        init_reg = Rect(*self.desktop_pet_region) if self.desktop_pet_region is not None else None
        self.desktop_pet_phase: str = "outside" if self.desktop_pet_enabled else "in_app"
        self._pet_last_bonk_at: float = 0.0
        self._pet_app_edge_signed: float = 999.0 if self.desktop_pet_enabled else -60.0
        self._pet_return_seq: int = 0
        self._pet_last_return_anchor: Optional[Dict[str, Any]] = None
        self._pet_dpi: float = get_dpi_scale_at_point(int(sw0 * 0.5), int(sh0 * 0.5))
        self._app_dpi: float = self._pet_dpi
        self._pet_phys = PetPhysicsState(
            x=float(sw0 * 0.78),
            y=float(sh0 * 0.25),
            tx=float(sw0 * 0.60),
            ty=float(sh0 * 0.30),
            mode=self.desktop_pet_mode,
            flight_region=init_reg,
            phase=self.desktop_pet_phase,
        )
        self._pet_drag_anchor: Tuple[int, int, float, float] = (0, 0, 0.0, 0.0)
        self._pet_spin_meter: float = 0.0
        self._pet_spin_prev_pt: Optional[Tuple[int, int]] = None
        self._pet_spin_prev_t: float = 0.0
        self._pet_spin_prev_ang: Optional[float] = None
        self._pet_spin_cooldown_until: float = 0.0
        self._pet_spin_bag: List[str] = []
        self._pet_last_spin_type: str = ""
        self._pet_wall_slam_cooldown_until: float = 0.0
        self._pet_last_slam: Optional[Tuple[float, str, str]] = None
        self._pet_action_wall_side: str = ""
        self._cached_monitor_rects: List[Rect] = [Rect(*r) for r in get_all_monitor_rects(work_area=True)]
        self._cached_vrect: Rect = Rect(*get_virtual_screen_rect())
        self._pet_lock = threading.Lock()
        self._on_pet_sync: Optional[Callable[[bool], None]] = None
        self._on_pet_raise: Optional[Callable[[], None]] = None
        self._on_pet_arrived: Optional[Callable[[float, float, int, float, float], None]] = None
        self._on_pet_menu: Optional[Callable[[int, int, str], None]] = None
        self._on_pet_region_select: Optional[Callable[[], None]] = None
        self._on_main_rect: Optional[Callable[[], Optional[Tuple[int, int, int, int]]]] = None
        self._on_pet_png_frame: Optional[Callable[..., None]] = None
        self._on_pet_happy: Optional[Callable[[], float]] = None
        self._last_canvas_frame_at: float = 0.0
        self._js_pet_frame_ready: bool = False
        self._pet_enabled_at: float = time.perf_counter() if self.desktop_pet_enabled else 0.0
        self._pet_idle_sleepy: bool = False
        self._pet_action_seq: int = 0
        self._pet_action_type: str = ""

        self.active_mode: str = "FISHING"
        self.is_mini: bool = False
        self.is_hidden_for_farm: bool = False
        self.is_topmost: bool = True
        self.is_transparent: bool = False
        self.auto_clear_simple: bool = False
        self.auto_clear_debug: bool = True
        self.auto_clear_farm: bool = False

        self.fish_count: int = 0
        self.farm_harvest_count: int = 0
        self.farm_sell_count: int = 0

        self.event_queue: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self._pending_capture_frame = None
        self._stop_event = threading.Event()

        self._on_resize: Optional[Callable[[int, int], None]] = None
        self._on_topmost: Optional[Callable[[bool], None]] = None
        self._on_opacity: Optional[Callable[[float], None]] = None
        self._on_minimize: Optional[Callable[[], None]] = None
        self._on_close: Optional[Callable[[], None]] = None
        self._on_hide: Optional[Callable[[], None]] = None
        self._on_show: Optional[Callable[[], None]] = None

        saved_char = self.config.get("fishing", {}).get("selected_character", "columbinaa.png")
        if saved_char == "__AUTO__":
            active_char_path = "AUTO"
        else:
            archive_char_path = f"assets/B2_DangCau/vat_neo_ten/archive/{saved_char}"
            fallback_char_path = f"assets/B2_DangCau/vat_neo_ten/{saved_char}"
            active_char_path = archive_char_path if os.path.exists(archive_char_path) else fallback_char_path

        if "templates" not in self.config:
            self.config["templates"] = {}
        self.config["templates"]["b2_ten_nhan_vat"] = active_char_path
        self.config["templates"]["b2_vat_neo"] = active_char_path

        self.selected_character: str = saved_char
        self.character_locked: bool = bool(self.config.get("fishing", {}).get("character_locked", True))
        self.control_mode: str = self.config.get("fishing", {}).get("control_mode", "pc_keyboard")

        self.engine = BotEngine(
            self.config,
            on_log=self.on_engine_log,
            on_state_change=self.on_engine_state_change,
            on_fish_caught=self.on_fish_caught,
            on_mode_change=self.on_engine_mode_changed,
            on_elevation_needed=self.on_engine_elevation_needed,
        )

        self.farm_cfg_mgr = FarmConfigManager(config_path=farm_config_path) if farm_config_path else FarmConfigManager()
        self.farm_engine = FarmEngine(
            config_manager=self.farm_cfg_mgr,
            log_callback=self.on_farm_log,
            state_callback=self.on_farm_state_change,
        )
        self.engine.audit_logger = self.audit_logger
        self.farm_engine.audit_logger = self.audit_logger
        self.engine.pet_rect_provider = self.get_pet_screen_rect

        self.hotkey_mgr = HotkeyManager()
        self._setup_hotkeys()

        self.on_engine_log("✨ Ứng dụng đã sẵn sàng! Bấm [F1] để bắt đầu câu cá, [F2] để dừng.")
        self.on_farm_log("🌾 Hệ thống Nông trại đã sẵn sàng! Tích chọn quả và bấm [F5] để chạy.")

        if start_timers:
            t = threading.Thread(target=self._auto_clear_loop, daemon=True)
            t.start()
            threading.Thread(target=self._startup_update_check, daemon=True).start()

    def bind_window_callbacks(
        self,
        on_resize: Optional[Callable[[int, int], None]] = None,
        on_topmost: Optional[Callable[[bool], None]] = None,
        on_opacity: Optional[Callable[[float], None]] = None,
        on_minimize: Optional[Callable[[], None]] = None,
        on_close: Optional[Callable[[], None]] = None,
        on_hide: Optional[Callable[[], None]] = None,
        on_show: Optional[Callable[[], None]] = None,
    ) -> None:
        """Binds native window manipulation callbacks (used by PyWebView or unit tests)."""
        self._on_resize = on_resize
        self._on_topmost = on_topmost
        self._on_opacity = on_opacity
        self._on_minimize = on_minimize
        self._on_close = on_close
        self._on_hide = on_hide
        self._on_show = on_show

    def _should_suppress_hotkey(self) -> bool:
        """Blocks F1/F2/F3/F5/F6 from leaking into LDPlayer 9 (where F2 opens Recent Apps)."""
        try:
            if self.engine.state not in (BotState.IDLE, BotState.STOPPED):
                return True
            if self.farm_engine.state not in (FarmState.STOPPED, FarmState.COMPLETED):
                return True
        except Exception:
            pass
        return is_game_or_emulator_foreground()

    def _setup_hotkeys(self) -> None:
        start_key = self.config.get("hotkeys", {}).get("start", "f1").lower()
        stop_key = self.config.get("hotkeys", {}).get("stop", "f2").lower()

        self.hotkey_mgr.register(start_key, self.start_bot, suppress_when=self._should_suppress_hotkey)
        self.hotkey_mgr.register(stop_key, self.stop_bot, suppress_when=self._should_suppress_hotkey)
        self.hotkey_mgr.register("f3", self.engine.recorder.request_dump, suppress_when=self._should_suppress_hotkey)
        self.hotkey_mgr.register("f5", self.start_farm_bot, suppress_when=self._should_suppress_hotkey)
        self.hotkey_mgr.register("f6", self.stop_farm_bot, suppress_when=self._should_suppress_hotkey)

    def _auto_clear_loop(self) -> None:
        while not self._stop_event.wait(60.0):
            if self.engine.state != BotState.STAGE_2:
                if self.auto_clear_simple:
                    self.event_queue.put({"type": "auto_clear", "target": "simple"})
                if self.auto_clear_debug:
                    self.event_queue.put({"type": "auto_clear", "target": "debug"})
                    now = datetime.now().strftime("%H:%M:%S")
                    self.event_queue.put(
                        {
                            "type": "fishing_log",
                            "raw": f"[{now}] 🧹 [TỰ ĐỘNG DỌN DẸP] Đã xóa log định kỳ 60s.",
                            "debug_tag": "INFO",
                            "simple_text": None,
                            "simple_tag": None,
                            "ticker": None,
                        }
                    )
            if self.auto_clear_farm:
                self.event_queue.put({"type": "auto_clear", "target": "farm"})
                now = datetime.now().strftime("%H:%M:%S")
                self.event_queue.put(
                    {
                        "type": "farm_log",
                        "raw": f"[{now}] 🧹 [TỰ ĐỘNG DỌN DẸP] Đã xóa nhật ký nông trại định kỳ 60s.",
                        "tag": "INFO",
                    }
                )

    def _character_options(self) -> List[List[str]]:
        chars = [("✨ Tự động (Mọi nhân vật)", "__AUTO__")] + get_available_characters()
        return [[d, f] for d, f in chars]

    def _farm_rules_payload(self) -> List[Dict[str, Any]]:
        return [
            {
                "name": r.name,
                "enabled": bool(r.enabled),
                "max_kg": float(r.max_kg),
                "exclude_mutation": bool(r.exclude_mutation),
            }
            for r in self.farm_cfg_mgr.list_rules()
        ]

    def get_theme_accent_rgb(self) -> Tuple[int, int, int]:
        return _THEME_ACCENT_RGB.get(self.ui_theme, (255, 146, 92))

    def get_initial_state(self) -> Dict[str, Any]:
        """Returns complete initial snapshot to hydrate the Obsidian Glass UI."""
        return {
            "ui_theme": self.ui_theme,
            "ui_logstyle": self.ui_logstyle,
            "farm_log_hidden": self.farm_log_hidden,
            "ui_mascots": self.ui_mascots,
            "ui_mascot_id": self.ui_mascot_id,
            "ui_mascot_tint": self.ui_mascot_tint,
            "ui_face_config": self.ui_face_config,
            "desktop_pet_enabled": self.desktop_pet_enabled,
            "desktop_pet_phase": self.desktop_pet_phase,
            "desktop_pet_window_active": self.desktop_pet_phase != "in_app",
            "desktop_pet_scale": self.desktop_pet_scale,
            "desktop_pet_mode": self.desktop_pet_mode,
            "desktop_pet_region": self.desktop_pet_region,
            "windows_startup": self.windows_startup,
            "active_mode": self.active_mode,
            "is_mini": self.is_mini,
            "is_topmost": self.is_topmost,
            "is_transparent": self.is_transparent,
            "auto_clear_simple": self.auto_clear_simple,
            "auto_clear_debug": self.auto_clear_debug,
            "auto_clear_farm": self.auto_clear_farm,
            "fish_count": self.fish_count,
            "farm_harvest_count": self.farm_harvest_count,
            "farm_sell_count": self.farm_sell_count,
            "control_mode": self.control_mode,
            "characters": self._character_options(),
            "selected_character": self.selected_character,
            "character_locked": self.character_locked,
            "farm_rules": self._farm_rules_payload(),
            "farm_auto_sell": bool(self.farm_cfg_mgr.auto_sell),
            "fishing_state": self.engine.state.name,
            "farm_state": self.farm_engine.state.name,
        }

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
        """Persists UI theme, log typography, farm log visibility, mascot, and face prefs into config.json."""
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
            self.ui_face_config = _sanitize_face_config(face_config)

        if "ui" not in self.config or not isinstance(self.config["ui"], dict):
            self.config["ui"] = {}
        self.config["ui"]["theme"] = self.ui_theme
        self.config["ui"]["logstyle"] = self.ui_logstyle
        self.config["ui"]["farm_log_hidden"] = self.farm_log_hidden
        self.config["ui"]["mascots"] = self.ui_mascots
        self.config["ui"]["mascot_id"] = self.ui_mascot_id
        self.config["ui"]["mascot_tint"] = self.ui_mascot_tint
        self.config["ui"]["face_config"] = self.ui_face_config
        save_config(self.config, self.config_path)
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

    def poll_events(self) -> List[Dict[str, Any]]:
        """Drains pending UI events for the 80ms frontend poll loop."""
        items: List[Dict[str, Any]] = []
        while not self.event_queue.empty():
            try:
                items.append(self.event_queue.get_nowait())
            except queue.Empty:
                break
        return items

    def switch_mode(self, mode: str) -> Dict[str, Any]:
        self.active_mode = "FARM" if mode == "FARM" else "FISHING"
        return {"active_mode": self.active_mode}

    def toggle_topmost(self) -> Dict[str, Any]:
        self.is_topmost = not self.is_topmost
        if self._on_topmost is not None:
            self._on_topmost(self.is_topmost)
        return {"is_topmost": self.is_topmost}

    def toggle_transparent(self) -> Dict[str, Any]:
        self.is_transparent = not self.is_transparent
        if self._on_opacity is not None:
            self._on_opacity(0.85 if self.is_transparent else 1.0)
        return {"is_transparent": self.is_transparent}

    def _set_mini_mode(self, mini: bool) -> None:
        self.is_mini = bool(mini)
        if self._on_resize is not None:
            w, h = MINI_SIZE if self.is_mini else EXPANDED_SIZE
            self._on_resize(w, h)
        self.event_queue.put({"type": "mini_changed", "is_mini": self.is_mini})

    def toggle_mini_mode(self) -> Dict[str, Any]:
        self._set_mini_mode(not self.is_mini)
        return {"is_mini": self.is_mini}

    def minimize_window(self) -> None:
        if self._on_minimize is not None:
            self._on_minimize()

    def minimize_to_tray(self) -> Dict[str, Any]:
        self.is_in_tray = True
        if self._on_hide is not None:
            self._on_hide()
        return {"ok": True, "is_in_tray": True}

    def restore_from_tray(self) -> Dict[str, Any]:
        self.is_in_tray = False
        if self._on_show is not None:
            self._on_show()
        return {"ok": True, "is_in_tray": False}

    def close_window(self) -> None:
        if self.desktop_pet_enabled and not self._force_exiting:
            self.minimize_to_tray()
            return
        self.exit_completely()

    def exit_completely(self) -> None:
        self._force_exiting = True
        self.shutdown()
        if self._on_close is not None:
            self._on_close()

    # --- Desktop Pet & Background Tray API ---
    def _pet_body_px(self, dpi_scale: Optional[float] = None) -> int:
        """HUD/Head-ROI safety avoidance box scaled for any monitor DPI (HD..8K)."""
        dpi = max(0.75, float(dpi_scale if dpi_scale is not None else self._pet_dpi))
        return max(64, min(900, int(round(135.0 * self.desktop_pet_scale * dpi))))

    def _pet_wall_half(self, dpi_scale: Optional[float] = None) -> float:
        """Actual visible pet body radius for flush monitor-bezel clamping & wall impact."""
        dpi = max(0.75, float(dpi_scale if dpi_scale is not None else self._pet_dpi))
        return max(16.0, min(180.0, 22.0 * self.desktop_pet_scale * dpi))

    def _pet_window_px(self, dpi_scale: Optional[float] = None) -> int:
        """Fallback GDI+ bitmap size scaled for any monitor DPI."""
        dpi = max(0.75, float(dpi_scale if dpi_scale is not None else self._pet_dpi))
        return max(88, min(1080, int(round(160.0 * self.desktop_pet_scale * dpi))))

    def is_any_bot_active(self) -> bool:
        fishing_active = self.engine.state not in (BotState.IDLE, BotState.STOPPED)
        farm_active = self.farm_engine.state not in (FarmState.STOPPED, FarmState.COMPLETED)
        return fishing_active or farm_active

    def get_pet_screen_rect(self) -> Optional[Rect]:
        if self.desktop_pet_phase == "in_app":
            return None
        with self._pet_lock:
            sz = self._pet_body_px()
            half = sz // 2
            return Rect(int(round(self._pet_phys.x - half)), int(round(self._pet_phys.y - half)), sz, sz)

    def get_pet_avoid_rects(self) -> List[Rect]:
        fishing_active = self.engine.state not in (BotState.IDLE, BotState.STOPPED)
        farm_active = self.farm_engine.state not in (FarmState.STOPPED, FarmState.COMPLETED)
        if not fishing_active and not farm_active:
            return []
        sw, sh = get_primary_screen_wh()
        origin = (0, 0)
        frame_wh = (sw, sh)
        if fishing_active and self.engine.emulator_mode:
            vp = self.engine.capturer.get_emulator_viewport()
            if vp is not None:
                origin = (int(vp[0]), int(vp[1]))
                frame_wh = (int(vp[2]), int(vp[3]))
        state_name = "FARM" if farm_active else self.engine.state.name
        head_roi = self.engine.current_head_roi if fishing_active else None
        return build_fishing_avoid_rects(
            frame_wh=frame_wh,
            origin=origin,
            head_roi=head_roi,
            state_name=state_name,
        )

    def get_desktop_pet_state(self) -> Dict[str, Any]:
        return {
            "desktop_pet_enabled": self.desktop_pet_enabled,
            "desktop_pet_phase": self.desktop_pet_phase,
            "desktop_pet_window_active": self.desktop_pet_phase != "in_app",
            "desktop_pet_scale": self.desktop_pet_scale,
            "desktop_pet_mode": self.desktop_pet_mode,
            "desktop_pet_region": self.desktop_pet_region,
            "windows_startup": self.windows_startup,
            "return_anchor": self._pet_last_return_anchor if self.desktop_pet_phase == "in_app" else None,
        }

    def set_desktop_pet_live_scale(self, scale: float) -> Dict[str, Any]:
        """Updates pet scale in RAM only during slider drag (zero disk I/O, zero HWND jitter)."""
        if isinstance(scale, (int, float)):
            self.desktop_pet_scale = max(0.6, min(2.0, float(scale)))
        return {"ok": True, "desktop_pet_scale": self.desktop_pet_scale}

    def trigger_desktop_pet_action(self, action_type: str) -> Dict[str, Any]:
        """Triggers an expressive animation on the Desktop Pet (affection/celebrate/sneeze/elemental_cast/startle/bonk_dizzy)."""
        if not action_type:
            return {"ok": False}
        with self._pet_lock:
            self._pet_action_type = str(action_type)
            self._pet_action_seq += 1
        return {"ok": True, "action_seq": self._pet_action_seq}

    def get_desktop_pet_render_state(self) -> Dict[str, Any]:
        """Provides 60Hz physics, sub-pixel remainder, bonk & action snapshot for JS Offscreen Canvas 2D."""
        happy = float(self._on_pet_happy()) if callable(self._on_pet_happy) else 0.0
        with self._pet_lock:
            phys = self._pet_phys
            act_seq = self._pet_action_seq
            act_type = self._pet_action_type
        return {
            "scale": self.desktop_pet_scale,
            "yaw": int(phys.yaw),
            "vx": float(phys.vx),
            "vy": float(phys.vy),
            "sub_x": float(phys.x - round(phys.x)),
            "sub_y": float(phys.y - round(phys.y)),
            "dragging": bool(phys.dragging),
            "is_escaping": bool(phys.is_escaping),
            "is_idle_sleepy": bool(self._pet_idle_sleepy or phys.perching),
            "happy": happy,
            "action_seq": act_seq,
            "action_type": act_type,
            "bounce_seq": int(phys.bounce_seq),
            "bonk_timer": float(phys.bonk_timer),
            "bonk_dir": int(phys.bonk_dir),
            "wall_stun_type": str(phys.wall_stun_type),
            "wall_hit_side": str(phys.wall_hit_side or self._pet_action_wall_side),
            "drag_wall_side": str(phys.wall_hit_side if phys.dragging else ""),
            "wall_stun_timer": float(phys.wall_stun_timer),
            "spin_dizzy_timer": float(phys.spin_dizzy_timer),
            "phase": str(phys.phase),
            "app_edge_signed": float(self._pet_app_edge_signed),
            "pet_dpi": float(self._pet_dpi),
            "app_dpi": float(self._app_dpi),
        }

    def push_desktop_pet_frame(self, data_url: str, size_px: int = 220) -> Dict[str, Any]:
        """Receives a transparent PNG frame from JS Canvas 2D and blits it onto the Desktop Pet Layered Window."""
        if self.desktop_pet_phase == "in_app" or not isinstance(data_url, str) or not data_url:
            return {"ok": False}
        try:
            b64_part = data_url.split(",", 1)[1] if "," in data_url else data_url
            png_bytes = base64.b64decode(b64_part)
            if not png_bytes:
                return {"ok": False}
            sz = max(64, int(size_px or 220))
            first_frame = not self._js_pet_frame_ready
            self._js_pet_frame_ready = True
            self._last_canvas_frame_at = time.perf_counter()
            if callable(self._on_pet_png_frame):
                with self._pet_lock:
                    cx, cy = float(self._pet_phys.x), float(self._pet_phys.y)
                self._on_pet_png_frame(png_bytes, sz, center_x=cx, center_y=cy, force_pos=first_frame)
            return {"ok": True}
        except Exception:
            return {"ok": False}

    def set_desktop_pet(
        self,
        enabled: Optional[bool] = None,
        scale: Optional[float] = None,
        mode: Optional[str] = None,
        region: Optional[List[int]] = None,
        startup: Optional[bool] = None,
        anchor: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if isinstance(enabled, bool):
            self.desktop_pet_enabled = enabled
        if isinstance(scale, (int, float)):
            self.desktop_pet_scale = max(0.6, min(2.0, float(scale)))
        if mode in VALID_PET_MODES:
            self.desktop_pet_mode = str(mode)
        if isinstance(region, (list, tuple)) and len(region) == 4:
            self.desktop_pet_region = [
                int(region[0]),
                int(region[1]),
                max(80, int(region[2])),
                max(80, int(region[3])),
            ]
        if isinstance(startup, bool):
            if set_windows_startup(startup):
                self.windows_startup = startup

        raw_main = self._on_main_rect() if callable(self._on_main_rect) else None
        main_rect = (
            raw_main
            if (raw_main is not None and not self.is_in_tray and raw_main[2] >= 200 and raw_main[3] >= 120)
            else None
        )
        all_monitors = get_all_monitor_rects(work_area=False)
        app_dpi = (
            get_dpi_scale_at_point(main_rect[0] + main_rect[2] // 2, main_rect[1] + main_rect[3] // 2)
            if main_rect is not None
            else self._pet_dpi
        )
        self._app_dpi = app_dpi
        trigger_bonk = False

        with self._pet_lock:
            reg_obj = Rect(*self.desktop_pet_region) if self.desktop_pet_region is not None else None
            eff_mode = self.desktop_pet_mode
            if eff_mode == "region" and reg_obj is None:
                eff_mode = "free"
                self.desktop_pet_mode = "free"

            prev_phase = self.desktop_pet_phase
            was_window_active = prev_phase != "in_app"

            cur_x, cur_y = self._pet_phys.x, self._pet_phys.y
            cur_tx, cur_ty = self._pet_phys.tx, self._pet_phys.ty
            cur_vx, cur_vy = self._pet_phys.vx, self._pet_phys.vy
            cur_yaw = self._pet_phys.yaw
            new_phase = prev_phase
            bonk_timer = self._pet_phys.bonk_timer
            bonk_dir = self._pet_phys.bonk_dir

            def _point_on_any_mon(px: float, py: float, pad: float) -> bool:
                for rm in all_monitors:
                    if (rm[0] + pad <= px <= rm[0] + rm[2] - pad) and (rm[1] + pad <= py <= rm[1] + rm[3] - pad):
                        return True
                return False

            def _compute_exit_target(px: float, py: float, facing_yaw: int = 1) -> Tuple[float, float]:
                if eff_mode == "region" and reg_obj is not None:
                    return (reg_obj.x + reg_obj.w * 0.5, reg_obj.y + reg_obj.h * 0.5)
                if main_rect is not None:
                    mx, my, mw, mh = main_rect
                    mon_x, mon_y, mon_w, mon_h = get_monitor_rect_at_point(
                        mx + mw // 2, my + mh // 2, work_area=True
                    )
                    step_out = 185.0 * app_dpi
                    edge_pad = 75.0 * app_dpi
                    out_right = mx + mw + step_out
                    out_left = mx - step_out
                    ty_out = max(mon_y + 90.0 * app_dpi, min(float(mon_y + mon_h) - 110.0 * app_dpi, py - 18.0 * app_dpi))

                    can_right = _point_on_any_mon(out_right, ty_out, edge_pad)
                    can_left = _point_on_any_mon(out_left, ty_out, edge_pad)
                    if facing_yaw >= 0 and can_right:
                        tx_out = out_right
                    elif facing_yaw < 0 and can_left:
                        tx_out = out_left
                    elif can_right:
                        tx_out = out_right
                    elif can_left:
                        tx_out = out_left
                    else:
                        tx_out = min(float(mon_x + mon_w) - 95.0 * app_dpi, max(float(mon_x) + 95.0 * app_dpi, out_right))
                    return (tx_out, ty_out)
                mon_x, mon_y, mon_w, mon_h = get_monitor_rect_at_point(int(px), int(py), work_area=True)
                return (
                    min(float(mon_x + mon_w) - 110.0 * app_dpi, max(float(mon_x) + 110.0 * app_dpi, px + 180.0 * app_dpi)),
                    max(float(mon_y) + 90.0 * app_dpi, min(float(mon_y + mon_h) - 110.0 * app_dpi, py)),
                )

            if isinstance(enabled, bool):
                if enabled:
                    if prev_phase == "in_app":
                        # Xuất phát từ đúng vị trí & quán tính trong app (trên bất kỳ màn hình nào)
                        init_vx, init_vy = 0.0, 0.0
                        self._pet_dpi = app_dpi
                        if main_rect is not None:
                            mx, my, mw, mh = main_rect
                            dpr_a = float(anchor.get("dpr") or app_dpi) if isinstance(anchor, dict) else app_dpi
                            max_v = 220.0 * app_dpi
                            if isinstance(anchor, dict) and "norm_x" in anchor and "norm_y" in anchor:
                                cur_x = mx + float(anchor["norm_x"]) * mw
                                cur_y = my + float(anchor["norm_y"]) * mh
                                cur_yaw = 1 if int(anchor.get("yaw", 1)) >= 0 else -1
                                init_vx = max(-max_v, min(max_v, float(anchor.get("vx", 0.0)) * dpr_a))
                                init_vy = max(-max_v, min(max_v, float(anchor.get("vy", 0.0)) * dpr_a))
                            elif isinstance(anchor, dict) and "local_x" in anchor and "local_y" in anchor:
                                cur_x = mx + float(anchor["local_x"]) * dpr_a
                                cur_y = my + float(anchor["local_y"]) * dpr_a
                                cur_yaw = 1 if int(anchor.get("yaw", 1)) >= 0 else -1
                                init_vx = max(-max_v, min(max_v, float(anchor.get("vx", 0.0)) * dpr_a))
                                init_vy = max(-max_v, min(max_v, float(anchor.get("vy", 0.0)) * dpr_a))
                            else:
                                cur_x = mx + mw * 0.5
                                cur_y = my + mh * 0.5
                        cur_tx, cur_ty = _compute_exit_target(cur_x, cur_y, cur_yaw)
                        cur_vx, cur_vy = init_vx, init_vy
                        new_phase = "exiting"
                        bonk_timer = 0.0
                        self._js_pet_frame_ready = False
                        self._pet_enabled_at = time.perf_counter()
                    else:
                        # Đang bay ra / bay về / ngoài màn hình mà bấm spam "Ra ngoài":
                        bonk_timer = 0.0
                        if main_rect is not None:
                            _, out_d, _, _ = eval_app_edge_relation(cur_x, cur_y, main_rect)
                            if out_d < 85.0 * app_dpi or (eff_mode == "region" and reg_obj is not None):
                                cur_tx, cur_ty = _compute_exit_target(cur_x, cur_y, cur_yaw)
                                new_phase = "exiting"
                            else:
                                new_phase = "outside"
                        else:
                            new_phase = "outside"
                else:
                    if prev_phase != "in_app":
                        if main_rect is None:
                            new_phase = "in_app"
                            bonk_timer = 0.0
                            self._js_pet_frame_ready = False
                        else:
                            mx, my, mw, mh = main_rect
                            cur_tx = mx + mw * 0.5
                            cur_ty = my + mh * 0.52
                            new_phase = "returning"

                            # Đập đầu choáng ở mép app (tự chuẩn hóa theo DPI màn hình chứa app)
                            min_in, out_d, nx, ny = eval_app_edge_relation(cur_x, cur_y, main_rect)
                            now_t = time.perf_counter()
                            near_app_edge = (min_in <= 65.0 * app_dpi and out_d <= 95.0 * app_dpi)
                            if (
                                prev_phase == "exiting"
                                and near_app_edge
                                and (now_t - self._pet_last_bonk_at) >= 1.35
                            ):
                                self._pet_last_bonk_at = now_t
                                bonk_timer = 1.18
                                if min_in > 0.0:
                                    cur_vx = -nx * 195.0 * app_dpi
                                    cur_vy = -ny * 150.0 * app_dpi - 55.0 * app_dpi
                                    bonk_dir = 1 if nx >= 0 else -1
                                else:
                                    cur_vx = nx * 215.0 * app_dpi
                                    cur_vy = ny * 165.0 * app_dpi - 60.0 * app_dpi
                                    bonk_dir = -1 if nx >= 0 else 1
                                cur_yaw = bonk_dir
                                trigger_bonk = True

            self.desktop_pet_phase = new_phase
            now_window_active = new_phase != "in_app"
            if now_window_active:
                self._pet_last_return_anchor = None
            if main_rect is not None:
                min_in_s, out_d_s, _, _ = eval_app_edge_relation(cur_x, cur_y, main_rect)
                self._pet_app_edge_signed = out_d_s if out_d_s > 0.0 else -min_in_s
            else:
                self._pet_app_edge_signed = 999.0

            self._pet_phys = PetPhysicsState(
                x=cur_x,
                y=cur_y,
                tx=cur_tx,
                ty=cur_ty,
                vx=cur_vx,
                vy=cur_vy,
                yaw=cur_yaw,
                mode=eff_mode,
                flight_region=reg_obj,
                dragging=self._pet_phys.dragging,
                is_escaping=False,
                fsm_timer=self._pet_phys.fsm_timer,
                hover_timer=0.0 if new_phase in ("exiting", "returning") else self._pet_phys.hover_timer,
                arc_sign=self._pet_phys.arc_sign,
                perching=False,
                perch_timer=0.0,
                bounce_seq=self._pet_phys.bounce_seq,
                phase=new_phase,
                bonk_timer=bonk_timer,
                bonk_dir=bonk_dir,
            )

        if trigger_bonk:
            self.trigger_desktop_pet_action("bonk_dizzy")

        if "ui" not in self.config or not isinstance(self.config["ui"], dict):
            self.config["ui"] = {}
        self.config["ui"]["desktop_pet_enabled"] = self.desktop_pet_enabled
        self.config["ui"]["desktop_pet_scale"] = round(self.desktop_pet_scale, 2)
        self.config["ui"]["desktop_pet_mode"] = self.desktop_pet_mode
        self.config["ui"]["desktop_pet_region"] = self.desktop_pet_region
        save_config(self.config, self.config_path)

        if callable(self._on_pet_sync) and (now_window_active != was_window_active):
            self._on_pet_sync(now_window_active)
        elif now_window_active and new_phase in ("exiting", "returning") and callable(self._on_pet_raise):
            self._on_pet_raise()

        payload = self.get_desktop_pet_state()
        self.event_queue.put({"type": "desktop_pet_changed", **payload})
        return {"ok": True, **payload}

    def open_desktop_pet_region_selector(self) -> Dict[str, Any]:
        if callable(self._on_pet_region_select):
            self._on_pet_region_select()
            return {"ok": True}
        return {"ok": False}

    def _next_pet_spin_style(self) -> str:
        if not self._pet_spin_bag:
            self._pet_spin_bag = ["spin_wave", "spin_orbit", "spin_soul"]
            random.shuffle(self._pet_spin_bag)
            if len(self._pet_spin_bag) > 1 and self._pet_spin_bag[-1] == self._pet_last_spin_type:
                self._pet_spin_bag[0], self._pet_spin_bag[-1] = self._pet_spin_bag[-1], self._pet_spin_bag[0]
        self._pet_last_spin_type = self._pet_spin_bag.pop()
        return self._pet_last_spin_type

    def pet_drag_start(self, _screen_x: int = 0, _screen_y: int = 0) -> None:
        cx, cy = get_cursor_pos()
        now_t = time.perf_counter()
        mons = [Rect(*r) for r in get_all_monitor_rects(work_area=True)]
        vrect = Rect(*get_virtual_screen_rect())
        with self._pet_lock:
            self._cached_monitor_rects = mons
            self._cached_vrect = vrect
            self._pet_drag_anchor = (cx, cy, self._pet_phys.x, self._pet_phys.y)
            self._pet_spin_meter = 0.0
            self._pet_spin_prev_pt = (cx, cy)
            self._pet_spin_prev_t = now_t
            self._pet_spin_prev_ang = None
            self._pet_last_slam = None
            self._pet_phys = PetPhysicsState(
                x=self._pet_phys.x,
                y=self._pet_phys.y,
                tx=self._pet_phys.x,
                ty=self._pet_phys.y,
                yaw=self._pet_phys.yaw,
                mode=self._pet_phys.mode,
                flight_region=self._pet_phys.flight_region,
                dragging=True,
                is_escaping=False,
                bounce_seq=self._pet_phys.bounce_seq,
                phase=self._pet_phys.phase,
            )

    def pet_drag_move(self, _screen_x: int = 0, _screen_y: int = 0) -> None:
        cx, cy = get_cursor_pos()
        now_t = time.perf_counter()
        trigger_act = ""
        with self._pet_lock:
            ax, ay, px0, py0 = self._pet_drag_anchor
            raw_nx = px0 + (cx - ax)
            raw_ny = py0 + (cy - ay)

            dpi = max(0.75, float(self._pet_dpi))
            w_half = self._pet_wall_half(dpi)
            use_reg = (self._pet_phys.mode == "region" and self._pet_phys.flight_region is not None)
            clamp_mons: Sequence[Rect] = () if use_reg else self._cached_monitor_rects
            clamp_fallback = self._pet_phys.flight_region if use_reg and self._pet_phys.flight_region is not None else self._cached_vrect
            nx, ny, slam_side = clamp_pet_to_monitors(raw_nx, raw_ny, w_half, clamp_mons, clamp_fallback)
            if slam_side:
                self._pet_drag_anchor = (cx, cy, nx, ny)

            dx_m = nx - self._pet_phys.x
            new_yaw = 1 if dx_m > 2.0 else (-1 if dx_m < -2.0 else self._pet_phys.yaw)

            dt_s = 0.016
            spd = 0.0
            sdx = 0.0
            sdy = 0.0
            if self._pet_spin_prev_pt is not None:
                dt_s = max(0.004, min(0.20, now_t - self._pet_spin_prev_t))
                self._pet_spin_prev_t = now_t
                self._pet_spin_meter = max(0.0, self._pet_spin_meter - dt_s * 26.0)
                sdx = (cx - self._pet_spin_prev_pt[0]) / dpi
                sdy = (cy - self._pet_spin_prev_pt[1]) / dpi
                self._pet_spin_prev_pt = (cx, cy)
                ds = math.hypot(sdx, sdy)
                if ds >= 3.0:
                    spd = ds / dt_s
                    if spd > 520.0:
                        self._pet_spin_meter += min(18.0, (spd - 520.0) * 0.014)
                    ang = math.atan2(sdy, sdx)
                    if self._pet_spin_prev_ang is not None:
                        d_ang = ang - self._pet_spin_prev_ang
                        while d_ang > math.pi:
                            d_ang -= math.pi * 2.0
                        while d_ang < -math.pi:
                            d_ang += math.pi * 2.0
                        if abs(d_ang) > 0.22 and spd > 230.0:
                            self._pet_spin_meter += min(22.0, abs(d_ang) * 14.5)
                    self._pet_spin_prev_ang = ang
            else:
                self._pet_spin_prev_pt = (cx, cy)
                self._pet_spin_prev_t = now_t

            # Ưu tiên phát hiện kéo đập mạnh vào 4 vách màn hình
            moving_into_wall = (
                (slam_side == "left" and sdx < -1.5)
                or (slam_side == "right" and sdx > 1.5)
                or (slam_side == "top" and sdy < -1.5)
                or (slam_side == "bottom" and sdy > 1.5)
            )
            spin_rem = max(0.0, self._pet_phys.spin_dizzy_timer - dt_s)
            if slam_side and moving_into_wall and spd >= 260.0 and now_t >= self._pet_wall_slam_cooldown_until:
                w_style = next_wall_stun_style()
                self._pet_wall_slam_cooldown_until = now_t + 1.85
                self._pet_last_slam = (now_t, slam_side, w_style)
                self._pet_action_wall_side = slam_side
                self._pet_spin_meter = 0.0
                spin_rem = 0.0
                trigger_act = w_style
            elif self._pet_spin_meter >= 100.0 and now_t >= self._pet_spin_cooldown_until:
                self._pet_spin_meter = 0.0
                self._pet_spin_cooldown_until = now_t + 2.6
                trigger_act = self._next_pet_spin_style()
                spin_rem = 2.40

            self._pet_phys = PetPhysicsState(
                x=nx,
                y=ny,
                tx=nx,
                ty=ny,
                yaw=new_yaw,
                mode=self._pet_phys.mode,
                flight_region=self._pet_phys.flight_region,
                dragging=True,
                is_escaping=False,
                bounce_seq=self._pet_phys.bounce_seq,
                phase=self._pet_phys.phase,
                wall_hit_side=slam_side,
                spin_dizzy_timer=spin_rem,
            )

        if trigger_act:
            self.trigger_desktop_pet_action(trigger_act)

    def pet_drag_end(self, throw_vx: float = 0.0, throw_vy: float = 0.0) -> None:
        now_t = time.perf_counter()
        dpi = max(1.0, float(self._pet_dpi))
        max_throw = 2200.0 * dpi
        tvx = max(-max_throw, min(max_throw, float(throw_vx or 0.0)))
        tvy = max(-max_throw, min(max_throw, float(throw_vy or 0.0)))
        with self._pet_lock:
            self._pet_spin_prev_pt = None
            self._pet_spin_prev_ang = None

            w_timer = 0.0
            w_type = ""
            w_side = ""
            w_stage = 0
            spin_rem = self._pet_phys.spin_dizzy_timer

            if self._pet_last_slam is not None and (now_t - self._pet_last_slam[0]) <= 0.85:
                slam_t, w_side, w_type = self._pet_last_slam
                elapsed = max(0.0, now_t - slam_t)
                w_timer = max(0.6, WALL_STUN_DURS.get(w_type, 2.2) - elapsed)
                spin_rem = 0.0
                if w_type == "wall_splat":
                    tvx, tvy = 0.0, 0.0
                elif w_type == "wall_bump":
                    tvx = (280.0 * dpi) if w_side == "left" else ((-280.0 * dpi) if w_side == "right" else 0.0)
                    tvy = (220.0 * dpi) if w_side == "top" else ((-240.0 * dpi) if w_side == "bottom" else -95.0 * dpi)
                elif w_type == "wall_pinball":
                    tvx = (380.0 * dpi) if w_side == "left" else ((-380.0 * dpi) if w_side == "right" else tvx * 0.4)
                    tvy = (320.0 * dpi) if w_side == "top" else ((-340.0 * dpi) if w_side == "bottom" else -110.0 * dpi)
                    w_stage = 1
            elif spin_rem > 0.0:
                soft_v = 135.0 * dpi
                tvx = max(-soft_v, min(soft_v, tvx * 0.25))
                tvy = max(-soft_v, min(soft_v, tvy * 0.25))

            self._pet_last_slam = None
            self._pet_phys = PetPhysicsState(
                x=self._pet_phys.x,
                y=self._pet_phys.y,
                tx=self._pet_phys.x,
                ty=self._pet_phys.y,
                vx=tvx,
                vy=tvy,
                yaw=1 if tvx > 25.0 else (-1 if tvx < -25.0 else self._pet_phys.yaw),
                mode=self._pet_phys.mode,
                flight_region=self._pet_phys.flight_region,
                dragging=False,
                is_escaping=False,
                bounce_seq=self._pet_phys.bounce_seq,
                phase=self._pet_phys.phase,
                wall_stun_timer=w_timer,
                wall_stun_type=w_type,
                wall_hit_side=w_side,
                wall_bounce_stage=w_stage,
                spin_dizzy_timer=spin_rem,
            )

    def show_pet_context_menu(self, _screen_x: int = 0, _screen_y: int = 0) -> None:
        cx, cy = get_cursor_pos()
        if callable(self._on_pet_menu):
            self._on_pet_menu(cx, cy, self.desktop_pet_mode)

    def shutdown(self) -> None:
        """Stops background engines, timers, and global hotkeys cleanly."""
        self._stop_event.set()
        set_high_res_timer(False)
        try:
            self.engine.stop()
        except Exception:
            pass
        try:
            self.farm_engine.stop()
        except Exception:
            pass
        try:
            self.hotkey_mgr.unregister_all()
        except Exception:
            pass
        try:
            self.audit_logger.shutdown()
        except Exception:
            pass

    def start_bot(self) -> Dict[str, Any]:
        if self.farm_engine.state not in (FarmState.STOPPED, FarmState.COMPLETED):
            msg = "Bot Nông Trại đang chạy! Vui lòng bấm [F6] để dừng Nông Trại trước khi bật Câu Cá."
            self.event_queue.put({"type": "toast", "message": msg})
            return {"ok": False, "message": msg}
        self.engine.start()
        return {"ok": True}

    def stop_bot(self) -> Dict[str, Any]:
        self.engine.stop()
        return {"ok": True}

    def set_control_mode(self, new_mode: str) -> Dict[str, Any]:
        if new_mode not in ("pc_keyboard", "emulator_click"):
            return {"ok": False, "control_mode": self.control_mode}
        if self.control_mode == new_mode:
            return {"ok": True, "control_mode": self.control_mode}

        self.control_mode = new_mode
        if "fishing" not in self.config:
            self.config["fishing"] = {}
        self.config["fishing"]["control_mode"] = new_mode
        save_config(self.config, self.config_path)

        if self.engine is not None:
            self.engine.set_control_mode(new_mode)

        is_emu = new_mode == "emulator_click"
        self.on_engine_log(
            "📱 [CHẾ ĐỘ] Đã chuyển sang Giả lập LDPlayer (Click an toàn + đa độ phân giải)."
            if is_emu
            else "🖥️ [CHẾ ĐỘ] Đã chuyển về PC (100% phím F / Space DirectInput)."
        )
        return {"ok": True, "control_mode": self.control_mode}

    def toggle_character_lock(self) -> Dict[str, Any]:
        if self.character_locked:
            self.character_locked = False
            if "fishing" not in self.config:
                self.config["fishing"] = {}
            self.config["fishing"]["character_locked"] = False
            save_config(self.config, self.config_path)
        else:
            self._apply_and_save_character(self.selected_character)
        return {
            "characters": self._character_options(),
            "selected_character": self.selected_character,
            "character_locked": self.character_locked,
        }

    def select_character(self, filename: str) -> Dict[str, Any]:
        self._apply_and_save_character(filename or "columbinaa.png")
        return {
            "characters": self._character_options(),
            "selected_character": self.selected_character,
            "character_locked": self.character_locked,
        }

    def _apply_and_save_character(self, filename: str) -> None:
        self.selected_character = filename
        self.character_locked = True
        if filename == "__AUTO__":
            tpl_path = "AUTO"
        else:
            tpl_path = f"assets/B2_DangCau/vat_neo_ten/archive/{filename}"
            if not os.path.exists(tpl_path):
                tpl_path = f"assets/B2_DangCau/vat_neo_ten/{filename}"

        if "fishing" not in self.config:
            self.config["fishing"] = {}
        self.config["fishing"]["selected_character"] = filename
        self.config["fishing"]["character_locked"] = True
        if "templates" not in self.config:
            self.config["templates"] = {}
        self.config["templates"]["b2_ten_nhan_vat"] = tpl_path
        self.config["templates"]["b2_vat_neo"] = tpl_path
        save_config(self.config, self.config_path)

        if self.engine is not None:
            name_thresh = self.config.get("thresholds", {}).get("b2_ten_nhan_vat", 0.65)
            from core.plate_locator import PlateLocator, PlateTracker

            loc_thresh = min(name_thresh, 0.55) if tpl_path == "AUTO" else name_thresh
            self.engine.plate_locator = PlateLocator(tpl_path, min_score=loc_thresh)
            self.engine.plate_tracker = PlateTracker(
                self.engine.plate_locator,
                center_x=None,
                center_corridor=150.0,
                min_score=min(name_thresh, 0.58),
            )

        if filename == "__AUTO__":
            self.on_engine_log("✨ [NHÂN VẬT] Đã bật chế độ Tự động nhận diện mọi nhân vật!")
        else:
            self.on_engine_log(
                f"🔒 [NHÂN VẬT] Đã chọn và khóa: '{filename}'. Bot chỉ quét duy nhất template này!"
            )

    def prepare_capture_character(self) -> Dict[str, Any]:
        """Captures current screen and validates that a green name plate is visible."""
        try:
            frame, _ = self.engine.capturer.capture(None)
        except Exception as e:
            return {"ok": False, "message": f"Không thể chụp màn hình: {e}"}

        from core.plate_locator import PlateLocator

        excl = self.engine._get_bot_exclude_rects() if self.engine is not None else ()
        cands = PlateLocator("AUTO", min_score=0.55).candidates(frame, exclude_rects=excl)
        if not cands:
            return {
                "ok": False,
                "message": "Không tìm thấy bảng tên xanh lá trên màn hình. Hãy mở game rõ ràng rồi thử lại.",
            }
        self._pending_capture_frame = frame
        return {"ok": True}

    def confirm_capture_character(self, raw_name: str) -> Dict[str, Any]:
        """Normalizes and saves the captured plate under archive/<slug>.png and locks it."""
        if self._pending_capture_frame is None:
            return {"ok": False, "message": "Chưa có khung hình chụp tên."}
        slug = re.sub(r"[^a-zA-Z0-9_-]+", "", (raw_name or "").strip().lower())
        if not slug:
            return {"ok": False, "message": "Vui lòng nhập tên không dấu (a-z, 0-9)."}

        from core.plate_locator import capture_player_plate

        filename = f"{slug}.png"
        save_path = os.path.join("assets", "B2_DangCau", "vat_neo_ten", "archive", filename)
        excl = self.engine._get_bot_exclude_rects() if self.engine is not None else ()
        hit = capture_player_plate(self._pending_capture_frame, save_path, exclude_rects=excl)
        self._pending_capture_frame = None
        if hit is None or not os.path.exists(save_path):
            return {"ok": False, "message": "Không thể cắt và lưu bảng tên từ màn hình hiện tại."}

        self._apply_and_save_character(filename)
        self.on_engine_log(f"📷 [CHỤP TÊN MỚI] Đã lưu & chuẩn hóa '{save_path}' (scale gốc {hit.scale:.2f}x)!")
        return {
            "ok": True,
            "characters": self._character_options(),
            "selected_character": self.selected_character,
            "character_locked": self.character_locked,
        }

    def test_bot_vision(self) -> Dict[str, Any]:
        try:
            import cv2

            full_frame, offset = self.engine.capturer.capture(None)
            h, w = full_frame.shape[:2]
            save_path = r"assets\anh_man_hinh_bot_thay.png"
            cv2.imwrite(save_path, full_frame)

            templates = self.config.get("templates", {})
            thresholds = self.config.get("thresholds", {})
            m1 = self.engine.matcher.match_any(
                full_frame, templates.get("b1_quang_can"), threshold=thresholds.get("b1_quang_can", 0.70)
            )
            m2 = self.engine.matcher.match_any(
                full_frame, templates.get("b2_giat_can"), threshold=thresholds.get("b2_giat_can", 0.70)
            )
            m3 = self.engine.matcher.match_any(
                full_frame, templates.get("b3_bao_quan"), threshold=thresholds.get("b3_bao_quan", 0.70)
            )
            m4 = self.engine.matcher.match_any(
                full_frame,
                templates.get("b4_sua_can_title", "assets/B4_SuaCan/title"),
                threshold=thresholds.get("b4_sua_can", 0.70),
            )
            loc = self.engine.name_locator.locate(full_frame, offset)

            self.on_engine_log("=" * 45)
            self.on_engine_log(f"📸 [SOI MẮT BOT] Đã chụp màn hình ({w}x{h})!")
            self.on_engine_log(f"   - Nút Quăng Cần: {'✅ KHỚP' if m1.found else '❌ KHÔNG KHỚP'} ({m1.confidence:.2f})")
            self.on_engine_log(f"   - Nút Giật Cần : {'✅ KHỚP' if m2.found else '❌ KHÔNG KHỚP'} ({m2.confidence:.2f})")
            self.on_engine_log(f"   - Nút Bảo Quản : {'✅ KHỚP' if m3.found else '❌ KHÔNG KHỚP'} ({m3.confidence:.2f})")
            self.on_engine_log(f"   - Bảng Sửa Cần : {'⚠️ KHỚP' if m4.found else '❌ KHÔNG KHỚP'} ({m4.confidence:.2f})")
            if loc is not None:
                self.on_engine_log(f"   - Tên Nhân Vật : ✅ KHỚP ({loc.name}, {loc.score:.2f})")
            else:
                self.on_engine_log("   - Tên Nhân Vật : ❌ KHÔNG KHỚP (Chưa thấy tên trên màn hình)")
            self.on_engine_log(f"   👉 Ảnh chụp đã lưu vào: {save_path}")
            self.on_engine_log("=" * 45)
            return {"ok": True}
        except Exception as e:
            self.on_engine_log(f"❌ [LỖI SOI MẮT BOT]: {e}")
            return {"ok": False}

    def set_auto_clear(self, target: str, enabled: bool) -> Dict[str, Any]:
        val = bool(enabled)
        if target == "simple":
            self.auto_clear_simple = val
        elif target == "debug":
            self.auto_clear_debug = val
        elif target == "farm":
            self.auto_clear_farm = val
        return {"ok": True}

    def copy_debug_log(self, text: str) -> Dict[str, Any]:
        ok = _copy_text_to_clipboard_win32(text or "")
        return {"ok": ok}

    def open_logs_folder(self, opener: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
        """Opens the persistent audit logs directory in Windows Explorer."""
        try:
            os.makedirs(self.audit_logger.logs_dir, exist_ok=True)
            if opener is not None:
                opener(self.audit_logger.logs_dir)
            else:
                os.startfile(self.audit_logger.logs_dir)
            return {"ok": True, "path": self.audit_logger.logs_dir}
        except Exception as e:
            return {"ok": False, "message": str(e)}

    # --- GitHub Auto-Updater API ---
    def _startup_update_check(self) -> None:
        if self._stop_event.wait(1.5):
            return
        self.check_for_update()

    def get_updater_state(self) -> Dict[str, Any]:
        st = self.updater.load_state()
        return {
            "has_token": self.updater.has_token(),
            "masked_token": self.updater.masked_token(),
            "installed_sha": st.get("installed_sha", ""),
            "repo": st.get("repo", ""),
            "branch": st.get("branch", "main"),
        }

    def save_github_token(self, token: str) -> Dict[str, Any]:
        self.updater.set_token(token)
        return self.check_for_update()

    def check_for_update(self) -> Dict[str, Any]:
        res = self.updater.check_for_update()
        if res.get("status") == "update_available":
            self._pending_remote_sha = res.get("remote_sha", "")
            self.event_queue.put(
                {
                    "type": "update_available",
                    "short_sha": res.get("short_sha", ""),
                    "remote_sha": self._pending_remote_sha,
                    "message": res.get("message", ""),
                    "date": res.get("date", ""),
                }
            )
        return res

    def apply_update_and_restart(self) -> Dict[str, Any]:
        target_sha = self._pending_remote_sha
        if not target_sha:
            chk = self.updater.check_for_update()
            target_sha = chk.get("remote_sha", "")
        res = self.updater.apply_update(target_sha=target_sha)
        if not res.get("ok"):
            return res
        try:
            if getattr(sys, "frozen", False):
                cmd = [sys.executable, "--relaunch"]
            else:
                gui_exe = resolve_gui_python_executable(sys.executable)
                cmd = [gui_exe, os.path.join(BASE_DIR, "app_gui.py"), "--relaunch"]
            subprocess.Popen(cmd, cwd=BASE_DIR)
        except Exception:
            pass
        threading.Timer(0.20, self.exit_completely).start()
        return res

    # --- Farm API ---
    def _set_farm_hidden(self, hidden: bool) -> None:
        if hidden and not self.is_hidden_for_farm:
            self.is_hidden_for_farm = True
            if self._on_hide is not None:
                self._on_hide()
        elif not hidden and self.is_hidden_for_farm:
            self.is_hidden_for_farm = False
            if self._on_show is not None:
                self._on_show()

    def start_farm_bot(self) -> Dict[str, Any]:
        if self.engine.state not in (BotState.STOPPED, BotState.IDLE):
            msg = "Bot Câu Cá đang chạy! Vui lòng bấm [F2] để dừng câu cá trước khi bật Nông Trại."
            self.event_queue.put({"type": "toast", "message": msg})
            return {"ok": False, "message": msg}
        if not self.farm_cfg_mgr.get_enabled_rules():
            msg = "Vui lòng tích chọn ít nhất 1 loại quả trong bảng nông sản trước khi bắt đầu!"
            self.event_queue.put({"type": "toast", "message": msg})
            return {"ok": False, "message": msg}
        self.on_farm_log("👻 [CHẠY NỀN] Đã ẩn cửa sổ app trong lúc thu hoạch! Bấm [F6] bất kỳ lúc nào để dừng & hiện lại app.")
        self._set_farm_hidden(True)
        self.farm_engine.start()
        return {"ok": True}

    def stop_farm_bot(self) -> Dict[str, Any]:
        self.farm_engine.stop()
        self._set_farm_hidden(False)
        if self.is_mini:
            self._set_mini_mode(False)
        return {"ok": True}

    def toggle_fruit(self, name: str) -> Dict[str, Any]:
        rule = self.farm_cfg_mgr.get_rule(name)
        if rule:
            rule.enabled = not rule.enabled
            self.farm_cfg_mgr.save()
            status = "ĐÃ CHỌN" if rule.enabled else "ĐÃ BỎ"
            self.on_farm_log(f"💾 {status} quả '{name}' vào danh sách thu hoạch.")
        return {"farm_rules": self._farm_rules_payload(), "farm_auto_sell": bool(self.farm_cfg_mgr.auto_sell)}

    def update_fruit_kg(self, name: str, val_str: str) -> Dict[str, Any]:
        try:
            val = float(str(val_str).strip()) if str(val_str).strip() else 0.0
        except ValueError:
            val = 0.0
        rule = self.farm_cfg_mgr.get_rule(name)
        if rule:
            rule.max_kg = val
            self.farm_cfg_mgr.save()
            if val > 0:
                self.on_farm_log(f"💾 Đã lưu: '{name}' -> Chỉ thu quả < {val:.2f} kg (Bỏ qua quả khổng lồ).")
            else:
                self.on_farm_log(f"💾 Đã lưu: '{name}' -> Thu hoạch tất cả không giới hạn số kg.")
        return {"farm_rules": self._farm_rules_payload(), "farm_auto_sell": bool(self.farm_cfg_mgr.auto_sell)}

    def add_fruit(self, name: str, kg_str: str, exclude_mutation: bool = True) -> Dict[str, Any]:
        clean = (name or "").strip()
        if clean:
            try:
                val = float(str(kg_str).strip()) if str(kg_str).strip() else 0.0
            except ValueError:
                val = 0.0
            excl = bool(exclude_mutation)
            self.farm_cfg_mgr.set_rule(clean, max_kg=val, enabled=True, exclude_mutation=excl)
            mut_lbl = "Trừ ĐB" if excl else "Thu cả ĐB"
            if val > 0:
                self.on_farm_log(f"➕ Đã thêm quả '{clean}' (Chỉ thu < {val:.2f} kg | {mut_lbl})!")
            else:
                self.on_farm_log(f"➕ Đã thêm quả '{clean}' (Thu hoạch tất cả | {mut_lbl})!")
        return {"farm_rules": self._farm_rules_payload(), "farm_auto_sell": bool(self.farm_cfg_mgr.auto_sell)}

    def toggle_fruit_mutation(self, name: str) -> Dict[str, Any]:
        rule = self.farm_cfg_mgr.get_rule(name)
        if rule:
            new_val = not bool(rule.exclude_mutation)
            self.farm_cfg_mgr.set_exclude_mutation(name, new_val)
            status = "🛡️ BẬT 'Ngoại trừ trái đột biến'" if new_val else "⚡ TẮT 'Ngoại trừ trái đột biến' (thu cả ĐB)"
            self.on_farm_log(f"💾 [{name}] {status}.")
        return {"farm_rules": self._farm_rules_payload(), "farm_auto_sell": bool(self.farm_cfg_mgr.auto_sell)}

    def set_all_fruits_mutation(self, exclude_mutation: bool) -> Dict[str, Any]:
        val = bool(exclude_mutation)
        self.farm_cfg_mgr.set_all_exclude_mutation(val)
        status = "🛡️ BẬT 'Ngoại trừ trái đột biến' cho TẤT CẢ" if val else "⚡ TẮT 'Ngoại trừ trái đột biến' cho TẤT CẢ"
        self.on_farm_log(f"💾 {status}.")
        return {"farm_rules": self._farm_rules_payload(), "farm_auto_sell": bool(self.farm_cfg_mgr.auto_sell)}

    def delete_fruit(self, name: str) -> Dict[str, Any]:
        self.farm_cfg_mgr.remove_rule(name)
        self.on_farm_log(f"🗑️ Đã xóa loại quả '{name}'.")
        return {"farm_rules": self._farm_rules_payload(), "farm_auto_sell": bool(self.farm_cfg_mgr.auto_sell)}

    def set_auto_sell(self, enabled: bool) -> Dict[str, Any]:
        self.farm_cfg_mgr.auto_sell = bool(enabled)
        self.farm_cfg_mgr.save()
        status = "BẬT" if self.farm_cfg_mgr.auto_sell else "TẮT"
        self.on_farm_log(f"💾 Đã {status} chế độ tự động bán tại Oliver khi đầy túi.")
        return {"farm_auto_sell": bool(self.farm_cfg_mgr.auto_sell)}

    def confirm_uac_relaunch(self) -> Dict[str, Any]:
        from core.input_sim import request_uac_relaunch

        if request_uac_relaunch(extra_args=("--relaunch",)):
            self.exit_completely()
            return {"ok": True}
        return {"ok": False}

    # --- Engine Callbacks ---
    def _format_simple_log(self, msg: str) -> Optional[Tuple[str, str]]:
        if any(
            skip in msg
            for skip in ("⏱ [ĐO ĐẠC]", "└ tốn nhiều nhất", "[HIỆU NĂNG]", "record_full", "corpus/stuck", "tự động dọn dẹp")
        ):
            return None

        if "Đã thấy nút Quăng Cần" in msg:
            m = re.search(r"Click(?: an toàn)? tại \((\d+),\s*(\d+)\)", msg)
            coords = f" tại ({m.group(1)}, {m.group(2)})" if m else ""
            return (f"🎣 [BƯỚC 1] Đã quăng cần câu{coords}", "STEP_CAST")

        if "Chờ Dấu Chấm Than -> Giật Cần" in msg and "==>" in msg:
            return ("🎯 [BƯỚC 2] Cần đã ở dưới nước, đang chờ cá cắn...", "STEP_WAIT")

        if "Định vị nhân vật" in msg:
            m = re.search(r"vùng đầu = \((\d+),\s*(\d+)", msg)
            coords = f" tại ({m.group(1)}, {m.group(2)})" if m else ""
            return (f"👤 Đã khóa vị trí nhân vật{coords}", "STEP_INFO")

        if "PHÁT HIỆN DẤU CHẤM THAN" in msg:
            m = re.search(r"tại (\d+),\s*(\d+)", msg)
            coords = f" tại ({m.group(1)}, {m.group(2)})" if m else ""
            return (f"⚡ [BƯỚC 2] CÁ CẮN! Dấu '!'{coords}", "STEP_BITE")

        if "KÍCH HOẠT:" in msg:
            m = re.search(r"tại(?: nút bấm)? \((\d+),\s*(\d+)\)", msg)
            coords = f" tại ({m.group(1)}, {m.group(2)})" if m else ""
            return (f"💥 Đã bấm giật cần{coords}!", "STEP_BITE")

        if "Lưu Cá Vào Balo" in msg and "==>" in msg:
            return ("📦 [BƯỚC 3] Đang chờ kéo cá lên...", "STEP_WAIT")

        if "Đã thấy popup Bảo Quản" in msg or "Đã thấy nút Bảo Quản" in msg:
            return ("📦 [BƯỚC 3] ĐÃ BẢO QUẢN CÁ! (+1 cá 🐟)", "STEP_KEEP")

        if "HOÀN THÀNH 1 VÒNG CÂU" in msg:
            sep = "━" * 32
            return (f"{sep}\n✨ XONG 1 VÒNG CÂU (Tổng: {self.fish_count} con 🐟)\n{sep}", "ROUND_COMPLETE")

        if "TỰ SỬA TRẠNG THÁI" in msg:
            if "Nút Giật Cần vẫn còn" in msg:
                return ("🔄 [TỰ SỬA] Nút Giật Cần còn -> Canh cá tiếp...", "STEP_ADJUST")
            if "Bảo quản" in msg:
                return ("🔄 [TỰ SỬA] Thấy Bảo Quản -> Nhận cá...", "STEP_ADJUST")
            return ("🔄 [TỰ SỬA] Tự nắn chỉnh theo màn hình!", "STEP_ADJUST")

        if "ĐỨT DÂY / HỤT CÁ" in msg:
            return ("⚠️ Đứt dây / hụt cá -> Quăng cần mới.", "STEP_WARN")

        if "CHẶN BONG BÓNG" in msg:
            return ("🛡️ Bỏ qua bóng nhiệm vụ/mong muốn.", "STEP_INFO")

        if "Sửa Cần" in msg or "sửa cần" in msg.lower():
            if "Đã định vị nút Sửa Cần" in msg:
                return ("🔧 [SỬA CẦN] Đã bấm trả tiền sửa...", "STEP_REPAIR")
            if "Đang chờ nút xanh OK" in msg:
                return ("🔧 [SỬA CẦN] Đang chờ sửa chữa...", "STEP_REPAIR")
            if "Đã định vị nút OK" in msg or "Click nút OK sửa cần" in msg:
                return ("🔧 [SỬA CẦN] Đã bấm nút OK xác nhận!", "STEP_REPAIR")
            if "SỬA CẦN HOÀN THÀNH" in msg:
                return ("✅ [SỬA CẦN] Sửa chữa hoàn tất! Tiếp tục.", "STEP_REPAIR")

        if "BOT ĐÃ KHỞI ĐỘNG" in msg:
            return ("🚀 BOT ĐÃ BẮT ĐẦU (F2 để dừng).", "ROUND_COMPLETE")

        if "BOT ĐÃ DỪNG" in msg:
            return ("⏹ BOT ĐÃ DỪNG (F1 để tiếp tục).", "STEP_WARN")

        if "KẸT >30s" in msg:
            return ("⚠️ Cảnh báo: Kẹt >30s! Đã lưu ảnh.", "STEP_WARN")

        return None

    def on_engine_log(self, msg: str) -> None:
        debug_tag = None
        if "PHÁT HIỆN" in msg or "HOÀN THÀNH" in msg or "✅" in msg:
            debug_tag = "SUCCESS"
        elif "CẢNH BÁO" in msg or "HẾT GIỜ" in msg or "⚠️" in msg:
            debug_tag = "WARN"
        elif "LỖI" in msg or "⏹" in msg:
            debug_tag = "ALERT"
        elif "📊" in msg:
            debug_tag = "STATS"
        elif any(k in msg for k in ("🔍", "🚀", "🎣", "🔧", "🔄")):
            debug_tag = "INFO"

        if self.desktop_pet_enabled and any(k in msg for k in ("TÚI ĐỒ ĐÃ ĐẦY", "Cần câu bị hỏng", "KẸT >30s")):
            self.trigger_desktop_pet_action("startle")

        parsed = self._format_simple_log(msg)
        sim_text, sim_tag = parsed if parsed is not None else (None, None)
        ticker = None
        if sim_text:
            clean = sim_text.replace("\n", " ").strip()
            if "━" in clean:
                clean = f"✨ Xong 1 vòng ({self.fish_count} cá)"
            ticker = (clean[:37] + "…") if len(clean) > 38 else clean

        self.event_queue.put(
            {
                "type": "fishing_log",
                "raw": msg,
                "debug_tag": debug_tag,
                "simple_text": sim_text,
                "simple_tag": sim_tag,
                "ticker": ticker,
            }
        )
        if getattr(self, "audit_logger", None) is not None:
            lvl = "ERROR" if debug_tag == "ALERT" else ("WARN" if debug_tag == "WARN" else "INFO")
            self.audit_logger.log("fishing", msg, level=lvl)

    def on_engine_state_change(self, new_state: BotState) -> None:
        self.event_queue.put({"type": "fishing_state", "state": new_state.name})

    def on_fish_caught(self) -> None:
        self.fish_count += 1
        self.event_queue.put({"type": "fish_count", "count": self.fish_count})
        if self.desktop_pet_enabled:
            self.trigger_desktop_pet_action("elemental_cast" if self.fish_count % 5 == 0 else "celebrate")

    def on_engine_mode_changed(self, new_mode: str) -> None:
        self.control_mode = new_mode
        self.event_queue.put({"type": "mode_changed", "mode": new_mode})

    def on_engine_elevation_needed(self) -> None:
        self.event_queue.put({"type": "uac_prompt"})

    def on_farm_log(self, msg: str) -> None:
        tag = "INFO"
        if "ĐÃ THU HOẠCH" in msg or "THU HOẠCH THÀNH CÔNG" in msg or "🎉" in msg or "✨" in msg:
            tag = "HARVEST"
            if "Đang thu" in msg or "Đã bấm" in msg:
                self.farm_harvest_count += 1
        elif "BỎ QUA" in msg or "khổng lồ" in msg.lower() or "vượt ngưỡng" in msg.lower() or ">= " in msg:
            tag = "SKIP_HEAVY"
        elif "ĐẦY TÚI" in msg or "Túi đã đầy" in msg:
            tag = "BAG_FULL"
            if self.desktop_pet_enabled:
                self.trigger_desktop_pet_action("startle")
        elif "BÁN" in msg or "Oliver" in msg:
            tag = "SELL"
            if "BÁN THÀNH CÔNG" in msg:
                self.farm_sell_count += 1
                if self.desktop_pet_enabled:
                    self.trigger_desktop_pet_action("celebrate")
        elif "⚠️" in msg or "LỖI" in msg:
            tag = "WARN"

        self.event_queue.put({"type": "farm_log", "raw": msg, "tag": tag})
        self.event_queue.put(
            {
                "type": "farm_counts",
                "harvest_count": self.farm_harvest_count,
                "sell_count": self.farm_sell_count,
            }
        )
        if getattr(self, "audit_logger", None) is not None:
            lvl = "WARN" if tag == "WARN" else "INFO"
            self.audit_logger.log("farm", msg, level=lvl)

    def on_farm_state_change(self, new_state: FarmState) -> None:
        self.event_queue.put({"type": "farm_state", "state": new_state.name})
        if new_state in (FarmState.STOPPED, FarmState.COMPLETED):
            self._set_farm_hidden(False)
            if self.is_mini:
                self._set_mini_mode(False)


PET_MENU_SIZE: Tuple[int, int] = (256, 360)
TRAY_MENU_SIZE: Tuple[int, int] = (256, 158)


class PetMenuBridge:
    """Isolated JS-API bridge for both Desktop Pet and System Tray Obsidian Glass popup menus."""

    def __init__(self, app: "AutoFishingApp") -> None:
        self._app = app

    def get_state(self) -> Dict[str, Any]:
        ctrl = self._app.controller
        r, g, b = ctrl.get_theme_accent_rgb()
        return {
            "variant": self._app._pet_menu_variant,
            "theme": ctrl.ui_theme,
            "mode": ctrl.desktop_pet_mode,
            "pet_enabled": ctrl.desktop_pet_enabled,
            "startup_enabled": ctrl.windows_startup,
            "accent_rgb": [r, g, b],
        }

    def execute(self, action: str, value: str = "") -> Dict[str, Any]:
        self._app._hide_pet_menu_popup()
        ctrl = self._app.controller
        if action == "set_mode":
            if value == "region":
                self._app.tray_host.open_region_selector()
            elif value in VALID_PET_MODES:
                ctrl.set_desktop_pet(mode=value)
        elif action == "pet_action" and value:
            ctrl.trigger_desktop_pet_action(value)
        elif action == "open_app":
            ctrl.restore_from_tray()
        elif action == "toggle_pet":
            ctrl.set_desktop_pet(enabled=not ctrl.desktop_pet_enabled)
        elif action == "toggle_startup":
            ctrl.set_desktop_pet(startup=not ctrl.windows_startup)
        elif action == "disable_pet":
            ctrl.set_desktop_pet(enabled=False)
        elif action == "exit_app":
            ctrl.exit_completely()
        return {"ok": True}

    def dismiss(self) -> Dict[str, Any]:
        self._app._hide_pet_menu_popup()
        return {"ok": True}

class AutoFishingApp:
    """PyWebView desktop shell hosting the Obsidian Glass UI and BotAppController."""

    def __init__(
        self,
        controller: Optional[BotAppController] = None,
        start_in_tray: bool = False,
        instance_guard: Optional[SingleInstanceGuard] = None,
    ):
        import webview

        set_app_user_model_id("AutoFishingBot.Pro.v2.6")
        self.controller = controller or BotAppController()
        self.start_in_tray = bool(start_in_tray)
        self._instance_guard = instance_guard
        self.icon_path = get_app_icon_path()
        if getattr(sys, "frozen", False):
            threading.Thread(
                target=ensure_desktop_shortcut,
                args=(sys.executable, self.icon_path),
                daemon=True,
            ).start()
        html_path = os.path.join(BASE_DIR, "ui", "obsidian_glass.html")
        self.hwnd: Optional[int] = None
        self._pet_stop = threading.Event()
        self._pet_thread: Optional[threading.Thread] = None
        self._tray_notified = self.start_in_tray

        self.window = webview.create_window(
            title="Auto Fishing Bot - Play Together [Pro Edition]",
            url=html_path,
            js_api=self.controller,
            width=EXPANDED_SIZE[0],
            height=EXPANDED_SIZE[1],
            min_size=(400, 220),
            resizable=True,
            frameless=True,
            easy_drag=False,
            on_top=True,
            hidden=self.start_in_tray,
            background_color="#0c0f18",
        )
        self.window.events.loaded += self._on_window_loaded
        self.window.events.closing += self._on_window_closing

        self._pet_menu_hwnd: Optional[int] = None
        self._pet_menu_styled: bool = False
        self._pet_menu_opened_at: float = 0.0
        self._pet_menu_variant: str = "pet"

        pet_menu_html = os.path.join(BASE_DIR, "ui", "pet_menu.html")
        self._pet_menu_bridge = PetMenuBridge(self)
        self.pet_menu_window = webview.create_window(
            title="AutoFishingPetMenuPopup",
            url=pet_menu_html,
            js_api=self._pet_menu_bridge,
            width=PET_MENU_SIZE[0],
            height=PET_MENU_SIZE[1],
            resizable=False,
            frameless=True,
            easy_drag=False,
            on_top=True,
            hidden=True,
            background_color="#0c1224",
        )
        self.pet_menu_window.events.loaded += self._on_pet_menu_loaded

        self.tray_host = WinFormsTrayAndOverlayHost(
            icon_path=self.icon_path,
            callbacks={
                "open_app": self.controller.restore_from_tray,
                "toggle_pet": lambda: self.controller.set_desktop_pet(enabled=not self.controller.desktop_pet_enabled),
                "disable_pet": lambda: self.controller.set_desktop_pet(enabled=False),
                "set_pet_mode": lambda m: self.controller.set_desktop_pet(mode=m),
                "set_pet_region": lambda r: self.controller.set_desktop_pet(enabled=True, mode="region", region=list(r)),
                "toggle_startup": lambda: self.controller.set_desktop_pet(startup=not self.controller.windows_startup),
                "exit_app": self.controller.exit_completely,
                "pet_drag_start": self.controller.pet_drag_start,
                "pet_drag_move": self.controller.pet_drag_move,
                "pet_drag_end": self.controller.pet_drag_end,
                "pet_action": self.controller.trigger_desktop_pet_action,
                "open_pet_menu": self._show_pet_menu_popup,
                "open_tray_menu": self._show_tray_menu_popup,
                "get_pet_mode": lambda: self.controller.desktop_pet_mode,
                "get_accent_rgb": self.controller.get_theme_accent_rgb,
                "get_menu_state": lambda: {
                    "pet_enabled": self.controller.desktop_pet_enabled,
                    "startup_enabled": self.controller.windows_startup,
                },
            },
        )
        self.controller._on_pet_sync = self._sync_pet_window
        self.controller._on_pet_raise = self.tray_host.raise_pet_topmost
        self.controller._on_pet_menu = self._show_pet_menu_popup
        self.controller._on_pet_region_select = self.tray_host.open_region_selector
        self.controller._on_main_rect = self._get_visible_main_rect
        self.controller._on_pet_png_frame = self.tray_host.update_pet_png_frame
        self.controller._on_pet_happy = self.tray_host.get_happy_remaining

        self.controller.bind_window_callbacks(
            on_resize=self._resize_window,
            on_topmost=self._set_topmost,
            on_opacity=self._set_opacity,
            on_minimize=self._minimize_window,
            on_close=self._close_window,
            on_hide=self._hide_window,
            on_show=self._show_window,
        )

    def _dispatch_window_action(self, fn: Callable[[], None], delay: float = 0.03) -> None:
        """Runs WinForms window calls off the JS-API IPC callback to prevent WebView2 STA deadlock."""
        def _runner() -> None:
            try:
                fn()
            except Exception:
                pass

        t = threading.Timer(delay, _runner)
        t.daemon = True
        t.start()

    def _minimize_window(self) -> None:
        self._dispatch_window_action(self.window.minimize)

    def _release_instance_lock(self) -> None:
        if self._instance_guard is not None:
            try:
                self._instance_guard.release()
            except Exception:
                pass

    def _on_external_wake(self) -> None:
        """Handles a wake signal from a second manual app launch by restoring & focusing this window."""
        self.controller.restore_from_tray()

    def _close_window(self) -> None:
        self._release_instance_lock()

        def _do_destroy() -> None:
            self._pet_stop.set()
            set_high_res_timer(False)
            try:
                self.pet_menu_window.destroy()
            except Exception:
                pass
            try:
                self.tray_host.stop()
            except Exception:
                pass
            self.window.destroy()

        self._dispatch_window_action(_do_destroy, delay=0.05)

    def _hide_window(self) -> None:
        def _do_hide() -> None:
            self.window.hide()
            if not self._tray_notified:
                self._tray_notified = True
                self.tray_host.show_tray_balloon(
                    "Auto Fishing Pro",
                    "Pet vẫn đang chạy nền! Chuột phải vào icon Khay hệ thống hoặc vào Pet để Thoát hẳn.",
                )

        self._dispatch_window_action(_do_hide)

    def _show_window(self) -> None:
        def _do_show() -> None:
            self.window.show()
            hwnd = self._ensure_hwnd()
            if hwnd:
                apply_windows11_rounded_corners(hwnd)
                set_window_topmost(hwnd, self.controller.is_topmost)
                set_window_icon(hwnd, self.icon_path)
                bring_window_to_front(hwnd)

        self._dispatch_window_action(_do_show)

    def _ensure_hwnd(self) -> Optional[int]:
        if not self.hwnd:
            self.hwnd = get_window_hwnd(self.window)
        return self.hwnd

    def _get_visible_main_rect(self) -> Optional[Tuple[int, int, int, int]]:
        hwnd = self._ensure_hwnd()
        if not is_window_visible_and_normal(hwnd):
            return None
        return get_window_rect(hwnd)

    def _on_window_loaded(self) -> None:
        hwnd = self._ensure_hwnd()
        if hwnd:
            apply_windows11_rounded_corners(hwnd)
            set_window_topmost(hwnd, self.controller.is_topmost)
            set_window_icon(hwnd, self.icon_path)
        self.tray_host.start()
        self._sync_pet_window(self.controller.desktop_pet_phase != "in_app")
        if self.start_in_tray:
            self.controller.minimize_to_tray()
        if self._instance_guard is not None:
            self._instance_guard.start_wake_listener(self._on_external_wake)
        self._start_pet_loop()

    def _sync_pet_window(self, enabled: bool) -> None:
        try:
            set_high_res_timer(bool(enabled))
            self.tray_host.set_pet_visible(bool(enabled))
            if enabled:
                with self.controller._pet_lock:
                    px, py = float(self.controller._pet_phys.x), float(self.controller._pet_phys.y)
                self.tray_host.move_pet_center(px, py)
        except Exception:
            pass

    def _on_pet_arrived_in_app(self, anchor_dict: Dict[str, Any]) -> None:
        payload = json.dumps(anchor_dict)

        def _handoff_js() -> None:
            try:
                self.window.evaluate_js(
                    f"window.__onDesktopPetArrived && window.__onDesktopPetArrived({payload})"
                )
            except Exception:
                pass

        def _hide_desktop_if_still_in_app() -> None:
            if self.controller.desktop_pet_phase == "in_app":
                self._sync_pet_window(False)

        self._dispatch_window_action(_handoff_js, delay=0.005)
        self._dispatch_window_action(_hide_desktop_if_still_in_app, delay=0.040)

    def _on_pet_menu_loaded(self) -> None:
        self._ensure_pet_menu_styled()

    def _ensure_pet_menu_styled(self) -> Optional[int]:
        hwnd = self._pet_menu_hwnd or get_window_hwnd(self.pet_menu_window)
        if not hwnd:
            return None
        self._pet_menu_hwnd = hwnd
        if not self._pet_menu_styled:
            set_tool_window_style(hwnd)
            apply_windows11_rounded_corners(hwnd)
            set_window_topmost(hwnd, True)
            set_window_opacity(hwnd, 0.96)
            native = getattr(self.pet_menu_window, "native", None)
            if native is not None:
                def _on_deactivate(_s, _e):
                    if (time.perf_counter() - self._pet_menu_opened_at) > 0.18:
                        self._hide_pet_menu_popup()

                native.Deactivate += _on_deactivate
            self._pet_menu_styled = True
        return hwnd

    def _open_popup_menu(
        self,
        screen_x: int,
        screen_y: int,
        variant: str,
        base_size: Tuple[int, int],
        state_dict: Dict[str, Any],
    ) -> None:
        self._pet_menu_variant = variant
        payload = json.dumps(state_dict, ensure_ascii=False)

        def _open() -> None:
            hwnd = self._ensure_pet_menu_styled()
            wx, wy, ww, wh = get_monitor_rect_at_point(int(screen_x), int(screen_y), work_area=True)
            mon_dpi = get_dpi_scale_at_point(int(screen_x), int(screen_y))
            margin = int(round(8 * mon_dpi))
            target_w = max(210, int(round(base_size[0] * mon_dpi)))
            target_h = max(120, int(round(base_size[1] * mon_dpi)))

            def _clamp(mw: int, mh: int) -> Tuple[int, int]:
                right = wx + ww
                bottom = wy + wh
                px = screen_x if (screen_x + mw + margin <= right) else (screen_x - mw)
                py = screen_y if (screen_y + mh + margin <= bottom) else (screen_y - mh)
                return (
                    max(wx + margin, min(right - mw - margin, int(px))),
                    max(wy + margin, min(bottom - mh - margin, int(py))),
                )

            try:
                self.pet_menu_window.evaluate_js(
                    f"window.updatePetMenuState && window.updatePetMenuState({payload})"
                )
            except Exception:
                pass

            if hwnd:
                px, py = _clamp(target_w, target_h)
                move_window_pos(hwnd, px, py, target_w, target_h, topmost=True)

            self._pet_menu_opened_at = time.perf_counter()
            self.pet_menu_window.show()

            hwnd = self._ensure_pet_menu_styled()
            if hwnd:
                px, py = _clamp(target_w, target_h)
                move_window_pos(hwnd, px, py, target_w, target_h, topmost=True)
                activate_window_foreground(hwnd)

        self._dispatch_window_action(_open, delay=0.01)

    def _show_pet_menu_popup(
        self,
        screen_x: int,
        screen_y: int,
        current_mode: Optional[str] = None,
    ) -> None:
        ctrl = self.controller
        r, g, b = ctrl.get_theme_accent_rgb()
        self._open_popup_menu(
            screen_x=screen_x,
            screen_y=screen_y,
            variant="pet",
            base_size=PET_MENU_SIZE,
            state_dict={
                "variant": "pet",
                "theme": ctrl.ui_theme,
                "mode": current_mode or ctrl.desktop_pet_mode,
                "accent_rgb": [r, g, b],
            },
        )

    def _show_tray_menu_popup(self, screen_x: int, screen_y: int) -> None:
        ctrl = self.controller
        r, g, b = ctrl.get_theme_accent_rgb()
        self._open_popup_menu(
            screen_x=screen_x,
            screen_y=screen_y,
            variant="tray",
            base_size=TRAY_MENU_SIZE,
            state_dict={
                "variant": "tray",
                "theme": ctrl.ui_theme,
                "pet_enabled": ctrl.desktop_pet_enabled,
                "startup_enabled": ctrl.windows_startup,
                "accent_rgb": [r, g, b],
            },
        )

    def _hide_pet_menu_popup(self) -> None:
        self._dispatch_window_action(self.pet_menu_window.hide, delay=0.01)

    def _start_pet_loop(self) -> None:
        if self._pet_thread is not None and self._pet_thread.is_alive():
            return

        def _loop() -> None:
            t0 = time.perf_counter()
            last_t = t0
            idle_since = None
            last_perch_check = 0.0
            last_mon_check = 0.0
            cached_perch_rect: Optional[Rect] = None
            cached_monitor_rects: List[Rect] = [Rect(*r) for r in get_all_monitor_rects(work_area=True)]
            cached_vrect = Rect(*get_virtual_screen_rect())

            while not self._pet_stop.is_set():
                now_t = time.perf_counter()
                dt = now_t - last_t
                last_t = now_t
                t_sec = now_t - t0

                if self.controller.desktop_pet_phase != "in_app":
                    if (now_t - last_mon_check) >= 1.0:
                        last_mon_check = now_t
                        cached_monitor_rects = [Rect(*r) for r in get_all_monitor_rects(work_area=True)]
                        cached_vrect = Rect(*get_virtual_screen_rect())
                        self.controller._cached_monitor_rects = cached_monitor_rects
                        self.controller._cached_vrect = cached_vrect

                    with self.controller._pet_lock:
                        px_now, py_now = self.controller._pet_phys.x, self.controller._pet_phys.y

                    pet_dpi = get_dpi_scale_at_point(int(round(px_now)), int(round(py_now)))
                    main_h = self._ensure_hwnd() or 0
                    app_dpi = get_dpi_scale_for_hwnd(main_h) if main_h else pet_dpi
                    self.controller._pet_dpi = pet_dpi
                    self.controller._app_dpi = app_dpi

                    bot_active = self.controller.is_any_bot_active()
                    avoid = self.controller.get_pet_avoid_rects()
                    body_sz = self.controller._pet_body_px(pet_dpi)
                    wall_half = self.controller._pet_wall_half(pet_dpi)

                    cur_phase = self.controller.desktop_pet_phase
                    cur_mode = self.controller.desktop_pet_mode
                    cursor_pt = get_cursor_pos() if (cur_mode == "follow" and not bot_active) else None

                    app_rect_obj: Optional[Rect] = None
                    if (
                        cur_phase in ("exiting", "returning")
                        and not self.controller.is_in_tray
                        and is_window_visible_and_normal(main_h)
                    ):
                        mrc = get_window_rect(main_h)
                        if mrc is not None and mrc[2] >= 200 and mrc[3] >= 120:
                            app_rect_obj = Rect(*mrc)

                    if cur_phase == "outside" and cur_mode == "free" and not bot_active:
                        if (now_t - last_perch_check) >= 0.45:
                            last_perch_check = now_t
                            fg_rc = get_foreground_perch_rect(
                                exclude_hwnds=(main_h, self.tray_host.pet_hwnd)
                            )
                            cached_perch_rect = Rect(*fg_rc) if fg_rc is not None else None
                    else:
                        cached_perch_rect = None

                    arrived_info = None
                    with self.controller._pet_lock:
                        prev_p = self.controller._pet_phys.phase
                        prev_bounce = self.controller._pet_phys.bounce_seq
                        phys = step_pet_physics(
                            self.controller._pet_phys,
                            dt=dt,
                            screen_rect=cached_vrect,
                            pet_size=body_sz,
                            avoid_rects=avoid,
                            cursor_pos=cursor_pt,
                            perch_rect=cached_perch_rect,
                            bot_active=bot_active,
                            app_rect=app_rect_obj,
                            monitor_rects=cached_monitor_rects,
                            dpi_scale=pet_dpi,
                            wall_half=wall_half,
                        )
                        self.controller._pet_phys = phys
                        self.controller.desktop_pet_phase = phys.phase
                        if phys.bounce_seq > prev_bounce and phys.wall_stun_type:
                            self.controller._pet_action_wall_side = phys.wall_hit_side
                            self.controller._pet_action_type = phys.wall_stun_type
                            self.controller._pet_action_seq += 1
                        if app_rect_obj is not None:
                            min_in_l, out_d_l, _, _ = eval_app_edge_relation(
                                phys.x,
                                phys.y,
                                (app_rect_obj.x, app_rect_obj.y, app_rect_obj.w, app_rect_obj.h),
                            )
                            self.controller._pet_app_edge_signed = out_d_l if out_d_l > 0.0 else -min_in_l
                        elif phys.phase == "outside":
                            self.controller._pet_app_edge_signed = 999.0
                        if prev_p != "in_app" and phys.phase == "in_app":
                            self.controller._js_pet_frame_ready = False
                            if app_rect_obj is not None:
                                nx_norm = (phys.x - app_rect_obj.x) / max(1.0, float(app_rect_obj.w))
                                ny_norm = (phys.y - app_rect_obj.y) / max(1.0, float(app_rect_obj.h))
                            else:
                                nx_norm, ny_norm = 0.5, 0.5
                            self.controller._pet_return_seq += 1
                            arrived_info = {
                                "seq": self.controller._pet_return_seq,
                                "norm_x": round(max(0.05, min(0.95, float(nx_norm))), 4),
                                "norm_y": round(max(0.05, min(0.95, float(ny_norm))), 4),
                                "yaw": 1 if phys.yaw >= 0 else -1,
                                "vx": round(float(phys.vx), 1),
                                "vy": round(float(phys.vy), 1),
                            }
                            self.controller._pet_last_return_anchor = arrived_info

                    if arrived_info is not None:
                        self.controller.event_queue.put(
                            {"type": "desktop_pet_changed", **self.controller.get_desktop_pet_state()}
                        )
                        self._on_pet_arrived_in_app(arrived_info)
                        continue

                    if (phys.mode == "idle" or phys.perching) and not phys.dragging and not phys.is_escaping:
                        if idle_since is None:
                            idle_since = now_t
                    else:
                        idle_since = None

                    is_sleepy = phys.perching or (idle_since is not None and (now_t - idle_since) >= 8.0)
                    self.controller._pet_idle_sleepy = is_sleepy

                    need_top = phys.phase in ("exiting", "returning")
                    if self.controller._js_pet_frame_ready:
                        self.tray_host.move_pet_center(phys.x, phys.y, ensure_topmost=need_top)
                    elif self.controller._pet_enabled_at > 0.0 and (now_t - self.controller._pet_enabled_at) > 2.0:
                        fallback_sz = self.controller._pet_window_px()
                        px = int(round(phys.x - fallback_sz / 2.0))
                        py = int(round(phys.y - fallback_sz / 2.0))
                        blink = (t_sec % 3.1) < 0.16
                        self.tray_host.update_pet_visual(
                            x=px,
                            y=py,
                            size_px=fallback_sz,
                            mascot_id=self.controller.ui_mascot_id,
                            theme=self.controller.ui_theme,
                            mascot_tint=self.controller.ui_mascot_tint,
                            t_sec=t_sec,
                            yaw=phys.yaw,
                            is_escaping=phys.is_escaping,
                            is_idle_sleepy=is_sleepy,
                            blink=blink,
                        )
                        if need_top:
                            self.tray_host.raise_pet_topmost()
                    else:
                        self.tray_host.move_pet_center(phys.x, phys.y, ensure_topmost=need_top)
                    time.sleep(0.015)
                else:
                    idle_since = None
                    cached_perch_rect = None
                    time.sleep(0.20)

        self._pet_thread = threading.Thread(target=_loop, daemon=True)
        self._pet_thread.start()

    def _on_window_closing(self) -> None:
        self._pet_stop.set()
        set_high_res_timer(False)
        self._release_instance_lock()
        try:
            self.pet_menu_window.destroy()
        except Exception:
            pass
        try:
            self.tray_host.stop()
        except Exception:
            pass
        self.controller.shutdown()

    def _resize_window(self, w: int, h: int) -> None:
        self._dispatch_window_action(lambda: self.window.resize(w, h))

    def _set_topmost(self, topmost: bool) -> None:
        def _do_topmost() -> None:
            hwnd = self._ensure_hwnd()
            if hwnd:
                set_window_topmost(hwnd, topmost)
            else:
                self.window.on_top = topmost

        self._dispatch_window_action(_do_topmost, delay=0.01)

    def _set_opacity(self, alpha: float) -> None:
        def _do_opacity() -> None:
            hwnd = self._ensure_hwnd()
            if hwnd:
                set_window_opacity(hwnd, alpha)

        self._dispatch_window_action(_do_opacity, delay=0.01)

    def run(self) -> None:
        import webview

        storage_dir = os.path.join(BASE_DIR, ".webview2_cache")
        _clear_webview2_http_cache(storage_dir)
        try:
            os.makedirs(storage_dir, exist_ok=True)
            webview.start(gui="edgechromium", debug=False, private_mode=False, storage_path=storage_dir)
        except TypeError:
            webview.start(gui="edgechromium", debug=False)


def _clear_webview2_http_cache(storage_dir: str) -> None:
    """Clears Edge WebView2 disk/code cache on startup while preserving Local Storage."""
    import shutil

    default_profile = os.path.join(storage_dir, "EBWebView", "Default")
    for sub in ("Cache", "Code Cache"):
        target = os.path.join(default_profile, sub)
        if os.path.isdir(target):
            shutil.rmtree(target, ignore_errors=True)


def main() -> None:
    start_in_tray = "--tray" in sys.argv
    is_relaunch = "--relaunch" in sys.argv

    guard = SingleInstanceGuard()
    acquired = guard.acquire(wait_timeout_s=6.0 if is_relaunch else 0.0)
    if not acquired:
        if not start_in_tray:
            guard.signal_existing_instance()
        return

    try:
        sync_windows_startup_command()
        if start_in_tray and not bool(load_config().get("ui", {}).get("desktop_pet_enabled", False)):
            return
        app = AutoFishingApp(start_in_tray=start_in_tray, instance_guard=guard)
        app.run()
    except Exception as e:
        import traceback

        crash_path = os.path.join(BASE_DIR, "crash_log.txt")
        with open(crash_path, "w", encoding="utf-8") as f:
            traceback.print_exc(file=f)
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                f"Ứng dụng gặp lỗi khi khởi động:\n{e}\n\nXem chi tiết tại file {crash_path}",
                "Lỗi Khởi Động - AutoFishingBot",
                0x10,
            )
        except Exception:
            pass
    finally:
        guard.release()


if __name__ == "__main__":
    main()
