"""
Modular Finite State Machine orchestrator for Fishing automation.
Delegates individual stage execution to `core.fishing.states` and CV checks to `FishingVisionHelper`.
"""
from __future__ import annotations

import os
import sys
import threading
import time
from datetime import datetime
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from core.bite_detector import BiteDetector
from core.bite_policy import TriggerPolicy
from core.cast_button_guard import CastButtonGuard
from core.detector import MatchResult, TemplateMatcher
from core.diagnostics import StageTwoRecorder
from core.fishing.models import BotState, LoopTimingConfig
from core.fishing.states import (
    CastStateHandler,
    IFishingStateHandler,
    ReelKeepStateHandler,
    RepairStateHandler,
    WaitBiteStateHandler,
)
from core.fishing.vision_helpers import FishingVisionHelper
from core.geometry import Rect
from core.input_sim import InputSimulator, is_process_elevated, is_window_elevated
from core.missed_catch_logger import MissedCatchLogger
from core.outcome_recorder import attach_outcome_recorder
from core.plate_locator import PlateLocator, PlateTracker
from core.progress_watchdog import ProgressWatchdog
from core.region_scan import RegionScanner, ScanHit, ScanTarget
from core.scale_aware import BiteTemplateBank
from core.screen_capture import (
    ScreenCapturer,
    find_emulator_render_rect,
    find_emulator_window_and_rect,
    has_pc_play_together_window,
)
from core.static_veto import StaticVeto


def _resolve_shim_attr(name: str, default_fn: Any) -> Any:
    """Allows tests monkeypatching root `bot_engine.<fn>` to intercept seamlessly."""
    shim = sys.modules.get("bot_engine")
    if shim is not None and hasattr(shim, name):
        return getattr(shim, name)
    return default_fn


