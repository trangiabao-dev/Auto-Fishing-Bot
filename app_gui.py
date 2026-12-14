import ctypes
import json
import os
import queue
import re
import subprocess
import sys
import threading
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from bot_engine import BotEngine, BotState
from core.audit_logger import AuditLogger
from core.farm_config_manager import FarmConfigManager
from core.farm_engine import FarmEngine, FarmState
from core.hotkey_manager import HotkeyManager, is_game_or_emulator_foreground
from core.path_utils import get_logs_dir
from core.updater import GitHubUpdater
from ui.window_win32 import (
    apply_windows11_rounded_corners,
    ensure_desktop_shortcut,
    get_window_hwnd,
    set_app_user_model_id,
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

        self.hotkey_mgr = HotkeyManager()
        self._setup_hotkeys()

        self.on_engine_log("✨ Ứng dụng đã sẵn sàng! Bấm [F1] để bắt đầu câu cá, [F2] để dừng.")
        self.on_farm_log("🌾 Hệ thống Nông trại đã sẵn sàng! Tích chọn quả và bấm [F5] để chạy.")

        if start_timers:
            t = threading.Thread(target=self._auto_clear_loop, daemon=True)
            t.start()
            if self.updater.has_token():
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

    def close_window(self) -> None:
        self.shutdown()
        if self._on_close is not None:
            self._on_close()

    def shutdown(self) -> None:
        """Stops background engines, timers, and global hotkeys cleanly."""
        self._stop_event.set()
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
            cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.join(BASE_DIR, "app_gui.py")]
            subprocess.Popen(cmd, cwd=BASE_DIR)
        except Exception:
            pass
        threading.Timer(0.35, self.close_window).start()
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

        if request_uac_relaunch():
            self.close_window()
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
        elif "BÁN" in msg or "Oliver" in msg:
            tag = "SELL"
            if "BÁN THÀNH CÔNG" in msg:
                self.farm_sell_count += 1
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


class AutoFishingApp:
    """PyWebView desktop shell hosting the Obsidian Glass UI and BotAppController."""

    def __init__(self, controller: Optional[BotAppController] = None):
        import webview

        set_app_user_model_id("AutoFishingBot.Pro.v2.6")
        self.controller = controller or BotAppController()
        self.icon_path = get_app_icon_path()
        if getattr(sys, "frozen", False):
            threading.Thread(
                target=ensure_desktop_shortcut,
                args=(sys.executable, self.icon_path),
                daemon=True,
            ).start()
        html_path = os.path.join(BASE_DIR, "ui", "obsidian_glass.html")
        self.hwnd: Optional[int] = None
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
            background_color="#0c0f18",
        )
        self.window.events.loaded += self._on_window_loaded
        self.window.events.closing += self._on_window_closing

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

    def _close_window(self) -> None:
        self._dispatch_window_action(self.window.destroy, delay=0.05)

    def _hide_window(self) -> None:
        self._dispatch_window_action(self.window.hide)

    def _show_window(self) -> None:
        def _do_show() -> None:
            self.window.show()
            hwnd = self._ensure_hwnd()
            if hwnd:
                apply_windows11_rounded_corners(hwnd)
                set_window_topmost(hwnd, self.controller.is_topmost)
                set_window_icon(hwnd, self.icon_path)

        self._dispatch_window_action(_do_show)

    def _ensure_hwnd(self) -> Optional[int]:
        if not self.hwnd:
            self.hwnd = get_window_hwnd(self.window)
        return self.hwnd

    def _on_window_loaded(self) -> None:
        hwnd = self._ensure_hwnd()
        if hwnd:
            apply_windows11_rounded_corners(hwnd)
            set_window_topmost(hwnd, self.controller.is_topmost)
            set_window_icon(hwnd, self.icon_path)

    def _on_window_closing(self) -> None:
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

        # Prevent Edge WebView2 from freezing frameless windows when minimized or occluded
        os.environ.setdefault(
            "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS",
            "--disable-features=CalculateNativeWinOcclusion --disable-renderer-backgrounding",
        )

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
    try:
        app = AutoFishingApp()
        app.run()
    except Exception as e:
        import traceback

        with open("crash_log.txt", "w", encoding="utf-8") as f:
            traceback.print_exc(file=f)
        try:
            ctypes.windll.user32.MessageBoxW(
                0,
                f"Ứng dụng gặp lỗi khi khởi động:\n{e}\n\nXem chi tiết tại file crash_log.txt",
                "Lỗi Khởi Động - AutoFishingBot",
                0x10,
            )
        except Exception:
            pass


if __name__ == "__main__":
    main()
