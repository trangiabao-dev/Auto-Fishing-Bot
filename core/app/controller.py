"""Application Facade bridging PyWebView JS-API with Fishing, Farm, and Desktop Pet services."""
from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from bot_engine import BotEngine, BotState
from core.app.desktop_pet_service import DesktopPetService
from core.app.log_formatter import LogFormatter, copy_text_to_clipboard_win32
from core.app.prefs_service import PrefsService
from core.desktop_pet_avoid import build_fishing_avoid_rects
from core.farm_config_manager import FarmConfigManager
from core.farm_engine import FarmEngine, FarmState
from core.geometry import Rect
from core.hotkey_manager import HotkeyManager, is_game_or_emulator_foreground
from core.platform.audit_logger import AuditLogger
from core.platform.error_catalog import ErrorReporter
from core.platform.path_utils import get_base_dir, get_logs_dir
from core.platform.startup_win32 import resolve_gui_python_executable
from core.updater import GitHubUpdater
from ui.window_win32 import get_primary_screen_wh, set_high_res_timer

EXPANDED_SIZE: Tuple[int, int] = (430, 525)
MINI_SIZE: Tuple[int, int] = (430, 228)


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


class BotAppController:
    """Headless-testable JS API facade delegating to cohesive domain & platform services."""

    def __init__(
        self,
        config_path: str = "config.json",
        farm_config_path: Optional[str] = None,
        logs_dir: Optional[str] = None,
        start_timers: bool = True,
    ):
        self.config_path = config_path
        self.event_queue: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self.audit_logger = AuditLogger(logs_dir=logs_dir or get_logs_dir())
        self.error_reporter = ErrorReporter(
            audit_logger=self.audit_logger,
            on_notify=lambda err: self.event_queue.put({"type": "toast", "message": err.format_ui()}),
        )
        self.prefs = PrefsService(config_path=config_path, error_reporter=self.error_reporter)
        self.config = self.prefs.config
        self.updater = GitHubUpdater(base_dir=os.path.dirname(os.path.abspath(config_path)) or get_base_dir())
        self._pending_remote_sha: str = ""

        self.is_in_tray: bool = False
        self._force_exiting: bool = False

        self.pet_service = DesktopPetService(
            prefs=self.prefs,
            on_event=self.event_queue.put,
            is_in_tray_provider=lambda: self.is_in_tray,
            error_reporter=self.error_reporter,
        )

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

        templates = self.config.setdefault("templates", {})
        templates["b2_ten_nhan_vat"] = active_char_path
        templates["b2_vat_neo"] = active_char_path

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
            threading.Thread(target=self._auto_clear_loop, daemon=True).start()
            threading.Thread(target=self._startup_update_check, daemon=True).start()

    # --- Backward-compatible UI & Desktop Pet property forwarders ---
    @property
    def ui_theme(self) -> str:
        return self.prefs.ui_theme

    @ui_theme.setter
    def ui_theme(self, val: str) -> None:
        self.prefs.ui_theme = val

    @property
    def ui_logstyle(self) -> str:
        return self.prefs.ui_logstyle

    @ui_logstyle.setter
    def ui_logstyle(self, val: str) -> None:
        self.prefs.ui_logstyle = val

    @property
    def farm_log_hidden(self) -> bool:
        return self.prefs.farm_log_hidden

    @farm_log_hidden.setter
    def farm_log_hidden(self, val: bool) -> None:
        self.prefs.farm_log_hidden = val

    @property
    def ui_mascots(self) -> bool:
        return self.prefs.ui_mascots

    @ui_mascots.setter
    def ui_mascots(self, val: bool) -> None:
        self.prefs.ui_mascots = val

    @property
    def ui_mascot_id(self) -> str:
        return self.prefs.ui_mascot_id

    @ui_mascot_id.setter
    def ui_mascot_id(self, val: str) -> None:
        self.prefs.ui_mascot_id = val

    @property
    def ui_mascot_tint(self) -> bool:
        return self.prefs.ui_mascot_tint

    @ui_mascot_tint.setter
    def ui_mascot_tint(self, val: bool) -> None:
        self.prefs.ui_mascot_tint = val

    @property
    def ui_face_config(self) -> Dict[str, Any]:
        return self.prefs.ui_face_config

    @ui_face_config.setter
    def ui_face_config(self, val: Dict[str, Any]) -> None:
        self.prefs.ui_face_config = val

    @property
    def desktop_pet_enabled(self) -> bool:
        return self.pet_service.enabled

    @desktop_pet_enabled.setter
    def desktop_pet_enabled(self, val: bool) -> None:
        self.pet_service.enabled = bool(val)

    @property
    def desktop_pet_phase(self) -> str:
        return self.pet_service.phase

    @desktop_pet_phase.setter
    def desktop_pet_phase(self, val: str) -> None:
        self.pet_service.phase = str(val)

    @property
    def desktop_pet_scale(self) -> float:
        return self.pet_service.scale

    @desktop_pet_scale.setter
    def desktop_pet_scale(self, val: float) -> None:
        self.pet_service.scale = float(val)

    @property
    def desktop_pet_mode(self) -> str:
        return self.pet_service.mode

    @desktop_pet_mode.setter
    def desktop_pet_mode(self, val: str) -> None:
        self.pet_service.mode = str(val)

    @property
    def desktop_pet_region(self) -> Optional[List[int]]:
        return self.pet_service.region

    @desktop_pet_region.setter
    def desktop_pet_region(self, val: Optional[List[int]]) -> None:
        self.pet_service.region = val

    @property
    def windows_startup(self) -> bool:
        return self.pet_service.windows_startup

    @windows_startup.setter
    def windows_startup(self, val: bool) -> None:
        self.pet_service.windows_startup = bool(val)

    @property
    def _pet_phys(self):
        return self.pet_service.phys

    @_pet_phys.setter
    def _pet_phys(self, val) -> None:
        self.pet_service.phys = val

    @property
    def _pet_lock(self):
        return self.pet_service.lock

    @property
    def _pet_dpi(self) -> float:
        return self.pet_service.pet_dpi

    @_pet_dpi.setter
    def _pet_dpi(self, val: float) -> None:
        self.pet_service.pet_dpi = float(val)

    @property
    def _app_dpi(self) -> float:
        return self.pet_service.app_dpi

    @_app_dpi.setter
    def _app_dpi(self, val: float) -> None:
        self.pet_service.app_dpi = float(val)

    @property
    def _pet_app_edge_signed(self) -> float:
        return self.pet_service.app_edge_signed

    @_pet_app_edge_signed.setter
    def _pet_app_edge_signed(self, val: float) -> None:
        self.pet_service.app_edge_signed = float(val)

    @property
    def _pet_return_seq(self) -> int:
        return self.pet_service.return_seq

    @_pet_return_seq.setter
    def _pet_return_seq(self, val: int) -> None:
        self.pet_service.return_seq = int(val)

    @property
    def _pet_last_return_anchor(self) -> Optional[Dict[str, Any]]:
        return self.pet_service.last_return_anchor

    @_pet_last_return_anchor.setter
    def _pet_last_return_anchor(self, val: Optional[Dict[str, Any]]) -> None:
        self.pet_service.last_return_anchor = val

    @property
    def _js_pet_frame_ready(self) -> bool:
        return self.pet_service.js_pet_frame_ready

    @_js_pet_frame_ready.setter
    def _js_pet_frame_ready(self, val: bool) -> None:
        self.pet_service.js_pet_frame_ready = bool(val)

    @property
    def _pet_enabled_at(self) -> float:
        return self.pet_service.enabled_at

    @_pet_enabled_at.setter
    def _pet_enabled_at(self, val: float) -> None:
        self.pet_service.enabled_at = float(val)

    @property
    def _pet_idle_sleepy(self) -> bool:
        return self.pet_service.idle_sleepy

    @_pet_idle_sleepy.setter
    def _pet_idle_sleepy(self, val: bool) -> None:
        self.pet_service.idle_sleepy = bool(val)

    @property
    def _pet_action_seq(self) -> int:
        return self.pet_service.action_seq

    @_pet_action_seq.setter
    def _pet_action_seq(self, val: int) -> None:
        self.pet_service.action_seq = int(val)

    @property
    def _pet_action_type(self) -> str:
        return self.pet_service.action_type

    @_pet_action_type.setter
    def _pet_action_type(self, val: str) -> None:
        self.pet_service.action_type = str(val)

    @property
    def _pet_action_wall_side(self) -> str:
        return self.pet_service.action_wall_side

    @_pet_action_wall_side.setter
    def _pet_action_wall_side(self, val: str) -> None:
        self.pet_service.action_wall_side = str(val)

    @property
    def _cached_monitor_rects(self) -> List[Rect]:
        return self.pet_service.cached_monitor_rects

    @_cached_monitor_rects.setter
    def _cached_monitor_rects(self, val: List[Rect]) -> None:
        self.pet_service.cached_monitor_rects = val

    @property
    def _cached_vrect(self) -> Rect:
        return self.pet_service.cached_vrect

    @_cached_vrect.setter
    def _cached_vrect(self, val: Rect) -> None:
        self.pet_service.cached_vrect = val

    @property
    def _on_pet_sync(self):
        return self.pet_service.on_pet_sync

    @_on_pet_sync.setter
    def _on_pet_sync(self, fn) -> None:
        self.pet_service.on_pet_sync = fn

    @property
    def _on_pet_raise(self):
        return self.pet_service.on_pet_raise

    @_on_pet_raise.setter
    def _on_pet_raise(self, fn) -> None:
        self.pet_service.on_pet_raise = fn

    @property
    def _on_pet_menu(self):
        return self.pet_service.on_pet_menu

    @_on_pet_menu.setter
    def _on_pet_menu(self, fn) -> None:
        self.pet_service.on_pet_menu = fn

    @property
    def _on_pet_region_select(self):
        return self.pet_service.on_pet_region_select

    @_on_pet_region_select.setter
    def _on_pet_region_select(self, fn) -> None:
        self.pet_service.on_pet_region_select = fn

    @property
    def _on_main_rect(self):
        return self.pet_service.on_main_rect

    @_on_main_rect.setter
    def _on_main_rect(self, fn) -> None:
        self.pet_service.on_main_rect = fn

    @property
    def _on_pet_png_frame(self):
        return self.pet_service.on_pet_png_frame

    @_on_pet_png_frame.setter
    def _on_pet_png_frame(self, fn) -> None:
        self.pet_service.on_pet_png_frame = fn

    @property
    def _on_pet_happy(self):
        return self.pet_service.on_pet_happy

    @_on_pet_happy.setter
    def _on_pet_happy(self, fn) -> None:
        self.pet_service.on_pet_happy = fn

    # --- Window callbacks & lifecycle ---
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
        """Blocks F1/F2/F3/F5/F6 from leaking into LDPlayer 9."""
        if self.engine.state not in (BotState.IDLE, BotState.STOPPED):
            return True
        if self.farm_engine.state not in (FarmState.STOPPED, FarmState.COMPLETED):
            return True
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
        return self.prefs.get_theme_accent_rgb()

    def get_initial_state(self) -> Dict[str, Any]:
        """Returns complete initial snapshot to hydrate the Obsidian Glass UI."""
        return {
            "ui_theme": self.prefs.ui_theme,
            "ui_logstyle": self.prefs.ui_logstyle,
            "farm_log_hidden": self.prefs.farm_log_hidden,
            "ui_mascots": self.prefs.ui_mascots,
            "ui_mascot_id": self.prefs.ui_mascot_id,
            "ui_mascot_tint": self.prefs.ui_mascot_tint,
            "ui_face_config": self.prefs.ui_face_config,
            "desktop_pet_enabled": self.pet_service.enabled,
            "desktop_pet_phase": self.pet_service.phase,
            "desktop_pet_window_active": self.pet_service.phase != "in_app",
            "desktop_pet_scale": self.pet_service.scale,
            "desktop_pet_mode": self.pet_service.mode,
            "desktop_pet_region": self.pet_service.region,
            "windows_startup": self.pet_service.windows_startup,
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
        return self.prefs.save_ui_prefs(
            theme=theme,
            logstyle=logstyle,
            farm_log_hidden=farm_log_hidden,
            mascots=mascots,
            mascot_id=mascot_id,
            mascot_tint=mascot_tint,
            face_config=face_config,
        )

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
        if self.pet_service.enabled and not self._force_exiting:
            self.minimize_to_tray()
            return
        self.exit_completely()

    def exit_completely(self) -> None:
        self._force_exiting = True
        self.shutdown()
        if self._on_close is not None:
            self._on_close()

    # --- Desktop Pet API delegation ---
    def _pet_body_px(self, dpi_scale: Optional[float] = None) -> int:
        return self.pet_service.body_px(dpi_scale)

    def _pet_wall_half(self, dpi_scale: Optional[float] = None) -> float:
        return self.pet_service.wall_half(dpi_scale)

    def _pet_window_px(self, dpi_scale: Optional[float] = None) -> int:
        return self.pet_service.window_px(dpi_scale)

    def is_any_bot_active(self) -> bool:
        fishing_active = self.engine.state not in (BotState.IDLE, BotState.STOPPED)
        farm_active = self.farm_engine.state not in (FarmState.STOPPED, FarmState.COMPLETED)
        return fishing_active or farm_active

    def get_pet_screen_rect(self) -> Optional[Rect]:
        return self.pet_service.get_screen_rect()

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
        return self.pet_service.get_state()

    def set_desktop_pet_live_scale(self, scale: float) -> Dict[str, Any]:
        return self.pet_service.set_live_scale(scale)

    def trigger_desktop_pet_action(self, action_type: str) -> Dict[str, Any]:
        return self.pet_service.trigger_action(action_type)

    def get_desktop_pet_render_state(self) -> Dict[str, Any]:
        return self.pet_service.get_render_state()

    def push_desktop_pet_frame(self, data_url: str, size_px: int = 220) -> Dict[str, Any]:
        return self.pet_service.push_frame(data_url, size_px)

    def set_desktop_pet(
        self,
        enabled: Optional[bool] = None,
        scale: Optional[float] = None,
        mode: Optional[str] = None,
        region: Optional[List[int]] = None,
        startup: Optional[bool] = None,
        anchor: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        return self.pet_service.set_desktop_pet(
            enabled=enabled,
            scale=scale,
            mode=mode,
            region=region,
            startup=startup,
            anchor=anchor,
        )

    def open_desktop_pet_region_selector(self) -> Dict[str, Any]:
        return self.pet_service.open_region_selector()

    def pet_drag_start(self, screen_x: int = 0, screen_y: int = 0) -> None:
        self.pet_service.drag_start(screen_x, screen_y)

    def pet_drag_move(self, screen_x: int = 0, screen_y: int = 0) -> None:
        self.pet_service.drag_move(screen_x, screen_y)

    def pet_drag_end(self, throw_vx: float = 0.0, throw_vy: float = 0.0) -> None:
        self.pet_service.drag_end(throw_vx, throw_vy)

    def show_pet_context_menu(self, screen_x: int = 0, screen_y: int = 0) -> None:
        self.pet_service.show_context_menu(screen_x, screen_y)

    def shutdown(self) -> None:
        """Stops background engines, timers, and global hotkeys cleanly."""
        self._stop_event.set()
        set_high_res_timer(False)
        for comp_name, fn in (
            ("BotEngine", self.engine.stop),
            ("FarmEngine", self.farm_engine.stop),
            ("HotkeyManager", self.hotkey_mgr.unregister_all),
            ("AuditLogger", self.audit_logger.shutdown),
        ):
            try:
                fn()
            except Exception as exc:
                self.error_reporter.report("ERR_UNKNOWN", comp_name, "shutdown", exc=exc)

    # --- Fishing API ---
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
        self.config.setdefault("fishing", {})["control_mode"] = new_mode
        self.prefs.persist()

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
            self.config.setdefault("fishing", {})["character_locked"] = False
            self.prefs.persist()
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

        fishing_sec = self.config.setdefault("fishing", {})
        fishing_sec["selected_character"] = filename
        fishing_sec["character_locked"] = True
        tpl_sec = self.config.setdefault("templates", {})
        tpl_sec["b2_ten_nhan_vat"] = tpl_path
        tpl_sec["b2_vat_neo"] = tpl_path
        self.prefs.persist()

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
        except Exception as exc:
            err = self.error_reporter.report("ERR_VISION_CAPTURE", "BotAppController", "prepare_capture", exc=exc)
            return {"ok": False, "message": err.format_ui()}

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
        except Exception as exc:
            err = self.error_reporter.report("ERR_VISION_CAPTURE", "BotAppController", "test_bot_vision", exc=exc)
            self.on_engine_log(f"❌ {err.format_ui()}")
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
        return {"ok": copy_text_to_clipboard_win32(text or "")}

    def open_logs_folder(self, opener: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
        """Opens the persistent audit logs directory in Windows Explorer."""
        try:
            os.makedirs(self.audit_logger.logs_dir, exist_ok=True)
            if opener is not None:
                opener(self.audit_logger.logs_dir)
            else:
                os.startfile(self.audit_logger.logs_dir)
            return {"ok": True, "path": self.audit_logger.logs_dir}
        except Exception as exc:
            err = self.error_reporter.report("ERR_UNKNOWN", "BotAppController", "open_logs_folder", exc=exc)
            return {"ok": False, "message": err.format_ui()}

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
        base_dir = get_base_dir()
        try:
            if getattr(sys, "frozen", False):
                cmd = [sys.executable, "--relaunch"]
            else:
                gui_exe = resolve_gui_python_executable(sys.executable)
                cmd = [gui_exe, os.path.join(base_dir, "app_gui.py"), "--relaunch"]
            subprocess.Popen(cmd, cwd=base_dir)
        except Exception as exc:
            self.error_reporter.report("ERR_UPDATER_NET", "BotAppController", "relaunch", exc=exc)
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
        return LogFormatter.format_fishing_simple(msg, self.fish_count)

    def on_engine_log(self, msg: str) -> None:
        debug_tag = LogFormatter.classify_fishing_debug_tag(msg)

        if self.pet_service.enabled and any(k in msg for k in ("TÚI ĐỒ ĐÃ ĐẦY", "Cần câu bị hỏng", "KẸT >30s")):
            self.trigger_desktop_pet_action("startle")

        parsed = self._format_simple_log(msg)
        sim_text, sim_tag = parsed if parsed is not None else (None, None)
        ticker = LogFormatter.build_ticker(sim_text, self.fish_count)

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
        if self.pet_service.enabled:
            self.trigger_desktop_pet_action("elemental_cast" if self.fish_count % 5 == 0 else "celebrate")

    def on_engine_mode_changed(self, new_mode: str) -> None:
        self.control_mode = new_mode
        self.event_queue.put({"type": "mode_changed", "mode": new_mode})

    def on_engine_elevation_needed(self) -> None:
        self.event_queue.put({"type": "uac_prompt"})

    def on_farm_log(self, msg: str) -> None:
        tag = LogFormatter.classify_farm_tag(msg)
        if tag == "HARVEST" and ("Đang thu" in msg or "Đã bấm" in msg):
            self.farm_harvest_count += 1
        elif tag == "BAG_FULL" and self.pet_service.enabled:
            self.trigger_desktop_pet_action("startle")
        elif tag == "SELL" and "BÁN THÀNH CÔNG" in msg:
            self.farm_sell_count += 1
            if self.pet_service.enabled:
                self.trigger_desktop_pet_action("celebrate")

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