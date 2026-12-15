"""Desktop Pet physics state, multi-monitor DPI scaling, gesture tracking, and offscreen PNG bridge."""
from __future__ import annotations

import base64
import math
import random
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from core.app.prefs_service import VALID_PET_MODES, PrefsService
from core.contracts.interfaces import IErrorReporter
from core.desktop_pet_avoid import (
    WALL_STUN_DURS,
    PetPhysicsState,
    clamp_pet_to_monitors,
    eval_app_edge_relation,
    next_wall_stun_style,
)
from core.geometry import Rect
from core.platform.startup_win32 import is_windows_startup_enabled, set_windows_startup
from ui.window_win32 import (
    get_all_monitor_rects,
    get_cursor_pos,
    get_dpi_scale_at_point,
    get_monitor_rect_at_point,
    get_primary_screen_wh,
    get_virtual_screen_rect,
)


class DesktopPetService:
    """Encapsulates Desktop Pet lifecycle, 60Hz state transitions, drag/throw physics, and PNG frames."""

    def __init__(
        self,
        prefs: PrefsService,
        on_event: Callable[[Dict[str, Any]], None],
        is_in_tray_provider: Callable[[], bool],
        error_reporter: Optional[IErrorReporter] = None,
    ) -> None:
        self._prefs = prefs
        self._on_event = on_event
        self._is_in_tray = is_in_tray_provider
        self._errors = error_reporter

        ui_cfg = prefs.config.get("ui", {}) if isinstance(prefs.config.get("ui"), dict) else {}
        self.enabled: bool = bool(ui_cfg.get("desktop_pet_enabled", False))
        self.scale: float = max(0.6, min(2.0, float(ui_cfg.get("desktop_pet_scale", 1.0))))
        pet_mode = str(ui_cfg.get("desktop_pet_mode", "free"))
        self.mode: str = pet_mode if pet_mode in VALID_PET_MODES else "free"
        raw_reg = ui_cfg.get("desktop_pet_region")
        self.region: Optional[List[int]] = (
            [int(raw_reg[0]), int(raw_reg[1]), max(80, int(raw_reg[2])), max(80, int(raw_reg[3]))]
            if isinstance(raw_reg, (list, tuple)) and len(raw_reg) == 4
            else None
        )
        self.windows_startup: bool = is_windows_startup_enabled()

        sw0, sh0 = get_primary_screen_wh()
        init_reg = Rect(*self.region) if self.region is not None else None
        self.phase: str = "outside" if self.enabled else "in_app"
        self.last_bonk_at: float = 0.0
        self.app_edge_signed: float = 999.0 if self.enabled else -60.0
        self.return_seq: int = 0
        self.last_return_anchor: Optional[Dict[str, Any]] = None
        self.pet_dpi: float = get_dpi_scale_at_point(int(sw0 * 0.5), int(sh0 * 0.5))
        self.app_dpi: float = self.pet_dpi

        self.phys = PetPhysicsState(
            x=float(sw0 * 0.78),
            y=float(sh0 * 0.25),
            tx=float(sw0 * 0.60),
            ty=float(sh0 * 0.30),
            mode=self.mode,
            flight_region=init_reg,
            phase=self.phase,
        )
        self.drag_anchor: Tuple[int, int, float, float] = (0, 0, 0.0, 0.0)
        self.spin_meter: float = 0.0
        self.spin_prev_pt: Optional[Tuple[int, int]] = None
        self.spin_prev_t: float = 0.0
        self.spin_prev_ang: Optional[float] = None
        self.spin_cooldown_until: float = 0.0
        self.spin_bag: List[str] = []
        self.last_spin_type: str = ""
        self.wall_slam_cooldown_until: float = 0.0
        self.last_slam: Optional[Tuple[float, str, str]] = None
        self.action_wall_side: str = ""
        self.cached_monitor_rects: List[Rect] = [Rect(*r) for r in get_all_monitor_rects(work_area=True)]
        self.cached_vrect: Rect = Rect(*get_virtual_screen_rect())
        self.lock = threading.RLock()

        # Window / host hooks bound by AutoFishingApp
        self.on_pet_sync: Optional[Callable[[bool], None]] = None
        self.on_pet_raise: Optional[Callable[[], None]] = None
        self.on_pet_arrived: Optional[Callable[[float, float, int, float, float], None]] = None
        self.on_pet_menu: Optional[Callable[[int, int, str], None]] = None
        self.on_pet_region_select: Optional[Callable[[], None]] = None
        self.on_main_rect: Optional[Callable[[], Optional[Tuple[int, int, int, int]]]] = None
        self.on_pet_png_frame: Optional[Callable[..., None]] = None
        self.on_pet_happy: Optional[Callable[[], float]] = None

        self.last_canvas_frame_at: float = 0.0
        self.js_pet_frame_ready: bool = False
        self.enabled_at: float = time.perf_counter() if self.enabled else 0.0
        self.idle_sleepy: bool = False
        self.action_seq: int = 0
        self.action_type: str = ""

    def body_px(self, dpi_scale: Optional[float] = None) -> int:
        """HUD/Head-ROI safety avoidance box scaled for any monitor DPI (HD..8K)."""
        dpi = max(0.75, float(dpi_scale if dpi_scale is not None else self.pet_dpi))
        return max(64, min(900, int(round(135.0 * self.scale * dpi))))

    def wall_half(self, dpi_scale: Optional[float] = None) -> float:
        """Actual visible pet body radius for flush monitor-bezel clamping & wall impact."""
        dpi = max(0.75, float(dpi_scale if dpi_scale is not None else self.pet_dpi))
        return max(16.0, min(180.0, 22.0 * self.scale * dpi))

    def window_px(self, dpi_scale: Optional[float] = None) -> int:
        """Fallback GDI+ bitmap size scaled for any monitor DPI."""
        dpi = max(0.75, float(dpi_scale if dpi_scale is not None else self.pet_dpi))
        return max(88, min(1080, int(round(160.0 * self.scale * dpi))))

    def get_screen_rect(self) -> Optional[Rect]:
        if self.phase == "in_app":
            return None
        with self.lock:
            sz = self.body_px()
            half = sz // 2
            return Rect(int(round(self.phys.x - half)), int(round(self.phys.y - half)), sz, sz)

    def get_state(self) -> Dict[str, Any]:
        return {
            "desktop_pet_enabled": self.enabled,
            "desktop_pet_phase": self.phase,
            "desktop_pet_window_active": self.phase != "in_app",
            "desktop_pet_scale": self.scale,
            "desktop_pet_mode": self.mode,
            "desktop_pet_region": self.region,
            "windows_startup": self.windows_startup,
            "return_anchor": self.last_return_anchor if self.phase == "in_app" else None,
        }

    def set_live_scale(self, scale: float) -> Dict[str, Any]:
        """Updates pet scale in RAM only during slider drag (zero disk I/O, zero HWND jitter)."""
        if isinstance(scale, (int, float)):
            self.scale = max(0.6, min(2.0, float(scale)))
        return {"ok": True, "desktop_pet_scale": self.scale}

    def trigger_action(self, action_type: str) -> Dict[str, Any]:
        """Triggers an expressive animation on the Desktop Pet."""
        if not action_type:
            return {"ok": False}
        with self.lock:
            self.action_type = str(action_type)
            self.action_seq += 1
        return {"ok": True, "action_seq": self.action_seq}

    def get_render_state(self) -> Dict[str, Any]:
        """Provides 60Hz physics, sub-pixel remainder, bonk & action snapshot for JS Offscreen Canvas 2D."""
        happy = float(self.on_pet_happy()) if callable(self.on_pet_happy) else 0.0
        with self.lock:
            phys = self.phys
            act_seq = self.action_seq
            act_type = self.action_type
        return {
            "scale": self.scale,
            "yaw": int(phys.yaw),
            "vx": float(phys.vx),
            "vy": float(phys.vy),
            "sub_x": float(phys.x - round(phys.x)),
            "sub_y": float(phys.y - round(phys.y)),
            "dragging": bool(phys.dragging),
            "is_escaping": bool(phys.is_escaping),
            "is_idle_sleepy": bool(self.idle_sleepy or phys.perching),
            "happy": happy,
            "action_seq": act_seq,
            "action_type": act_type,
            "bounce_seq": int(phys.bounce_seq),
            "bonk_timer": float(phys.bonk_timer),
            "bonk_dir": int(phys.bonk_dir),
            "wall_stun_type": str(phys.wall_stun_type),
            "wall_hit_side": str(phys.wall_hit_side or self.action_wall_side),
            "drag_wall_side": str(phys.wall_hit_side if phys.dragging else ""),
            "wall_stun_timer": float(phys.wall_stun_timer),
            "spin_dizzy_timer": float(phys.spin_dizzy_timer),
            "phase": str(phys.phase),
            "app_edge_signed": float(self.app_edge_signed),
            "pet_dpi": float(self.pet_dpi),
            "app_dpi": float(self.app_dpi),
        }

    def push_frame(self, data_url: str, size_px: int = 220) -> Dict[str, Any]:
        """Receives a transparent PNG frame from JS Canvas 2D and blits it onto the Layered Window."""
        if self.phase == "in_app" or not isinstance(data_url, str) or not data_url:
            return {"ok": False}
        try:
            b64_part = data_url.split(",", 1)[1] if "," in data_url else data_url
            png_bytes = base64.b64decode(b64_part)
            if not png_bytes:
                return {"ok": False}
            sz = max(64, int(size_px or 220))
            first_frame = not self.js_pet_frame_ready
            self.js_pet_frame_ready = True
            self.last_canvas_frame_at = time.perf_counter()
            if callable(self.on_pet_png_frame):
                with self.lock:
                    cx, cy = float(self.phys.x), float(self.phys.y)
                self.on_pet_png_frame(png_bytes, sz, center_x=cx, center_y=cy, force_pos=first_frame)
            return {"ok": True}
        except Exception as exc:
            if self._errors is not None:
                self._errors.report("ERR_PET_RENDER", "DesktopPetService", "push_frame", exc=exc)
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
            self.enabled = enabled
        if isinstance(scale, (int, float)):
            self.scale = max(0.6, min(2.0, float(scale)))
        if mode in VALID_PET_MODES:
            self.mode = str(mode)
        if isinstance(region, (list, tuple)) and len(region) == 4:
            self.region = [
                int(region[0]),
                int(region[1]),
                max(80, int(region[2])),
                max(80, int(region[3])),
            ]
        if isinstance(startup, bool):
            if set_windows_startup(startup):
                self.windows_startup = startup
            elif self._errors is not None:
                self._errors.report("ERR_STARTUP_REG", "DesktopPetService", "set_windows_startup")

        raw_main = self.on_main_rect() if callable(self.on_main_rect) else None
        main_rect = (
            raw_main
            if (raw_main is not None and not self._is_in_tray() and raw_main[2] >= 200 and raw_main[3] >= 120)
            else None
        )
        all_monitors = get_all_monitor_rects(work_area=False)
        app_dpi = (
            get_dpi_scale_at_point(main_rect[0] + main_rect[2] // 2, main_rect[1] + main_rect[3] // 2)
            if main_rect is not None
            else self.pet_dpi
        )
        self.app_dpi = app_dpi
        trigger_bonk = False

        with self.lock:
            reg_obj = Rect(*self.region) if self.region is not None else None
            eff_mode = self.mode
            if eff_mode == "region" and reg_obj is None:
                eff_mode = "free"
                self.mode = "free"

            prev_phase = self.phase
            was_window_active = prev_phase != "in_app"

            cur_x, cur_y = self.phys.x, self.phys.y
            cur_tx, cur_ty = self.phys.tx, self.phys.ty
            cur_vx, cur_vy = self.phys.vx, self.phys.vy
            cur_yaw = self.phys.yaw
            new_phase = prev_phase
            bonk_timer = self.phys.bonk_timer
            bonk_dir = self.phys.bonk_dir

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
                    ty_out = max(
                        mon_y + 90.0 * app_dpi,
                        min(float(mon_y + mon_h) - 110.0 * app_dpi, py - 18.0 * app_dpi),
                    )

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
                        tx_out = min(
                            float(mon_x + mon_w) - 95.0 * app_dpi,
                            max(float(mon_x) + 95.0 * app_dpi, out_right),
                        )
                    return (tx_out, ty_out)
                mon_x, mon_y, mon_w, mon_h = get_monitor_rect_at_point(int(px), int(py), work_area=True)
                return (
                    min(float(mon_x + mon_w) - 110.0 * app_dpi, max(float(mon_x) + 110.0 * app_dpi, px + 180.0 * app_dpi)),
                    max(float(mon_y) + 90.0 * app_dpi, min(float(mon_y + mon_h) - 110.0 * app_dpi, py)),
                )

            if isinstance(enabled, bool):
                if enabled:
                    if prev_phase == "in_app":
                        init_vx, init_vy = 0.0, 0.0
                        self.pet_dpi = app_dpi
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
                        self.js_pet_frame_ready = False
                        self.enabled_at = time.perf_counter()
                    else:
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
                            self.js_pet_frame_ready = False
                        else:
                            mx, my, mw, mh = main_rect
                            cur_tx = mx + mw * 0.5
                            cur_ty = my + mh * 0.52
                            new_phase = "returning"

                            min_in, out_d, nx, ny = eval_app_edge_relation(cur_x, cur_y, main_rect)
                            now_t = time.perf_counter()
                            near_app_edge = min_in <= 65.0 * app_dpi and out_d <= 95.0 * app_dpi
                            if (
                                prev_phase == "exiting"
                                and near_app_edge
                                and (now_t - self.last_bonk_at) >= 1.35
                            ):
                                self.last_bonk_at = now_t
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

            self.phase = new_phase
            now_window_active = new_phase != "in_app"
            if now_window_active:
                self.last_return_anchor = None
            if main_rect is not None:
                min_in_s, out_d_s, _, _ = eval_app_edge_relation(cur_x, cur_y, main_rect)
                self.app_edge_signed = out_d_s if out_d_s > 0.0 else -min_in_s
            else:
                self.app_edge_signed = 999.0

            self.phys = PetPhysicsState(
                x=cur_x,
                y=cur_y,
                tx=cur_tx,
                ty=cur_ty,
                vx=cur_vx,
                vy=cur_vy,
                yaw=cur_yaw,
                mode=eff_mode,
                flight_region=reg_obj,
                dragging=self.phys.dragging,
                is_escaping=False,
                fsm_timer=self.phys.fsm_timer,
                hover_timer=0.0 if new_phase in ("exiting", "returning") else self.phys.hover_timer,
                arc_sign=self.phys.arc_sign,
                perching=False,
                perch_timer=0.0,
                bounce_seq=self.phys.bounce_seq,
                phase=new_phase,
                bonk_timer=bonk_timer,
                bonk_dir=bonk_dir,
            )

        if trigger_bonk:
            self.trigger_action("bonk_dizzy")

        ui_sec = self._prefs.config.setdefault("ui", {})
        if not isinstance(ui_sec, dict):
            ui_sec = {}
            self._prefs.config["ui"] = ui_sec
        ui_sec["desktop_pet_enabled"] = self.enabled
        ui_sec["desktop_pet_scale"] = round(self.scale, 2)
        ui_sec["desktop_pet_mode"] = self.mode
        ui_sec["desktop_pet_region"] = self.region
        self._prefs.persist()

        if callable(self.on_pet_sync) and (now_window_active != was_window_active):
            self.on_pet_sync(now_window_active)
        elif now_window_active and new_phase in ("exiting", "returning") and callable(self.on_pet_raise):
            self.on_pet_raise()

        payload = self.get_state()
        self._on_event({"type": "desktop_pet_changed", **payload})
        return {"ok": True, **payload}

    def open_region_selector(self) -> Dict[str, Any]:
        if callable(self.on_pet_region_select):
            self.on_pet_region_select()
            return {"ok": True}
        return {"ok": False}

    def _next_spin_style(self) -> str:
        if not self.spin_bag:
            self.spin_bag = ["spin_wave", "spin_orbit", "spin_soul"]
            random.shuffle(self.spin_bag)
            if len(self.spin_bag) > 1 and self.spin_bag[-1] == self.last_spin_type:
                self.spin_bag[0], self.spin_bag[-1] = self.spin_bag[-1], self.spin_bag[0]
        self.last_spin_type = self.spin_bag.pop()
        return self.last_spin_type

    def drag_start(self, _screen_x: int = 0, _screen_y: int = 0) -> None:
        cx, cy = get_cursor_pos()
        now_t = time.perf_counter()
        mons = [Rect(*r) for r in get_all_monitor_rects(work_area=True)]
        vrect = Rect(*get_virtual_screen_rect())
        with self.lock:
            self.cached_monitor_rects = mons
            self.cached_vrect = vrect
            self.drag_anchor = (cx, cy, self.phys.x, self.phys.y)
            self.spin_meter = 0.0
            self.spin_prev_pt = (cx, cy)
            self.spin_prev_t = now_t
            self.spin_prev_ang = None
            self.last_slam = None
            self.phys = PetPhysicsState(
                x=self.phys.x,
                y=self.phys.y,
                tx=self.phys.x,
                ty=self.phys.y,
                yaw=self.phys.yaw,
                mode=self.phys.mode,
                flight_region=self.phys.flight_region,
                dragging=True,
                is_escaping=False,
                bounce_seq=self.phys.bounce_seq,
                phase=self.phys.phase,
            )

    def drag_move(self, _screen_x: int = 0, _screen_y: int = 0) -> None:
        cx, cy = get_cursor_pos()
        now_t = time.perf_counter()
        trigger_act = ""
        with self.lock:
            ax, ay, px0, py0 = self.drag_anchor
            raw_nx = px0 + (cx - ax)
            raw_ny = py0 + (cy - ay)

            dpi = max(0.75, float(self.pet_dpi))
            w_half = self.wall_half(dpi)
            use_reg = self.phys.mode == "region" and self.phys.flight_region is not None
            clamp_mons: Sequence[Rect] = () if use_reg else self.cached_monitor_rects
            clamp_fallback = (
                self.phys.flight_region if use_reg and self.phys.flight_region is not None else self.cached_vrect
            )
            nx, ny, slam_side = clamp_pet_to_monitors(raw_nx, raw_ny, w_half, clamp_mons, clamp_fallback)
            if slam_side:
                self.drag_anchor = (cx, cy, nx, ny)

            dx_m = nx - self.phys.x
            new_yaw = 1 if dx_m > 2.0 else (-1 if dx_m < -2.0 else self.phys.yaw)

            dt_s = 0.016
            spd = 0.0
            sdx = 0.0
            sdy = 0.0
            if self.spin_prev_pt is not None:
                dt_s = max(0.004, min(0.20, now_t - self.spin_prev_t))
                self.spin_prev_t = now_t
                self.spin_meter = max(0.0, self.spin_meter - dt_s * 26.0)
                sdx = (cx - self.spin_prev_pt[0]) / dpi
                sdy = (cy - self.spin_prev_pt[1]) / dpi
                self.spin_prev_pt = (cx, cy)
                ds = math.hypot(sdx, sdy)
                if ds >= 3.0:
                    spd = ds / dt_s
                    if spd > 520.0:
                        self.spin_meter += min(18.0, (spd - 520.0) * 0.014)
                    ang = math.atan2(sdy, sdx)
                    if self.spin_prev_ang is not None:
                        d_ang = ang - self.spin_prev_ang
                        while d_ang > math.pi:
                            d_ang -= math.pi * 2.0
                        while d_ang < -math.pi:
                            d_ang += math.pi * 2.0
                        if abs(d_ang) > 0.22 and spd > 230.0:
                            self.spin_meter += min(22.0, abs(d_ang) * 14.5)
                    self.spin_prev_ang = ang
            else:
                self.spin_prev_pt = (cx, cy)
                self.spin_prev_t = now_t

            moving_into_wall = (
                (slam_side == "left" and sdx < -1.5)
                or (slam_side == "right" and sdx > 1.5)
                or (slam_side == "top" and sdy < -1.5)
                or (slam_side == "bottom" and sdy > 1.5)
            )
            spin_rem = max(0.0, self.phys.spin_dizzy_timer - dt_s)
            if slam_side and moving_into_wall and spd >= 260.0 and now_t >= self.wall_slam_cooldown_until:
                w_style = next_wall_stun_style()
                self.wall_slam_cooldown_until = now_t + 1.85
                self.last_slam = (now_t, slam_side, w_style)
                self.action_wall_side = slam_side
                self.spin_meter = 0.0
                spin_rem = 0.0
                trigger_act = w_style
            elif self.spin_meter >= 100.0 and now_t >= self.spin_cooldown_until:
                self.spin_meter = 0.0
                self.spin_cooldown_until = now_t + 2.6
                trigger_act = self._next_spin_style()
                spin_rem = 2.40

            self.phys = PetPhysicsState(
                x=nx,
                y=ny,
                tx=nx,
                ty=ny,
                yaw=new_yaw,
                mode=self.phys.mode,
                flight_region=self.phys.flight_region,
                dragging=True,
                is_escaping=False,
                bounce_seq=self.phys.bounce_seq,
                phase=self.phys.phase,
                wall_hit_side=slam_side,
                spin_dizzy_timer=spin_rem,
            )

        if trigger_act:
            self.trigger_action(trigger_act)

    def drag_end(self, throw_vx: float = 0.0, throw_vy: float = 0.0) -> None:
        now_t = time.perf_counter()
        dpi = max(1.0, float(self.pet_dpi))
        max_throw = 2200.0 * dpi
        tvx = max(-max_throw, min(max_throw, float(throw_vx or 0.0)))
        tvy = max(-max_throw, min(max_throw, float(throw_vy or 0.0)))
        with self.lock:
            self.spin_prev_pt = None
            self.spin_prev_ang = None

            w_timer = 0.0
            w_type = ""
            w_side = ""
            w_stage = 0
            spin_rem = self.phys.spin_dizzy_timer

            if self.last_slam is not None and (now_t - self.last_slam[0]) <= 0.85:
                slam_t, w_side, w_type = self.last_slam
                elapsed = max(0.0, now_t - slam_t)
                w_timer = max(0.6, WALL_STUN_DURS.get(w_type, 2.2) - elapsed)
                spin_rem = 0.0
                if w_type == "wall_splat":
                    tvx, tvy = 0.0, 0.0
                elif w_type == "wall_bump":
                    tvx = (280.0 * dpi) if w_side == "left" else ((-280.0 * dpi) if w_side == "right" else 0.0)
                    tvy = (
                        (220.0 * dpi)
                        if w_side == "top"
                        else ((-240.0 * dpi) if w_side == "bottom" else -95.0 * dpi)
                    )
                elif w_type == "wall_pinball":
                    tvx = (
                        (380.0 * dpi)
                        if w_side == "left"
                        else ((-380.0 * dpi) if w_side == "right" else tvx * 0.4)
                    )
                    tvy = (
                        (320.0 * dpi)
                        if w_side == "top"
                        else ((-340.0 * dpi) if w_side == "bottom" else -110.0 * dpi)
                    )
                    w_stage = 1
            elif spin_rem > 0.0:
                soft_v = 135.0 * dpi
                tvx = max(-soft_v, min(soft_v, tvx * 0.25))
                tvy = max(-soft_v, min(soft_v, tvy * 0.25))

            self.last_slam = None
            self.phys = PetPhysicsState(
                x=self.phys.x,
                y=self.phys.y,
                tx=self.phys.x,
                ty=self.phys.y,
                vx=tvx,
                vy=tvy,
                yaw=1 if tvx > 25.0 else (-1 if tvx < -25.0 else self.phys.yaw),
                mode=self.phys.mode,
                flight_region=self.phys.flight_region,
                dragging=False,
                is_escaping=False,
                bounce_seq=self.phys.bounce_seq,
                phase=self.phys.phase,
                wall_stun_timer=w_timer,
                wall_stun_type=w_type,
                wall_hit_side=w_side,
                wall_bounce_stage=w_stage,
                spin_dizzy_timer=spin_rem,
            )

    def show_context_menu(self, _screen_x: int = 0, _screen_y: int = 0) -> None:
        cx, cy = get_cursor_pos()
        if callable(self.on_pet_menu):
            self.on_pet_menu(cx, cy, self.mode)