class BotEngine:
    """
    Finite State Machine orchestrator managing the vision-based fishing loop.
    """

    def __init__(
        self,
        config: Dict[str, Any],
        on_log: Optional[Callable[[str], None]] = None,
        on_state_change: Optional[Callable[[BotState], None]] = None,
        on_fish_caught: Optional[Callable[[], None]] = None,
        on_mode_change: Optional[Callable[[str], None]] = None,
        on_elevation_needed: Optional[Callable[[], None]] = None,
    ):
        self.config = config
        self.state = BotState.IDLE
        self.on_log = on_log
        self.on_state_change = on_state_change
        self.on_fish_caught = on_fish_caught
        self.on_mode_change = on_mode_change
        self.on_elevation_needed = on_elevation_needed

        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()

        fishing_cfg = config.get("fishing", {})
        self.control_mode: str = str(fishing_cfg.get("control_mode", "pc_keyboard"))
        self.emulator_mode: bool = self.control_mode == "emulator_click"

        self.capturer = ScreenCapturer(emulator_mode=self.emulator_mode)
        self.matcher = TemplateMatcher()
        self.input_sim = InputSimulator(emulator_mode=self.emulator_mode)
        self.stats: Dict[str, int] = {
            "bite_seen": 0,
            "caught": 0,
            "missed_after_click": 0,
            "lost_before_bite": 0,
            "static_vetoed": 0,
            "shape_vetoed": 0,
            "caught_det_agreed": 0,
            "caught_det_missed": 0,
            "miss_det_agreed": 0,
            "miss_det_rejected": 0,
        }
        self.audit_logger: Optional[Any] = None
        self.recorder = StageTwoRecorder()

        name_tpl = config.get("templates", {}).get("b2_ten_nhan_vat", "assets/B2_DangCau/vat_neo_ten")
        name_thresh = config.get("thresholds", {}).get("b2_ten_nhan_vat", 0.60)
        selected_char = str(fishing_cfg.get("selected_character", ""))
        if selected_char == "__AUTO__" or str(name_tpl).strip().upper() in ("AUTO", "__AUTO__"):
            self.plate_locator = PlateLocator("AUTO", min_score=min(name_thresh, 0.55), emulator_mode=self.emulator_mode)
        else:
            self.plate_locator = PlateLocator(name_tpl, min_score=name_thresh, emulator_mode=self.emulator_mode)
        self.plate_tracker = PlateTracker(
            self.plate_locator, center_x=None, center_corridor=150.0, min_score=min(name_thresh, 0.58)
        )
        self.name_locator = self.plate_locator

        b2_cham_than_dir = config.get("templates", {}).get("b2_cham_than", "assets/B2_DangCau/dau_cham_than")
        self.bite_bank = BiteTemplateBank(b2_cham_than_dir, reference_scale=1.0)
        self.static_veto = StaticVeto()

        bd_cfg = config.get("bite_detector", {})
        self.bite_detector = BiteDetector(
            diff_thresh=bd_cfg.get("diff_thresh", 20),
            min_contrast=bd_cfg.get("min_contrast", 18.0),
        )
        self.bite_policy = TriggerPolicy(bd_cfg.get("mode", "shadow"), bd_cfg.get("confirm_window_s", 0.6))
        self._reel_det_agreed = False

        tpls = config.get("templates", {})
        ths = config.get("thresholds", {})
        reel_tpl = tpls.get("b2_giat_can", "assets/B2_DangCau")
        if os.path.isfile(reel_tpl) and "B2_DangCau" in reel_tpl:
            reel_tpl = os.path.dirname(reel_tpl)
        self.scanner = RegionScanner(
            [
                ScanTarget("bag_toast", tpls.get("b5_tui_day_toast", "assets/B5_TuiDay/toast_tui_day.png"), (0.25, 0.15, 0.75, 0.45), ths.get("b5_tui_day", 0.75)),
                ScanTarget("bag_speech", tpls.get("b5_tui_day_speech", "assets/B5_TuiDay/speech_tui_day.png"), (0.15, 0.15, 0.85, 0.85), ths.get("b5_tui_day", 0.72)),
                ScanTarget("repair_title", tpls.get("b4_sua_can_title", "assets/B4_SuaCan/title"), (0.15, 0.05, 0.85, 0.85), ths.get("b4_sua_can", 0.70)),
                ScanTarget("repair_btn", tpls.get("b4_sua_can_btn", "assets/B4_SuaCan/button"), (0.20, 0.40, 0.80, 0.90), ths.get("b4_sua_can", 0.70)),
                ScanTarget("done_title", tpls.get("b4_hoan_thanh_title", "assets/B4_SuaCan/title_hoan_thanh"), (0.15, 0.05, 0.85, 0.85), ths.get("b4_sua_can", 0.70)),
                ScanTarget("ok", tpls.get("b4_ok_btn", "assets/B4_SuaCan/btn_ok"), (0.20, 0.40, 0.80, 0.90), ths.get("b4_btn_ok", 0.70)),
                ScanTarget("keep", tpls.get("b3_bao_quan", "assets/B3_BaoQuan"), (0.65, 0.65, 0.95, 0.95), ths.get("b3_bao_quan", 0.70)),
                ScanTarget("reel", reel_tpl, (0.65, 0.55, 1.00, 1.00), ths.get("b2_giat_can", 0.60)),
                ScanTarget("cast", tpls.get("b1_quang_can", "assets/B1_QuangCan"), (0.75, 0.60, 0.95, 0.80), ths.get("b1_quang_can", 0.70)),
                ScanTarget("card_open", tpls.get("b6_btn_mo", "assets/B6_GoiThe/btn_mo.png"), (0.70, 0.65, 0.98, 0.95), ths.get("b6_goi_the", 0.70)),
                ScanTarget("card_prompt", tpls.get("b6_prompt_space", "assets/B6_GoiThe/prompt_space.png"), (0.35, 0.85, 0.65, 1.00), ths.get("b6_goi_the", 0.70)),
                ScanTarget("card_title", tpls.get("b6_title_ketqua", "assets/B6_GoiThe/title_ketqua.png"), (0.35, 0.08, 0.65, 0.28), ths.get("b6_goi_the", 0.70)),
                ScanTarget("card_ok", tpls.get("b6_btn_ok", "assets/B6_GoiThe/btn_ok_card.png"), (0.38, 0.68, 0.62, 0.92), ths.get("b6_goi_the", 0.70)),
            ],
            emulator_mode=self.emulator_mode,
        )
        self.watchdog = ProgressWatchdog(timeout_s=90.0)
        self.cast_guard = CastButtonGuard(emulator_mode=self.emulator_mode)

        self._last_img1_match: Optional[MatchResult] = None
        self._last_good_head_roi: Optional[Tuple[int, int, int, int]] = None

        tel_cfg = config.get("telemetry", {})
        if tel_cfg.get("enabled", False):
            from core.instrumentation import attach_telemetry

            attach_telemetry(self, jsonl_path=tel_cfg.get("jsonl_path", "telemetry/telemetry.jsonl"))

        attach_outcome_recorder(self, "corpus")
        self.missed_logger = MissedCatchLogger(base_dir="debug_hut_ca")
        self._last_head_frame_at_bite: Optional[np.ndarray] = None
        self._last_bite_score: float = 0.0
        self._last_bite_tpl: str = "N/A"
        self.current_head_roi: Optional[Tuple[int, int, int, int]] = None
        self.pet_rect_provider: Optional[Callable[[], Optional[Rect]]] = None

        self._state_handlers: Dict[BotState, IFishingStateHandler] = {
            BotState.STAGE_1: CastStateHandler(),
            BotState.STAGE_2: WaitBiteStateHandler(),
            BotState.STAGE_3: ReelKeepStateHandler(),
            BotState.STAGE_REPAIR: RepairStateHandler(),
        }

    def set_control_mode(self, mode: str) -> None:
        """Switches between 'pc_keyboard' (DirectInput F/Space) and 'emulator_click' (LDPlayer safe click)."""
        self.control_mode = mode if mode in ("pc_keyboard", "emulator_click") else "pc_keyboard"
        self.emulator_mode = self.control_mode == "emulator_click"
        for comp in (
            getattr(self, "capturer", None),
            getattr(self, "input_sim", None),
            getattr(self, "plate_locator", None),
            getattr(self, "scanner", None),
            getattr(self, "cast_guard", None),
        ):
            if comp is not None:
                comp.set_emulator_mode(self.emulator_mode)
        if self.on_mode_change:
            try:
                self.on_mode_change(self.control_mode)
            except Exception:
                pass

    def needs_emulator_elevation(self) -> bool:
        """True only when an open emulator window is itself elevated while this tool is not."""
        find_emu = _resolve_shim_attr("find_emulator_window_and_rect", find_emulator_window_and_rect)
        win_elev = _resolve_shim_attr("is_window_elevated", is_window_elevated)
        proc_elev = _resolve_shim_attr("is_process_elevated", is_process_elevated)
        emu_hwnd, _ = find_emu()
        if emu_hwnd is None:
            return False
        return bool(win_elev(emu_hwnd) and not proc_elev())

    # --- Vision Helper Delegation (preserves backward-compatible methods for existing tests) ---
    def _locate_reel_button(
        self,
        full_frame: np.ndarray,
        full_offset: Tuple[int, int],
        btn_path: Optional[str],
        reel_floor: float,
    ) -> MatchResult:
        return FishingVisionHelper.locate_reel_button(
            full_frame, full_offset, btn_path, reel_floor, self.emulator_mode, self.scanner, self.matcher
        )

    def _emulator_keep_click_point(self, kh: ScanHit) -> Tuple[int, int]:
        return FishingVisionHelper.emulator_keep_click_point(kh, self.matcher)

    def _emulator_box_click_point(self, x: int, y: int, w: int, h: int, margin: int = 8) -> Tuple[int, int]:
        return FishingVisionHelper.emulator_box_click_point(x, y, w, h, self.matcher, margin=margin)

    @staticmethod
    def _detect_emulator_fish_card_keep(
        frame_bgr: np.ndarray,
        origin: Tuple[int, int] = (0, 0),
    ) -> Optional[ScanHit]:
        return FishingVisionHelper.detect_emulator_fish_card_keep(frame_bgr, origin=origin)

    @staticmethod
    def _is_genuine_bag_full(
        frame_bgr: np.ndarray,
        origin: Tuple[int, int],
        hit_toast: ScanHit,
        hit_speech: ScanHit,
    ) -> Tuple[bool, Optional[ScanHit]]:
        return FishingVisionHelper.is_genuine_bag_full(frame_bgr, origin, hit_toast, hit_speech)

    def _is_genuine_reel_visible(
        self,
        reel_hit: Optional[ScanHit],
        cast_hit: Optional[ScanHit],
        full_frame: Optional[np.ndarray],
        full_offset: Tuple[int, int] = (0, 0),
    ) -> bool:
        return FishingVisionHelper.is_genuine_reel_visible(
            reel_hit, cast_hit, full_frame, full_offset, self.emulator_mode, self.cast_guard
        )

    def _is_genuine_rod_retracted(
        self,
        sc2: Dict[str, ScanHit],
        full_frame: np.ndarray,
        full_offset: Tuple[int, int],
    ) -> bool:
        return FishingVisionHelper.is_genuine_rod_retracted(
            sc2, full_frame, full_offset, self.scanner, self.emulator_mode, self.cast_guard
        )

    def _scan_stage2_anomalies(
        self,
        full_frame: np.ndarray,
        full_offset: Tuple[int, int],
    ) -> Tuple[Dict[str, ScanHit], bool]:
        return FishingVisionHelper.scan_stage2_anomalies(
            full_frame, full_offset, self.scanner, self.emulator_mode, self.cast_guard
        )

    def _get_safe_chat_unfocus_point(
        self,
        full_frame: np.ndarray,
        full_offset: Tuple[int, int],
    ) -> Tuple[int, int]:
        fh, fw = full_frame.shape[:2]
        ux = full_offset[0] + int(round(fw * 0.46))
        uy = full_offset[1] + int(round(fh * 0.18))
        for er in self._get_bot_exclude_rects():
            if er.x - 16 <= ux <= er.right + 16 and er.y - 16 <= uy <= er.bottom + 16:
                ux = min(full_offset[0] + int(round(fw * 0.70)), max(ux, er.right + 32))
        return (ux, uy)

    def _reel_with_chat_unfocus_if_needed(self, reel_ever_seen: bool = False) -> bool:
        try:
            ff_b, fo_b = self.capturer.capture(None)
            sc_b = self.scanner.scan(ff_b, origin=fo_b, names=["reel", "cast"])
            reel_vis = self._is_genuine_reel_visible(sc_b.get("reel"), sc_b.get("cast"), ff_b, fo_b)
            cast_hit = sc_b.get("cast")
            cast_found = bool(cast_hit is not None and cast_hit.found)
            has_real_content = bool(ff_b is not None and ff_b.size > 0 and float(ff_b.std()) > 8.0)
            if not reel_vis and not cast_found and (reel_ever_seen or has_real_content):
                ux, uy = self._get_safe_chat_unfocus_point(ff_b, fo_b)
                self._log(
                    f" -> [THOÁT CHAT KHẨN CẤP] Nút Giật Cần đang ẩn (nghi đang mở khung Chat) -> Click nhả ô chữ tại ({ux}, {uy}) rồi bấm F giật cần ngay!"
                )
                self.input_sim.focus_game_window()
                self.input_sim.click(ux, uy, hold_min_ms=18, hold_max_ms=28, human_curve=False)
                time.sleep(0.035)
                self.input_sim.press_key("f", hold_min_ms=35, hold_max_ms=65, ensure_focus=False)
                return True
        except Exception:
            pass

        self._log(" -> KÍCH HOẠT: Bấm phím F để giật cần câu tức thì (DirectInput, phản xạ 0ms, né chuột 100%)!")
        self.input_sim.press_key("f", hold_min_ms=30, hold_max_ms=60)
        return False

    def _compute_cold_start_center_roi(
        self,
        full_frame: Optional[np.ndarray],
        full_offset: Tuple[int, int] = (0, 0),
        exclude_rects: Sequence[Rect] = (),
    ) -> Optional[Tuple[int, int, int, int]]:
        return FishingVisionHelper.compute_cold_start_center_roi(full_frame, full_offset, exclude_rects)

    @staticmethod
    def _clamp_region(region, frame, offset):
        return FishingVisionHelper.clamp_region(region, frame, offset)

    def _get_bot_exclude_rects(self) -> Tuple[Rect, ...]:
        fn = getattr(self.capturer, "get_bot_window_rect", None)
        if not callable(fn):
            return ()
        br = fn()
        if isinstance(br, tuple) and len(br) == 4 and all(isinstance(v, (int, float)) for v in br):
            bx, by, bw, bh = (int(v) for v in br)
            if bw > 0 and bh > 0:
                return (Rect(bx, by, bw, bh),)
        return ()

    @staticmethod
    def _trim_bot_window_from_roi(
        roi: Tuple[int, int, int, int],
        exclude_rects: Sequence[Rect],
    ) -> Tuple[int, int, int, int]:
        return FishingVisionHelper.trim_bot_window_from_roi(roi, exclude_rects)

    def _find_repair_button(
        self,
        frame: np.ndarray,
        title_match: Optional[MatchResult] = None,
        cash_match: Optional[MatchResult] = None,
    ) -> Optional[MatchResult]:
        return FishingVisionHelper.find_repair_button(frame, title_match=title_match, cash_match=cash_match)

    def _find_ok_button(
        self,
        frame: np.ndarray,
        title_match: Optional[MatchResult] = None,
        screen_offset: Tuple[int, int] = (0, 0),
    ) -> Optional[MatchResult]:
        return FishingVisionHelper.find_ok_button(frame, title_match, screen_offset, self.config, self.matcher)

    # --- Logging & Lifecycle ---
    def _log_stats(self) -> None:
        st = self.stats
        total = st["caught"] + st["missed_after_click"] + st["lost_before_bite"]
        rate = (100.0 * st["caught"] / total) if total else 0.0
        vetoed = st.get("static_vetoed", 0)
        shape_v = st.get("shape_vetoed", 0)
        self._log(
            f"📊 [THỐNG KÊ] Thấy '!': {st['bite_seen']} | Dính cá: {st['caught']} | "
            f"Giật nhưng hụt: {st['missed_after_click']} | Mất cá chưa '!': {st['lost_before_bite']} | "
            f"Chặn vật tĩnh: {vetoed} | Chặn bong bóng: {shape_v} => tỉ lệ dính {rate:.0f}% ({st['caught']}/{total})"
        )
        if hasattr(self, "bite_policy"):
            self._log(
                f"🔬 [SHADOW:{self.bite_policy.mode}] Cá dính: detector đồng ý {st.get('caught_det_agreed', 0)}, bỏ sót {st.get('caught_det_missed', 0)} | "
                f"Giật hụt: detector cũng bắn {st.get('miss_det_agreed', 0)}, đã chặn được {st.get('miss_det_rejected', 0)}"
            )

    def _log(self, message: str) -> None:
        now = datetime.now().strftime("%H:%M:%S")
        formatted = f"[{now}] {message}"
        try:
            print(formatted)
        except (UnicodeEncodeError, OSError):
            pass
        if self.on_log:
            try:
                self.on_log(formatted)
            except Exception:
                pass

    def _set_state(self, new_state: BotState) -> None:
        prev_state = self.state
        self.state = new_state
        if new_state != BotState.STAGE_2:
            self.current_head_roi = None
        if getattr(self, "audit_logger", None) is not None:
            try:
                self.audit_logger.set_context(
                    "fishing",
                    state=new_state.name,
                    round_num=self.stats.get("caught", 0),
                )
                if prev_state != new_state:
                    self.audit_logger.log(
                        "fishing",
                        f"State transition {prev_state.name} -> {new_state.name}",
                        level="INFO",
                        extra={"caught": self.stats.get("caught", 0)},
                    )
            except Exception:
                pass
        if self.on_state_change:
            try:
                self.on_state_change(new_state)
            except Exception:
                pass

    def _auto_detect_state(self) -> BotState:
        """Scans screen regions (<300ms) to auto-detect initial game context."""
        full_frame, offset = self.capturer.capture(None)
        hits = self.scanner.scan(full_frame, origin=offset)
        if self.emulator_mode and not hits["keep"].found:
            bilingual_keep = self._detect_emulator_fish_card_keep(full_frame, origin=offset)
            if bilingual_keep is not None:
                hits["keep"] = bilingual_keep

        is_bag_full, bag_hit = self._is_genuine_bag_full(full_frame, offset, hits["bag_toast"], hits["bag_speech"])
        if is_bag_full and bag_hit is not None:
            self._log(
                f"🛑 [TÚI ĐỒ ĐÃ ĐẦY] Phát hiện thông báo túi đầy ({bag_hit.score:.2f} - {bag_hit.template})! Dừng bot an toàn để bạn đi bán cá."
            )
            try:
                import winsound

                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass
            return BotState.STOPPED

        for name in (
            "repair_title",
            "done_title",
            "ok",
            "keep",
            "card_open",
            "card_prompt",
            "card_title",
            "card_ok",
            "reel",
            "cast",
        ):
            hit = hits[name]
            if name == "reel":
                if self._is_genuine_reel_visible(hit, hits.get("cast"), full_frame, offset):
                    self._last_img1_match = MatchResult(
                        found=True,
                        confidence=hit.score,
                        x=hit.x,
                        y=hit.y,
                        w=hit.w,
                        h=hit.h,
                        template_name=hit.template,
                    )
                    self._log(
                        f"🔍 [NGỮ CẢNH] Phát hiện đang câu cá dở dang (nút giật cần: {hit.score:.2f})! Vào thẳng BƯỚC 2 (Chờ cá cắn)."
                    )
                    return BotState.STAGE_2
                continue
            if not hit.found:
                continue
            if name in ("repair_title", "done_title", "ok"):
                self._log(f"🔍 [NGỮ CẢNH] Phát hiện bảng sửa cần ({hit.score:.2f} - {hit.template})! Vào BƯỚC SỬA CẦN.")
                return BotState.STAGE_REPAIR
            if name in ("keep", "card_open", "card_prompt", "card_title", "card_ok"):
                self._log(f"🔍 [NGỮ CẢNH] Phát hiện popup nhận cá / mở gói thẻ ({hit.score:.2f} - {hit.template})! Vào thẳng BƯỚC 3.")
                return BotState.STAGE_3
            if name == "cast":
                self._last_img1_match = MatchResult(
                    found=True,
                    confidence=hit.score,
                    x=hit.x,
                    y=hit.y,
                    w=hit.w,
                    h=hit.h,
                    template_name=hit.template,
                )
                self._log(f"🔍 [NGỮ CẢNH] Phát hiện nút quăng cần sẵn sàng ({hit.score:.2f} - {hit.template})! Vào BƯỚC 1 (Quăng cần).")
                return BotState.STAGE_1

        self._log(
            f"🔍 [NGỮ CẢNH] Khởi động tuần tự: QuăngCần={hits['cast'].score:.2f}, GiậtCần={hits['reel'].score:.2f}, BảoQuản={hits['keep'].score:.2f}, SửaCần={hits['repair_title'].score:.2f}"
        )
        return BotState.STAGE_1

    def start(self) -> None:
        """Starts or resumes the bot loop."""
        if self._thread is not None and self._thread.is_alive():
            if self._pause_event.is_set():
                self._pause_event.clear()
                self._log("▶ ĐÃ TIẾP TỤC CHẠY (Resumed).")
            return

        self._stop_event.clear()
        self._pause_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._log("🚀 BOT ĐÃ KHỞI ĐỘNG (Nhấn F2 để dừng bất kỳ lúc nào).")

    def stop(self) -> None:
        """Stops the bot loop cleanly."""
        self._stop_event.set()
        self._set_state(BotState.STOPPED)
        self._log("⏹ BOT ĐÃ DỪNG (Nhấn F1 để bắt đầu lại).")

    def _sleep_with_check(self, seconds: float) -> bool:
        step = 0.05
        elapsed = 0.0
        while elapsed < seconds:
            if self._stop_event.is_set():
                return False
            time.sleep(step)
            elapsed += step
        return True

    def _run_loop(self) -> None:
        """Main Finite State Machine dispatch loop."""
        try:
            cfg = self.config
            thresholds = cfg.get("thresholds", {})
            delays = cfg.get("delays", {})

            if getattr(self, "audit_logger", None) is not None:
                try:
                    vp_init = self.capturer.get_emulator_viewport() if self.emulator_mode else None
                    self.audit_logger.start_session(
                        "fishing",
                        header_meta={
                            "control_mode": self.control_mode,
                            "selected_character": cfg.get("fishing", {}).get("selected_character", ""),
                            "bite_policy": cfg.get("bite_detector", {}).get("mode", "either"),
                            "emulator_viewport": vp_init,
                            "thresholds": thresholds,
                        },
                    )
                except Exception:
                    pass

            timing = LoopTimingConfig(
                scan_interval=delays.get("scan_interval_ms", 100) / 1000.0,
                hold_min_ms=int(delays.get("click_hold_duration_min_ms", 40)),
                hold_max_ms=int(delays.get("click_hold_duration_max_ms", 90)),
                margin_px=int(delays.get("click_margin_px", 5)),
            )

            has_pc = _resolve_shim_attr("has_pc_play_together_window", has_pc_play_together_window)
            find_emu_rect = _resolve_shim_attr("find_emulator_render_rect", find_emulator_render_rect)
            if not self.emulator_mode and not has_pc() and find_emu_rect() is not None:
                self.set_control_mode("emulator_click")
                self._log(
                    "📱 [TỰ ĐỘNG GIẢ LẬP] Phát hiện cửa sổ LDPlayer/BlueStacks đang mở (không có bản Steam PC) -> Tự động chuyển sang chế độ Giả lập & khóa khung TheRender!"
                )

            if self.emulator_mode:
                vp = self.capturer.get_emulator_viewport()
                if vp is not None:
                    self._log(
                        f"📐 [KHUNG GIẢ LẬP] Đã khóa khung hình bên trong giả lập tại (x={vp[0]}, y={vp[1]}, {vp[2]}x{vp[3]})"
                    )
                if self.needs_emulator_elevation():
                    self._log(
                        "⚠️ [CẦN QUYỀN QUẢN TRỊ] Phát hiện cửa sổ giả lập đang chạy dưới quyền Administrator nên Windows chặn click chuột!"
                    )
                    if self.on_elevation_needed:
                        try:
                            self.on_elevation_needed()
                        except Exception:
                            pass
                    self.stop()
                    return

            init_state = self._auto_detect_state()
            self._set_state(init_state)
            if init_state == BotState.STOPPED:
                self.stop()
                return

            while not self._stop_event.is_set():
                if self._pause_event.is_set():
                    time.sleep(0.1)
                    continue

                handler = self._state_handlers.get(self.state)
                if handler is None:
                    break

                prev_state = self.state
                next_state = handler.execute(self, timing)
                if next_state is None or self._stop_event.is_set():
                    break
                if next_state == BotState.STOPPED:
                    self._set_state(BotState.STOPPED)
                    break
                if next_state != self.state:
                    self._set_state(next_state)
                    if prev_state == BotState.STAGE_2 and next_state == BotState.STAGE_3:
                        self._log(f"==> Chuyển sang {self.state.value}")

        except Exception as e:
            import traceback

            tb = traceback.format_exc()
            if getattr(self, "audit_logger", None) is not None:
                try:
                    self.audit_logger.log_exception("fishing", "Unhandled exception in BotEngine._run_loop", e)
                except Exception:
                    pass
            self._log(f"🚨 [SỰ CỐ ĐỘT NGỘT] Luồng bot gặp lỗi nghiêm trọng: {e}\n{tb}")
            if hasattr(self, "on_error") and callable(self.on_error):
                try:
                    self.on_error(str(e), tb)
                except Exception:
                    pass
        finally:
            self._set_state(BotState.STOPPED)
            self._log("Bot loop đã kết thúc an toàn.")
            if getattr(self, "audit_logger", None) is not None:
                try:
                    self.audit_logger.end_session("fishing", summary_meta=dict(self.stats))
                except Exception:
                    pass