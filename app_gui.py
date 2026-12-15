"""
PyWebView Desktop Shell & Process Entrypoint for Auto Fishing Pro.
Business logic lives in `core/app/`; this module only hosts native windows and the 60Hz pet loop.
"""
from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple

_WV2_BG_FLAGS = (
    "--disable-features=CalculateNativeWinOcclusion "
    "--disable-background-timer-throttling "
    "--disable-renderer-backgrounding "
    "--disable-backgrounding-occluded-windows"
)
_cur_wv2 = os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "").strip()
if "--disable-background-timer-throttling" not in _cur_wv2:
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"{_cur_wv2} {_WV2_BG_FLAGS}".strip()

for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

from core.app.controller import EXPANDED_SIZE, MINI_SIZE, BotAppController, get_available_characters
from core.app.log_formatter import copy_text_to_clipboard_win32 as _copy_text_to_clipboard_win32
from core.app.prefs_service import (
    VALID_FACE_SLOT_IDS,
    VALID_PET_MODES,
    VALID_UI_LOGSTYLES,
    VALID_UI_MASCOTS,
    VALID_UI_THEMES,
    discover_ui_mascots as _discover_ui_mascots,
    discover_ui_themes as _discover_ui_themes,
    load_config,
    sanitize_face_config as _sanitize_face_config,
    save_config,
)
from core.desktop_pet_avoid import eval_app_edge_relation, step_pet_physics
from core.geometry import Rect
from core.platform.path_utils import get_base_dir
from core.platform.single_instance import SingleInstanceGuard
from core.platform.startup_win32 import sync_windows_startup_command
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

BASE_DIR = get_base_dir()
os.chdir(BASE_DIR)

PET_MENU_SIZE: Tuple[int, int] = (256, 360)
TRAY_MENU_SIZE: Tuple[int, int] = (256, 158)


def get_app_icon_path() -> str:
    """Returns absolute path to assets/app_icon.ico across dev, onedir, and onefile builds."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = os.path.join(meipass, "assets", "app_icon.ico")
        if os.path.isfile(bundled):
            return bundled
    return os.path.join(BASE_DIR, "assets", "app_icon.ico")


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
            cached_monitor_rects = [Rect(*r) for r in get_all_monitor_rects(work_area=True)]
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