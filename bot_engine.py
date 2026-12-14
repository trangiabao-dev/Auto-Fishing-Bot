import math
import time
import random
import threading
from enum import Enum
from typing import Dict, Any, Optional, Sequence, Tuple, Callable
from datetime import datetime

from core.screen_capture import ScreenCapturer, has_pc_play_together_window, find_emulator_render_rect, find_emulator_window_and_rect
from core.detector import TemplateMatcher, MatchResult
from core.input_sim import InputSimulator, is_process_elevated, is_window_elevated
from core.diagnostics import StageTwoRecorder
from core.head_locator import NameLocator
from core.plate_locator import PlateLocator, PlateTracker
from core.scale_aware import BiteTemplateBank, clamp_scale, scaled_head_roi
from core.static_veto import StaticVeto
from core.outcome_recorder import attach_outcome_recorder
from core.geometry import Rect
from core.shape_veto import is_cloud_like
from core.region_scan import RegionScanner, ScanTarget, ScanHit
from core.progress_watchdog import ProgressWatchdog
from core.bite_detector import BiteDetector
from core.bite_policy import TriggerPolicy
from core.cast_button_guard import CastButtonGuard
from core.desktop_pet_avoid import is_pet_overlapping_head_roi
from core.missed_catch_logger import MissedCatchLogger
import os
import cv2
import numpy as np


class BotState(Enum):
    IDLE = "IDLE (Chờ F1)"
    STAGE_1 = "BƯỚC 1: Quét & Click Nút Quăng Cần"
    STAGE_2 = "BƯỚC 2: Chờ Dấu Chấm Than -> Giật Cần"
    STAGE_3 = "BƯỚC 3: Lưu Cá Vào Balo"
    STAGE_REPAIR = "BƯỚC PHỤ: Sửa Cần Câu Bị Hỏng"
    STOPPED = "ĐÃ DỪNG (F2)"


class BotEngine:
    """
    Finite State Machine orchestrator managing the vision-based automation loop.
    Features:
      - Dynamic Initial State Discovery (Auto-detects context: currently fishing, popup open, or ready to cast)
      - Self-Healing State Recovery (Handles desyncs, lag, missed bites)
      - Anchor-based Head Tracking (Immune to fish exclamation marks in water)
      - Folder & Extension Agnostic Image Matching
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

        # Control mode: "pc_keyboard" (default: 100% DirectInput F/Space) or "emulator_click" (LDPlayer/Android safe click)
        fishing_cfg = config.get("fishing", {})
        self.control_mode: str = str(fishing_cfg.get("control_mode", "pc_keyboard"))
        self.emulator_mode: bool = (self.control_mode == "emulator_click")

        # Dependencies
        self.capturer = ScreenCapturer(emulator_mode=self.emulator_mode)
        self.matcher = TemplateMatcher()
        self.input_sim = InputSimulator(emulator_mode=self.emulator_mode)
        self.stats = {"bite_seen": 0, "caught": 0, "missed_after_click": 0, "lost_before_bite": 0}
        self.audit_logger: Optional[Any] = None
        self.recorder = StageTwoRecorder()  # Step 0: evidence for bite-detection debugging

        # Character locator: PlateLocator + PlateTracker (P1a: blob-based, hue-mask, adaptive zoom)
        name_tpl = config.get("templates", {}).get("b2_ten_nhan_vat", "assets/B2_DangCau/vat_neo_ten")
        name_thresh = config.get("thresholds", {}).get("b2_ten_nhan_vat", 0.60)
        selected_char = str(fishing_cfg.get("selected_character", ""))
        if selected_char == "__AUTO__" or str(name_tpl).strip().upper() in ("AUTO", "__AUTO__"):
            self.plate_locator = PlateLocator("AUTO", min_score=min(name_thresh, 0.55), emulator_mode=self.emulator_mode)
        else:
            self.plate_locator = PlateLocator(name_tpl, min_score=name_thresh, emulator_mode=self.emulator_mode)
        self.plate_tracker = PlateTracker(self.plate_locator, center_x=None, center_corridor=150.0, min_score=min(name_thresh, 0.58))
        self.name_locator = self.plate_locator  # backward compatibility / telemetry fallback

        # P1b: Scale-aware '!' template bank & StaticVeto
        b2_cham_than_dir = config.get("templates", {}).get("b2_cham_than", "assets/B2_DangCau/dau_cham_than")
        self.bite_bank = BiteTemplateBank(b2_cham_than_dir, reference_scale=1.0)
        self.static_veto = StaticVeto()
        self.stats["static_vetoed"] = 0
        self.stats["shape_vetoed"] = 0

        # P2: BiteDetector (không phụ thuộc màu) + chính sách triển khai: off | shadow | confirm | primary | either
        bd_cfg = config.get("bite_detector", {})
        self.bite_detector = BiteDetector(
            diff_thresh=bd_cfg.get("diff_thresh", 20),
            min_contrast=bd_cfg.get("min_contrast", 18.0),
        )
        self.bite_policy = TriggerPolicy(bd_cfg.get("mode", "shadow"), bd_cfg.get("confirm_window_s", 0.6))
        self._reel_det_agreed = False
        for key in ("caught_det_agreed", "caught_det_missed", "miss_det_agreed", "miss_det_rejected"):
            self.stats[key] = 0

        # P1c: Fast RegionScanner for fixed game UI modals/buttons & ProgressWatchdog
        tpls = config.get("templates", {})
        ths = config.get("thresholds", {})
        reel_tpl = tpls.get('b2_giat_can', 'assets/B2_DangCau')
        if os.path.isfile(reel_tpl) and 'B2_DangCau' in reel_tpl:
            reel_tpl = os.path.dirname(reel_tpl)
        self.scanner = RegionScanner([
            ScanTarget("bag_toast",    tpls.get("b5_tui_day_toast", "assets/B5_TuiDay/toast_tui_day.png"),  (0.25, 0.15, 0.75, 0.45), ths.get("b5_tui_day", 0.75)),
            ScanTarget("bag_speech",   tpls.get("b5_tui_day_speech", "assets/B5_TuiDay/speech_tui_day.png"), (0.15, 0.15, 0.85, 0.85), ths.get("b5_tui_day", 0.72)),
            ScanTarget("repair_title", tpls.get("b4_sua_can_title", "assets/B4_SuaCan/title"), (0.15, 0.05, 0.85, 0.85), ths.get("b4_sua_can", 0.70)),
            ScanTarget("repair_btn",   tpls.get("b4_sua_can_btn", "assets/B4_SuaCan/button"),  (0.20, 0.40, 0.80, 0.90), ths.get("b4_sua_can", 0.70)),
            ScanTarget("done_title",   tpls.get("b4_hoan_thanh_title", "assets/B4_SuaCan/title_hoan_thanh"), (0.15, 0.05, 0.85, 0.85), ths.get("b4_sua_can", 0.70)),
            ScanTarget("ok",           tpls.get("b4_ok_btn", "assets/B4_SuaCan/btn_ok"),       (0.20, 0.40, 0.80, 0.90), ths.get("b4_btn_ok", 0.70)),
            ScanTarget("keep",         tpls.get("b3_bao_quan", "assets/B3_BaoQuan"),          (0.65, 0.65, 0.95, 0.95), ths.get("b3_bao_quan", 0.70)),
            ScanTarget("reel",         reel_tpl,                               (0.65, 0.55, 1.00, 1.00), ths.get("b2_giat_can", 0.60)),
            ScanTarget("cast",         tpls.get("b1_quang_can", "assets/B1_QuangCan"),         (0.75, 0.60, 0.95, 0.80), ths.get("b1_quang_can", 0.70)),
            ScanTarget("card_open",    tpls.get("b6_btn_mo", "assets/B6_GoiThe/btn_mo.png"),   (0.70, 0.65, 0.98, 0.95), ths.get("b6_goi_the", 0.70)),
            ScanTarget("card_prompt",  tpls.get("b6_prompt_space", "assets/B6_GoiThe/prompt_space.png"), (0.35, 0.85, 0.65, 1.00), ths.get("b6_goi_the", 0.70)),
            ScanTarget("card_title",   tpls.get("b6_title_ketqua", "assets/B6_GoiThe/title_ketqua.png"), (0.35, 0.08, 0.65, 0.28), ths.get("b6_goi_the", 0.70)),
            ScanTarget("card_ok",      tpls.get("b6_btn_ok", "assets/B6_GoiThe/btn_ok_card.png"), (0.38, 0.68, 0.62, 0.92), ths.get("b6_goi_the", 0.70)),
        ], emulator_mode=self.emulator_mode)
        self.watchdog = ProgressWatchdog(timeout_s=90.0)
        self.cast_guard = CastButtonGuard(emulator_mode=self.emulator_mode)

        # Cached last known match for img1 and head ROI
        self._last_img1_match: Optional[MatchResult] = None
        self._last_good_head_roi: Optional[Tuple[int, int, int, int]] = None  # only ever set from a real name match

        # P0: telemetry tuy chon, chi quan sat, khong doi hanh vi
        tel_cfg = config.get("telemetry", {})
        if tel_cfg.get("enabled", False):
            from core.instrumentation import attach_telemetry
            attach_telemetry(self, jsonl_path=tel_cfg.get("jsonl_path", "telemetry/telemetry.jsonl"))
        # P1b: Outcome recorder (corpus/<caught|missed|rod_retracted>)
        attach_outcome_recorder(self, "corpus")
        self.missed_logger = MissedCatchLogger(base_dir="debug_hut_ca")
        self._last_head_frame_at_bite: Optional[np.ndarray] = None
        self._last_bite_score: float = 0.0
        self._last_bite_tpl: str = "N/A"
        self.current_head_roi: Optional[Tuple[int, int, int, int]] = None
        self.pet_rect_provider: Optional[Callable[[], Optional[Rect]]] = None

    def set_control_mode(self, mode: str) -> None:
        """Switches between 'pc_keyboard' (DirectInput F/Space) and 'emulator_click' (LDPlayer safe click)."""
        self.control_mode = mode if mode in ("pc_keyboard", "emulator_click") else "pc_keyboard"
        self.emulator_mode = (self.control_mode == "emulator_click")
        if hasattr(self, "capturer") and self.capturer is not None:
            self.capturer.set_emulator_mode(self.emulator_mode)
        if hasattr(self, "input_sim") and self.input_sim is not None:
            self.input_sim.set_emulator_mode(self.emulator_mode)
        if hasattr(self, "plate_locator") and self.plate_locator is not None:
            self.plate_locator.set_emulator_mode(self.emulator_mode)
        if hasattr(self, "scanner") and self.scanner is not None:
            self.scanner.set_emulator_mode(self.emulator_mode)
        if hasattr(self, "cast_guard") and self.cast_guard is not None:
            self.cast_guard.set_emulator_mode(self.emulator_mode)
        if self.on_mode_change:
            try:
                self.on_mode_change(self.control_mode)
            except Exception:
                pass

    def needs_emulator_elevation(self) -> bool:
        """True only when an open emulator window is itself elevated while this tool is not."""
        emu_hwnd, _ = find_emulator_window_and_rect()
        if emu_hwnd is None:
            return False
        return bool(is_window_elevated(emu_hwnd) and not is_process_elevated())

    def _locate_reel_button(
        self,
        full_frame: np.ndarray,
        full_offset: Tuple[int, int],
        btn_path: Optional[str],
        reel_floor: float,
    ) -> MatchResult:
        """Locates Stage 2 Reel button; uses multi-scale RegionScanner exclusively in emulator_mode."""
        if self.emulator_mode:
            sc_reel = self.scanner.scan(full_frame, origin=full_offset, names=["reel"])["reel"]
            if sc_reel.found:
                return MatchResult(
                    found=True,
                    confidence=sc_reel.score,
                    x=sc_reel.x,
                    y=sc_reel.y,
                    w=sc_reel.w,
                    h=sc_reel.h,
                    template_name=sc_reel.template,
                )
            return MatchResult(found=False)

        fh, fw = full_frame.shape[:2]
        rx, ry = int(fw * 0.65), int(fh * 0.55)
        action_roi = full_frame[ry:, rx:]
        action_offset = (full_offset[0] + rx, full_offset[1] + ry)
        cand = (
            self.matcher.match(
                action_roi,
                btn_path,
                threshold=reel_floor,
                screen_offset=action_offset,
                multi_scale=False,
            )
            if btn_path
            else MatchResult(found=False)
        )
        if not cand.found:
            sc_reel = self.scanner.scan(full_frame, origin=full_offset, names=["reel"])["reel"]
            if sc_reel.found:
                cand = MatchResult(
                    found=True,
                    confidence=sc_reel.score,
                    x=sc_reel.x,
                    y=sc_reel.y,
                    w=sc_reel.w,
                    h=sc_reel.h,
                    template_name=sc_reel.template,
                )
        return cand

    def _emulator_keep_click_point(self, kh: ScanHit) -> Tuple[int, int]:
        """Generates a non-repeating random click inside the safe inner core of the Bảo quản pill."""
        cx0 = kh.x + int(kh.w * 0.25)
        cy0 = kh.y + int(kh.h * 0.22)
        cw = max(12, int(kh.w * 0.50))
        ch = max(10, int(kh.h * 0.56))
        return self.matcher.get_random_click_point(
            MatchResult(found=True, confidence=kh.score, x=cx0, y=cy0, w=cw, h=ch, template_name=kh.template),
            margin=2,
        )

    def _emulator_box_click_point(self, x: int, y: int, w: int, h: int, margin: int = 8) -> Tuple[int, int]:
        """Generates a non-repeating random click inside a button bounding box."""
        return self.matcher.get_random_click_point(
            MatchResult(found=True, confidence=1.0, x=int(x), y=int(y), w=max(12, int(w)), h=max(12, int(h))),
            margin=margin,
        )

    @staticmethod
    def _detect_emulator_fish_card_keep(
        frame_bgr: np.ndarray,
        origin: Tuple[int, int] = (0, 0),
    ) -> Optional[ScanHit]:
        """
        Language-agnostic fallback detector for the mobile fish-card keep/store button
        (white card on the right + paired Cyan Store pill on left & Yellow Show-off pill on right).
        """
        if frame_bgr is None or frame_bgr.size == 0:
            return None
        fh, fw = frame_bgr.shape[:2]
        if fh < 120 or fw < 200:
            return None

        card_top = frame_bgr[int(fh * 0.14):int(fh * 0.38), int(fw * 0.62):int(fw * 0.94)]
        if card_top.size == 0:
            return None
        white_frac = float(((card_top[:, :, 0] > 215) & (card_top[:, :, 1] > 215) & (card_top[:, :, 2] > 215)).mean())
        if white_frac < 0.45:
            return None

        y0, y1 = int(fh * 0.74), int(fh * 0.96)
        x0, x1 = int(fw * 0.56), int(fw * 0.97)
        roi = frame_bgr[y0:y1, x0:x1]
        if roi.size == 0:
            return None

        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        m_cyan = cv2.inRange(hsv, (90, 115, 170), (109, 255, 255))
        m_yell = cv2.inRange(hsv, (14, 145, 190), (29, 255, 255))
        c_cnts, _ = cv2.findContours(m_cyan, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        y_cnts, _ = cv2.findContours(m_yell, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not c_cnts or not y_cnts:
            return None

        cx, cy, cw, ch = cv2.boundingRect(max(c_cnts, key=cv2.contourArea))
        yx, yy, yw, yh = cv2.boundingRect(max(y_cnts, key=cv2.contourArea))
        if cw < fw * 0.10 or ch < fh * 0.06:
            return None
        if abs(cy - yy) <= fh * 0.03 and abs(cw - yw) <= cw * 0.35 and yx > cx + cw * 0.80:
            return ScanHit(
                found=True,
                score=0.90,
                x=origin[0] + x0 + cx,
                y=origin[1] + y0 + cy,
                w=cw,
                h=ch,
                template="fish_card_bilingual_keep",
            )
        return None

    @staticmethod
    def _is_genuine_bag_full(
        frame_bgr: np.ndarray,
        origin: Tuple[int, int],
        hit_toast: ScanHit,
        hit_speech: ScanHit,
    ) -> Tuple[bool, Optional[ScanHit]]:
        """
        Verifies bag-full matches using patch contrast & luminance checks so flat dark or white
        emulator dialogs cannot trigger a false bag-full stop.
        """
        fh, fw = frame_bgr.shape[:2]
        for kind, hit in (("toast", hit_toast), ("speech", hit_speech)):
            if not hit.found:
                continue
            min_score = 0.72 if kind == "toast" else 0.75
            if hit.score < min_score:
                continue
            lx = max(0, hit.x - origin[0])
            ly = max(0, hit.y - origin[1])
            rx = min(fw, lx + hit.w)
            ry = min(fh, ly + hit.h)
            if rx <= lx or ry <= ly:
                continue
            patch = frame_bgr[ly:ry, lx:rx]
            gray = patch if patch.ndim == 2 else cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
            std_val = float(gray.std())
            min_val = int(gray.min())
            max_val = int(gray.max())
            mean_val = float(gray.mean())
            if kind == "toast":
                if std_val >= 18.0 and mean_val <= 165.0 and max_val >= 120:
                    return True, hit
            else:
                if std_val >= 35.0 and max_val >= 170 and min_val <= 115:
                    return True, hit
        return False, None

    def _is_genuine_reel_visible(
        self,
        reel_hit: Optional[ScanHit],
        cast_hit: Optional[ScanHit],
        full_frame: Optional[np.ndarray],
        full_offset: Tuple[int, int] = (0, 0),
    ) -> bool:
        """
        Confirms the Stage 2 Reel button is visible, including when a pet/player partially
        occludes it (>= 0.56) at its fixed bottom-right HUD slot while Cast is absent.
        """
        if reel_hit is None:
            return False
        if reel_hit.found:
            return True
        if reel_hit.score < 0.56 or full_frame is None or full_frame.size == 0:
            return False
        fh, fw = full_frame.shape[:2]
        if fh <= 0 or fw <= 0:
            return False
        if cast_hit is not None and cast_hit.found:
            cand_c = (cast_hit.x + cast_hit.w // 2, cast_hit.y + cast_hit.h // 2)
            if self.cast_guard.verify_candidate(cand_c, cast_hit.score, origin=full_offset, frame_wh=(fw, fh)).valid:
                return False
        rcx = (reel_hit.x - full_offset[0]) + reel_hit.w / 2.0
        rcy = (reel_hit.y - full_offset[1]) + reel_hit.h / 2.0
        rel_x = rcx / float(fw)
        rel_y = rcy / float(fh)
        if self.emulator_mode:
            return (0.835 <= rel_x <= 0.935) and (0.745 <= rel_y <= 0.865)
        return (0.875 <= rel_x <= 0.940) and (0.805 <= rel_y <= 0.875)

    def _is_genuine_rod_retracted(
        self,
        sc2: Dict[str, ScanHit],
        full_frame: np.ndarray,
        full_offset: Tuple[int, int],
    ) -> bool:
        """
        Confirms genuine rod retraction in STAGE_2: requires a CastButtonGuard-valid
        cast button match AND confirms the Stage 2 Reel button is no longer visible.
        """
        cast_hit = sc2.get("cast")
        if cast_hit is None or not cast_hit.found:
            return False

        reel_hit = sc2.get("reel")
        if reel_hit is None:
            reel_hit = self.scanner.scan(full_frame, origin=full_offset, names=["reel"]).get("reel")
        if self._is_genuine_reel_visible(reel_hit, None, full_frame, full_offset):
            return False

        fh, fw = full_frame.shape[:2]
        cand_center = (cast_hit.x + cast_hit.w // 2, cast_hit.y + cast_hit.h // 2)
        verify_res = self.cast_guard.verify_candidate(
            cand_center,
            cast_hit.score,
            origin=full_offset,
            frame_wh=(fw, fh),
        )
        return bool(verify_res.valid)

    def _scan_stage2_anomalies(
        self,
        full_frame: np.ndarray,
        full_offset: Tuple[int, int],
    ) -> Tuple[Dict[str, ScanHit], bool]:
        """
        Fast-path Stage 2 anomaly scan (~21ms when reel is visible). Only runs heavy
        modal scans (bag_full / repair / ok) when reel is hidden and rod is not retracted.
        """
        sc_fast = self.scanner.scan(full_frame, origin=full_offset, names=["reel", "keep", "cast"])
        sc2: Dict[str, ScanHit] = dict(sc_fast)
        for k in ("bag_toast", "bag_speech", "repair_title", "done_title", "ok"):
            sc2.setdefault(k, ScanHit(False, 0.0))

        keep_hit = sc2.get("keep")
        if self.emulator_mode and (keep_hit is None or not keep_hit.found):
            bk2 = self._detect_emulator_fish_card_keep(full_frame, origin=full_offset)
            if bk2 is not None:
                sc2["keep"] = bk2
                keep_hit = bk2

        reel_vis = self._is_genuine_reel_visible(sc2.get("reel"), sc2.get("cast"), full_frame, full_offset)
        keep_found = bool(keep_hit is not None and keep_hit.found)
        if not reel_vis and not keep_found and not self._is_genuine_rod_retracted(sc2, full_frame, full_offset):
            sc_modals = self.scanner.scan(
                full_frame,
                origin=full_offset,
                names=["bag_toast", "bag_speech", "repair_title", "done_title", "ok"],
            )
            sc2.update(sc_modals)
        return sc2, reel_vis

    def _get_safe_chat_unfocus_point(
        self,
        full_frame: np.ndarray,
        full_offset: Tuple[int, int],
    ) -> Tuple[int, int]:
        """Returns an upper-center safe screen coordinate outside the bot overlay to unfocus in-game chat."""
        fh, fw = full_frame.shape[:2]
        ux = full_offset[0] + int(round(fw * 0.46))
        uy = full_offset[1] + int(round(fh * 0.18))
        for er in self._get_bot_exclude_rects():
            if er.x - 16 <= ux <= er.right + 16 and er.y - 16 <= uy <= er.bottom + 16:
                ux = min(full_offset[0] + int(round(fw * 0.70)), max(ux, er.right + 32))
        return (ux, uy)

    def _reel_with_chat_unfocus_if_needed(self, reel_ever_seen: bool = False) -> bool:
        """
        When a bite triggers in pc_keyboard mode, verifies whether the HUD Reel button is
        hidden (e.g. user opened the in-game Chat box). If hidden and Cast is absent,
        clicks a safe empty world spot once to release chat focus before pressing F.
        Returns True if emergency chat unfocus click was performed.
        """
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
        """Builds a centered head ROI when the player's nameplate is hidden/occluded at Cold Start."""
        if full_frame is None or full_frame.size == 0:
            return None
        fh_f, fw_f = full_frame.shape[:2]
        if fh_f <= 0 or fw_f <= 0:
            return None
        s_est = fh_f / 1080.0
        rw_f = max(80, int(round(200 * s_est)))
        rh_f = max(100, int(round(280 * s_est)))
        rx_f = full_offset[0] + (fw_f - rw_f) // 2
        ry_f = full_offset[1] + int(round(fh_f * 0.24))
        roi = self._clamp_region((rx_f, ry_f, rw_f, rh_f), full_frame, full_offset)
        return self._trim_bot_window_from_roi(roi, exclude_rects)

    @staticmethod
    def _clamp_region(region, frame, offset):
        """Keeps a capture region inside the captured monitor so mss never gets an off-screen box."""
        x, y, w, h = region
        ox, oy = offset
        fh, fw = frame.shape[:2]
        x0, y0 = max(ox, x), max(oy, y)
        x1, y1 = min(ox + fw, x + w), min(oy + fh, y + h)
        return (x0, y0, max(1, x1 - x0), max(1, y1 - y0))

    def _get_bot_exclude_rects(self) -> Tuple[Rect, ...]:
        """Returns screen-space Rect of the bot's own overlay window so vision never locks onto itself."""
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
        """Trims side overlap when the bot overlay window slightly intrudes into the left/right edge of Head ROI."""
        rx, ry, rw, rh = roi
        for er in exclude_rects:
            if er.bottom <= ry or er.y >= ry + rh:
                continue
            # Left-edge intrusion (< 45% of ROI width)
            if er.x <= rx < er.right < rx + int(rw * 0.45):
                new_x = min(rx + rw - 80, er.right + 4)
                if new_x > rx:
                    rw -= (new_x - rx)
                    rx = new_x
            # Right-edge intrusion (< 45% of ROI width)
            elif rx + int(rw * 0.55) < er.x < rx + rw <= er.right:
                new_right = max(rx + 80, er.x - 4)
                if new_right < rx + rw:
                    rw = new_right - rx
        return (rx, ry, rw, rh)

    def _find_repair_button(
        self,
        frame,
        title_match: Optional[MatchResult] = None,
        cash_match: Optional[MatchResult] = None
    ) -> Optional[MatchResult]:
        """
        Dynamically locates the entire blue capsule repair button using color segmentation.
        Provides the full button box (~260x90 in 1080p) so anti-clustering random clicks
        can land anywhere across the entire blue surface, regardless of the price text.
        """
        import cv2
        th, tw = frame.shape[:2]
        if cash_match and cash_match.found:
            search_y1 = max(0, cash_match.y - int(cash_match.h * 0.8))
            search_y2 = min(th, cash_match.y + int(cash_match.h * 1.8))
            search_x1 = max(0, cash_match.x - int(cash_match.w * 1.5))
            search_x2 = min(tw, cash_match.x + int(cash_match.w * 5.0))
        elif title_match and title_match.found:
            search_y1 = title_match.y + int(title_match.h * 2.0)
            search_y2 = min(th, title_match.y + int(title_match.h * 10.0))
            search_x1 = max(0, title_match.x - int(title_match.w * 0.4))
            search_x2 = min(tw, title_match.x + int(title_match.w * 1.4))
        else:
            # Fallback trung tâm: Modal sửa cần luôn nằm ở trung tâm màn hình (y: 45%-85%, x: 25%-75%)
            search_y1 = int(th * 0.45)
            search_y2 = int(th * 0.85)
            search_x1 = int(tw * 0.25)
            search_x2 = int(tw * 0.75)

        roi = frame[search_y1:search_y2, search_x1:search_x2]
        if roi.size == 0:
            return None

        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, (90, 110, 170), (108, 255, 255))
        cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        best_cnt = None
        max_area = 0
        for cnt in cnts:
            area = cv2.contourArea(cnt)
            if area > max_area:
                max_area = area
                best_cnt = cnt

        if best_cnt is not None and max_area > 200:
            bx, by, bw, bh = cv2.boundingRect(best_cnt)
            return MatchResult(
                found=True,
                x=search_x1 + bx,
                y=search_y1 + by,
                w=bw,
                h=bh,
                confidence=1.0,
                template_name="nut_sua_can_xanh"
            )

        if cash_match and cash_match.found:
            btn_x = max(0, cash_match.x - int(cash_match.w * 0.8))
            btn_w = int(cash_match.w * 4.0)
            return MatchResult(found=True, x=btn_x, y=cash_match.y - 5, w=btn_w, h=cash_match.h + 10, confidence=1.0, template_name="nut_sua_can_expanded")

        if title_match and title_match.found:
            bw = int(title_match.w * 0.72)
            bx = title_match.x + (title_match.w - bw) // 2
            by = title_match.y + int(title_match.h * 6.7)
            bh = int(title_match.h * 1.4)
            return MatchResult(found=True, x=bx, y=by, w=bw, h=bh, confidence=1.0, template_name="nut_sua_can_inferred")

        return None

    def _find_ok_button(
        self,
        frame,
        title_match: Optional[MatchResult] = None,
        screen_offset: Tuple[int, int] = (0, 0)
    ) -> Optional[MatchResult]:
        """
        Định vị nút xanh OK ("(-) OK") trên modal 'Sửa chữa hoàn thành'.
        Kết hợp:
        1. Khớp mẫu đa tỉ lệ với thư mục assets/B4_SuaCan/btn_ok
        2. Phân đoạn màu HSV (cyan/xanh dương) trong vùng dialog trung tâm
        3. Suy luận không gian bên dưới tiêu đề 'Sửa chữa hoàn thành' nếu có
        """
        import cv2

        ok_tpl = self.config.get("templates", {}).get("b4_ok_btn", "assets/B4_SuaCan/btn_ok")
        thresh_ok = self.config.get("thresholds", {}).get("b4_btn_ok", 0.70)

        # 1. Khớp mẫu template matching trong vùng dialog trung tâm (đơn tỉ lệ)
        th, tw = frame.shape[:2]
        c_y1, c_y2 = int(th * 0.40), int(th * 0.90)
        c_x1, c_x2 = int(tw * 0.20), int(tw * 0.80)
        c_roi = frame[c_y1:c_y2, c_x1:c_x2]
        c_off = (screen_offset[0] + c_x1, screen_offset[1] + c_y1)
        m_tpl = self.matcher.match_any(c_roi, ok_tpl, threshold=thresh_ok, screen_offset=c_off, multi_scale=False)
        if m_tpl.found:
            return m_tpl

        # Nếu Modal 1 ("Thông tin sửa chữa") đang hiện, nút xanh trên màn hình là nút tiền, KHÔNG PHẢI nút OK!
        sua_can_title = self.config.get("templates", {}).get("b4_sua_can_title", "assets/B4_SuaCan/title")
        thresh_repair = self.config.get("thresholds", {}).get("b4_sua_can", 0.70)
        m_modal1 = self.matcher.match_any(frame, sua_can_title, threshold=thresh_repair, screen_offset=screen_offset)
        if m_modal1.found:
            return None

        # 2. Phân đoạn màu HSV cho viên thuốc màu xanh ở giữa màn hình
        th, tw = frame.shape[:2]
        roi_y1, roi_y2 = int(th * 0.45), int(th * 0.85)
        roi_x1, roi_x2 = int(tw * 0.25), int(tw * 0.75)
        roi = frame[roi_y1:roi_y2, roi_x1:roi_x2]
        if roi.size > 0:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            mask = cv2.inRange(hsv, (90, 110, 170), (108, 255, 255))
            cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            best_cnt = None
            max_area = 0
            for c in cnts:
                area = cv2.contourArea(c)
                if area > max_area:
                    bx, by, bw, bh = cv2.boundingRect(c)
                    aspect = bw / float(bh) if bh > 0 else 0
                    if 2.0 <= aspect <= 4.5 and 20 <= bh <= 150:
                        max_area = area
                        best_cnt = (bx, by, bw, bh)

            if best_cnt is not None and max_area > 400:
                bx, by, bw, bh = best_cnt
                return MatchResult(
                    found=True,
                    x=screen_offset[0] + roi_x1 + bx,
                    y=screen_offset[1] + roi_y1 + by,
                    w=bw,
                    h=bh,
                    confidence=1.0,
                    template_name="btn_ok_hsv"
                )

        # 3. Suy luận theo vị trí tiêu đề nếu tiêu đề khớp
        if title_match and title_match.found:
            bw = int(title_match.w * 0.72)
            bx = title_match.x + (title_match.w - bw) // 2
            by = title_match.y + int(title_match.h * 6.7)
            bh = int(title_match.h * 1.4)
            return MatchResult(
                found=True,
                x=bx,
                y=by,
                w=bw,
                h=bh,
                confidence=1.0,
                template_name="btn_ok_inferred"
            )

        return None

    def _log_stats(self):
        st = self.stats
        total = st["caught"] + st["missed_after_click"] + st["lost_before_bite"]
        rate = (100.0 * st["caught"] / total) if total else 0.0
        vetoed = st.get('static_vetoed', 0)
        shape_v = st.get('shape_vetoed', 0)
        self._log(f"📊 [THỐNG KÊ] Thấy '!': {st['bite_seen']} | Dính cá: {st['caught']} | "
                  f"Giật nhưng hụt: {st['missed_after_click']} | Mất cá chưa '!': {st['lost_before_bite']} | "
                  f"Chặn vật tĩnh: {vetoed} | Chặn bong bóng: {shape_v} => tỉ lệ dính {rate:.0f}% ({st['caught']}/{total})")
        if hasattr(self, "bite_policy"):
            self._log(f"🔬 [SHADOW:{self.bite_policy.mode}] Cá dính: detector đồng ý {st.get('caught_det_agreed', 0)}, bỏ sót {st.get('caught_det_missed', 0)} | "
                      f"Giật hụt: detector cũng bắn {st.get('miss_det_agreed', 0)}, đã chặn được {st.get('miss_det_rejected', 0)}")

    def _log(self, message: str):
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

    def _set_state(self, new_state: BotState):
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
        """
        Tự động quét màn hình theo vùng (RegionScanner) để xác định ngữ cảnh hiện tại (< 300ms):
        1. Bảng 'Thông tin sửa chữa' / 'Sửa chữa hoàn thành' / Nút OK -> Vào thẳng BƯỚC SỬA CẦN
        2. Popup 'Bảo quản' -> Vào thẳng BƯỚC 3
        3. Nút giật cần -> Vào thẳng BƯỚC 2
        4. Nút quăng cần -> Vào BƯỚC 1
        """
        full_frame, offset = self.capturer.capture(None)
        hits = self.scanner.scan(full_frame, origin=offset)
        if self.emulator_mode and not hits["keep"].found:
            bilingual_keep = self._detect_emulator_fish_card_keep(full_frame, origin=offset)
            if bilingual_keep is not None:
                hits["keep"] = bilingual_keep

        is_bag_full, bag_hit = self._is_genuine_bag_full(full_frame, offset, hits["bag_toast"], hits["bag_speech"])
        if is_bag_full and bag_hit is not None:
            self._log(f"🛑 [TÚI ĐỒ ĐÃ ĐẦY] Phát hiện thông báo túi đầy ({bag_hit.score:.2f} - {bag_hit.template})! Dừng bot an toàn để bạn đi bán cá.")
            try:
                import winsound
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass
            return BotState.STOPPED

        for name in ("repair_title", "done_title", "ok", "keep", "card_open", "card_prompt", "card_title", "card_ok", "reel", "cast"):
            hit = hits[name]
            if name == "reel":
                if self._is_genuine_reel_visible(hit, hits.get("cast"), full_frame, offset):
                    self._last_img1_match = MatchResult(found=True, confidence=hit.score, x=hit.x, y=hit.y, w=hit.w, h=hit.h, template_name=hit.template)
                    self._log(f"🔍 [NGỮ CẢNH] Phát hiện đang câu cá dở dang (nút giật cần: {hit.score:.2f})! Vào thẳng BƯỚC 2 (Chờ cá cắn).")
                    return BotState.STAGE_2
                continue
            if not hit.found:
                continue
            if name in ("repair_title", "done_title", "ok"):
                self._log(f"🔍 [NGỮ CẢNH] Phát hiện bảng sửa cần ({hit.score:.2f} - {hit.template})! Vào BƯỚC SỬA CẦN.")
                return BotState.STAGE_REPAIR
            elif name in ("keep", "card_open", "card_prompt", "card_title", "card_ok"):
                self._log(f"🔍 [NGỮ CẢNH] Phát hiện popup nhận cá / mở gói thẻ ({hit.score:.2f} - {hit.template})! Vào thẳng BƯỚC 3.")
                return BotState.STAGE_3
            elif name == "cast":
                self._last_img1_match = MatchResult(found=True, confidence=hit.score, x=hit.x, y=hit.y, w=hit.w, h=hit.h, template_name=hit.template)
                self._log(f"🔍 [NGỮ CẢNH] Phát hiện nút quăng cần sẵn sàng ({hit.score:.2f} - {hit.template})! Vào BƯỚC 1 (Quăng cần).")
                return BotState.STAGE_1

        self._log(f"🔍 [NGỮ CẢNH] Khởi động tuần tự: QuăngCần={hits['cast'].score:.2f}, GiậtCần={hits['reel'].score:.2f}, BảoQuản={hits['keep'].score:.2f}, SửaCần={hits['repair_title'].score:.2f}")
        return BotState.STAGE_1

    def start(self):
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

    def stop(self):
        """Stops the bot loop cleanly."""
        self._stop_event.set()
        self._set_state(BotState.STOPPED)
        self._log("⏹ BOT ĐÃ DỪNG (Nhấn F1 để bắt đầu lại).")

    def _sleep_with_check(self, seconds: float) -> bool:
        """
        Sleeps in small chunks while checking for stop or pause flags.
        Returns False if stop was triggered during sleep.
        """
        step = 0.05
        elapsed = 0.0
        while elapsed < seconds:
            if self._stop_event.is_set():
                return False
            time.sleep(step)
            elapsed += step
        return True

    def _run_loop(self):
        """Main State Machine Loop."""
        try:
            cfg = self.config
            templates = cfg.get("templates", {})
            thresholds = cfg.get("thresholds", {})
            regions = cfg.get("regions", {})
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

            scan_interval = delays.get("scan_interval_ms", 100) / 1000.0
            hold_min = delays.get("click_hold_duration_min_ms", 40)
            hold_max = delays.get("click_hold_duration_max_ms", 90)
            margin = delays.get("click_margin_px", 5)

            if not self.emulator_mode and not has_pc_play_together_window() and find_emulator_render_rect() is not None:
                self.set_control_mode("emulator_click")
                self._log("📱 [TỰ ĐỘNG GIẢ LẬP] Phát hiện cửa sổ LDPlayer/BlueStacks đang mở (không có bản Steam PC) -> Tự động chuyển sang chế độ Giả lập & khóa khung TheRender!")

            if self.emulator_mode:
                vp = self.capturer.get_emulator_viewport()
                if vp is not None:
                    self._log(f"📐 [KHUNG GIẢ LẬP] Đã khóa khung hình bên trong giả lập tại (x={vp[0]}, y={vp[1]}, {vp[2]}x{vp[3]})")
                if self.needs_emulator_elevation():
                    self._log("⚠️ [CẦN QUYỀN QUẢN TRỊ] Phát hiện cửa sổ giả lập đang chạy dưới quyền Administrator nên Windows chặn click chuột!")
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

                # ========================================================
                # STAGE 1: Tìm nút Quăng Cần và Click (Fast Path)
                # ========================================================
                if self.state == BotState.STAGE_1:
                    # Duy trì điểm neo liên tục (Sticky Anchor), KHÔNG reset plate_tracker giữa các vòng câu
                    self._log(f"[{self.state.value}] Đang quét tìm nút Quăng Cần...")
                    img1_path = templates.get("b1_quang_can") or templates.get("img1")
                    thresh1 = thresholds.get("b1_quang_can") or thresholds.get("img1", 0.70)

                    sua_can_title = templates.get("b4_sua_can_title", "assets/B4_SuaCan/title")
                    hoan_thanh_title = templates.get("b4_hoan_thanh_title", "assets/B4_SuaCan/title_hoan_thanh")
                    ok_btn = templates.get("b4_ok_btn", "assets/B4_SuaCan/btn_ok")
                    thresh_repair = thresholds.get("b4_sua_can", 0.70)
                    thresh_ok = thresholds.get("b4_btn_ok", 0.70)

                    stage1_start = time.time()
                    last_modal_check = 0.0
                    cast_attempt = 0

                    while not self._stop_event.is_set() and not self._pause_event.is_set():
                        frame_full, off_full = self.capturer.capture(None)
                        now = time.time()
                        elapsed_st1 = now - stage1_start

                        # Sensory Closed-Loop: Quét toàn diện thực tế màn hình qua RegionScanner (<25ms)
                        sc1 = self.scanner.scan(frame_full, origin=off_full)
                        if self.emulator_mode and not sc1["keep"].found:
                            bk1 = self._detect_emulator_fish_card_keep(frame_full, origin=off_full)
                            if bk1 is not None:
                                sc1["keep"] = bk1

                        # 0. ƯU TIÊN TUYỆT ĐỐI: Túi đồ đầy -> Dừng bot ngay lập tức
                        is_bag_full, _ = self._is_genuine_bag_full(frame_full, off_full, sc1["bag_toast"], sc1["bag_speech"])
                        if is_bag_full:
                            self._log("🛑 [TÚI ĐỒ ĐÃ ĐẦY] Game báo túi đã đầy! Dừng bot an toàn để bạn đi bán cá.")
                            try:
                                import winsound
                                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                            except Exception:
                                pass
                            self.stop()
                            break

                        # 1. ƯU TIÊN SỐ 1 (CHỐNG KẸT MODAL): Bảng Sửa Cần đang mở -> Vào thẳng BƯỚC SỬA CẦN
                        if sc1["repair_title"].found or sc1["done_title"].found or sc1["ok"].found:
                            self._log("⚠️ [TỰ SỬA TRẠNG THÁI] Bảng sửa cần đang mở! -> Vào thẳng BƯỚC SỬA CẦN...")
                            self._set_state(BotState.STAGE_REPAIR)
                            break

                        # 2. ƯU TIÊN SỐ 2 (CHỐNG KẸT MODAL): Popup Bảo Quản hoặc Gói Thẻ đang mở!
                        if sc1["keep"].found or sc1["card_open"].found or sc1["card_prompt"].found or sc1["card_ok"].found or sc1["card_title"].found:
                            self._log(f"🔄 [TỰ SỬA TRẠNG THÁI] Phát hiện Popup nhận cá / Gói Thẻ đang mở! -> Vào thẳng BƯỚC 3...")
                            self._set_state(BotState.STAGE_3)
                            break

                        # 3. ƯU TIÊN SỐ 3: Nút Giật Cần đang hiện -> Thực tế đang câu dở dang!
                        if self._is_genuine_reel_visible(sc1.get("reel"), sc1.get("cast"), frame_full, off_full):
                            reel_h1 = sc1["reel"]
                            self._last_img1_match = MatchResult(found=True, confidence=reel_h1.score, x=reel_h1.x, y=reel_h1.y, w=reel_h1.w, h=reel_h1.h, template_name=reel_h1.template)
                            self._log(f"🔄 [TỰ SỬA TRẠNG THÁI] Nút Giật Cần đang hiện ({reel_h1.score:.2f})! Màn hình báo đang câu cá -> Vào thẳng BƯỚC 2...")
                            self._set_state(BotState.STAGE_2)
                            break

                        # 4. ƯU TIÊN SỐ 4: Nút Quăng Cần sẵn sàng -> Quăng cần (chỉ khi không có modal chặn)
                        if sc1["cast"].found:
                            cast_hit = sc1["cast"]
                            cand_center = (cast_hit.x + cast_hit.w // 2, cast_hit.y + cast_hit.h // 2)
                            verify_res = self.cast_guard.verify_candidate(
                                cand_center,
                                cast_hit.score,
                                origin=off_full,
                                frame_wh=(frame_full.shape[1], frame_full.shape[0]),
                            )
                            if not verify_res.valid:
                                self._log(f"⚠️ [CHẶN CLICK NHẦM] Từ chối vị trí quăng cần tại {cand_center} ({verify_res.veto_reason})")
                                time.sleep(0.04)
                                continue

                            self.watchdog.note_progress("cast")
                            match1 = MatchResult(found=True, confidence=cast_hit.score, x=cast_hit.x, y=cast_hit.y, w=cast_hit.w, h=cast_hit.h, template_name=cast_hit.template)
                            self._last_img1_match = match1

                            cast_attempt += 1
                            self.input_sim.focus_game_window()

                            if self.control_mode == "emulator_click":
                                safe_x, safe_y = self.cast_guard.get_safe_click_point(cand_center)
                                self._log(f" -> [GIẢ LẬP] Đã thấy nút Quăng Cần ({match1.template_name}, {match1.confidence:.2f}). Click an toàn tại ({safe_x}, {safe_y})...")
                                self.input_sim.click(safe_x, safe_y, hold_min_ms=hold_min, hold_max_ms=hold_max)
                            elif cast_attempt == 1:
                                self._log(f" -> Đã thấy nút Quăng Cần ({match1.template_name}, độ khớp {match1.confidence:.2f}). Bấm phím F để quăng cần (DirectInput, né chuột 100%)...")
                                self.input_sim.press_key("f", hold_min_ms=60, hold_max_ms=100)
                            else:
                                self._log(f"⚠️ [THỬ LẠI QUĂNG CẦN - LẦN {cast_attempt}] Giữ phím F lâu hơn (150ms) để chắc chắn quăng cần (DirectInput, né chuột 100%)...")
                                self.input_sim.press_key("f", hold_min_ms=120, hold_max_ms=180)

                            # Phản xạ nhận thức vòng kín (Closed-Loop Post-Action Verification):
                            # Không nhảy mù quáng sang BƯỚC 2. Quan sát phản hồi thực tế của game ngay sau khi bấm F!
                            post_cast_start = time.time()
                            cast_confirmed = False
                            cast_disappear_count = 0
                            while (time.time() - post_cast_start) < 1.8:
                                if self._stop_event.is_set() or self._pause_event.is_set():
                                    break
                                time.sleep(0.06)
                                f_post, o_post = self.capturer.capture(None)
                                sc_post = self.scanner.scan(f_post, origin=o_post)
                                if self.emulator_mode and not sc_post["keep"].found:
                                    bkp = self._detect_emulator_fish_card_keep(f_post, origin=o_post)
                                    if bkp is not None:
                                        sc_post["keep"] = bkp

                                # 0. Túi đồ đã đầy (game hiện thông báo ngay sau khi bấm F)
                                is_post_full, _ = self._is_genuine_bag_full(f_post, o_post, sc_post["bag_toast"], sc_post["bag_speech"])
                                if is_post_full:
                                    self._log("🛑 [TÚI ĐỒ ĐÃ ĐẦY SAU KHI THẢ CẦN] Game báo 'Không thể bắt cá vì túi đã đầy'! Dừng bot an toàn để bạn đi bán cá.")
                                    try:
                                        import winsound
                                        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                                    except Exception:
                                        pass
                                    self.stop()
                                    cast_confirmed = True
                                    break

                                # 1. Bảng sửa cần hoặc modal xuất hiện ngay sau khi bấm F (cần hỏng)
                                if sc_post["repair_title"].found or sc_post["done_title"].found or sc_post["ok"].found:
                                    self._log("⚠️ [PHẢN HỒI SAU KHI BẤM F] Game hiện bảng Sửa Cần! Vào thẳng bước sửa cần, KHÔNG quăng tiếp...")
                                    self._set_state(BotState.STAGE_REPAIR)
                                    cast_confirmed = True
                                    break

                                # 2. Popup bảo quản xuất hiện
                                if sc_post["keep"].found:
                                    self._log("🔄 [PHẢN HỒI SAU KHI BẤM F] Popup 'Bảo quản' xuất hiện! Vào thẳng BƯỚC 3...")
                                    self._set_state(BotState.STAGE_3)
                                    cast_confirmed = True
                                    break

                                # 3. Nút Giật Cần xuất hiện -> Cần đã ở dưới nước thực sự
                                if self._is_genuine_reel_visible(sc_post.get("reel"), sc_post.get("cast"), f_post, o_post):
                                    self._log(f"🎣 [XÁC NHẬN VÀO NƯỚC] Đã thấy nút Giật Cần ({sc_post['reel'].score:.2f}) -> Cần đã ở dưới nước, vào BƯỚC 2!")
                                    self._set_state(BotState.STAGE_2)
                                    cast_confirmed = True
                                    break

                                # 4. Nút Quăng Cần biến mất liên tục >= 3 nhịp -> Phao đang bay ra mặt nước thực sự
                                if not sc_post["cast"].found:
                                    cast_disappear_count += 1
                                    if cast_disappear_count >= 3:
                                        self._log("🎣 [XÁC NHẬN VÀO NƯỚC] Nút Quăng Cần đã biến mất -> Chuyển sang BƯỚC 2!")
                                        self._set_state(BotState.STAGE_2)
                                        cast_confirmed = True
                                        break
                                else:
                                    cast_disappear_count = 0

                            if cast_confirmed:
                                self._f_miss_count = 0
                                time.sleep(random.uniform(0.15, 0.25))
                                break

                            # Nếu sau 1.2s nút quăng cần vẫn còn và không có gì thay đổi: bấm F bị miss / lag / chưa cầm cần
                            self._f_miss_count = getattr(self, "_f_miss_count", 0) + 1
                            if self._f_miss_count >= 3:
                                self._log("⚠️ [CHƯA CẦM CẦN CÂU?] Bấm F liên tiếp nhưng không có phản hồi! Hãy chắc chắn nhân vật ĐANG CẦM CẦN CÂU TRÊN TAY [chọn cần câu trên thanh hotbar]!")
                            else:
                                self._log("⚠️ [HỤT LỆNH / LAG] Bấm F nhưng nút Quăng Cần vẫn còn nguyên và không có phản hồi! Giữ BƯỚC 1 thử lại...")
                            time.sleep(random.uniform(0.3, 0.5))

                        # Watchdog kiểm tra kẹt
                        if self.watchdog.warn_due(30):
                            stuck_dir = os.path.join("corpus", "stuck")
                            os.makedirs(stuck_dir, exist_ok=True)
                            ts = datetime.now().strftime("%H%M%S")
                            stuck_path = os.path.join(stuck_dir, f"{ts}.jpg")
                            cv2.imwrite(stuck_path, frame_full)
                            if getattr(self, "audit_logger", None) is not None:
                                self.audit_logger.capture_snapshot(
                                    "fishing",
                                    frame_full,
                                    reason="stage1_stuck_30s",
                                    extra={"cast_score": round(float(sc1["cast"].score), 3)},
                                )
                            self._log(f"⚠️ [KẸT >30s] Bot chưa có tiến triển trong 30s (Quăng={sc1['cast'].score:.2f})! Đã lưu ảnh hiện tại vào {stuck_path}")

                        if self.watchdog.stalled():
                            self._log("🚨 [KẸT >90s] Không có tiến triển trong 90s! Tự động dừng bot để bảo vệ an toàn.")
                            try:
                                import winsound
                                winsound.Beep(1000, 600)
                            except Exception:
                                pass
                            self.stop()
                            break

                        # Tự phục hồi: Nếu tìm >3.5s chưa có kết quả, reset lại stage1_start
                        if elapsed_st1 > 3.5:
                            stage1_start = time.time()

                        time.sleep(0.04)


                # ========================================================
                # STAGE 2: Chờ Dấu Chấm Than xuất hiện trên đầu nhân vật -> Giật cần
                # ========================================================
                elif self.state == BotState.STAGE_2:
                    img2_path = templates.get("b2_cham_than") or templates.get("img2")
                    thresh2 = thresholds.get("b2_cham_than") or thresholds.get("img2", 0.72)
                    timeout_sec = delays.get("stage2_wait_timeout_sec", 120)
                    relocate_interval = 1.5  # 1.5s keeps loop fast (<15ms) to catch 400ms '!' without lag spikes

                    start_wait_time = time.time()
                    found_img2 = False

                    # The ROI is NEVER taken from a template-matching fallback. It is either located by the
                    # character's name (this cast) or the last ROI that was located the same way (seed).
                    effective_region = self._last_good_head_roi
                    is_first_locate = True
                    last_locate_time = 0.0
                    top_bite_score = 0.0
                    top_bite_template = "None"
                    top_matches_dict: Dict[str, float] = {}
                    last_head_frame: Optional[np.ndarray] = None
                    last_warn_time = 0.0
                    last_repair_check = 0.0
                    last_roi_move_time = start_wait_time
                    roi_jump_streak = 0
                    pending_jump_roi = None

                    # Reel button: a fixed UI element that is already on screen for the whole wait.
                    # LOCATE it now (argmax in the lower-right area, low floor) instead of re-detecting it
                    # after the bite, where a miss cost 0.8-0.9s (multi-scale search) - longer than the bite itself.
                    btn_path = templates.get("b2_giat_can") or templates.get("img2_btn") or templates.get("img1")
                    reel_floor = thresholds.get("b2_giat_can_locate", 0.40)
                    reel_match: Optional[MatchResult] = None
                    reel_ever_seen: bool = bool(
                        self._last_img1_match is not None
                        and self._last_img1_match.found
                        and "giat_can" in (self._last_img1_match.template_name or "").lower()
                    )

                    self.static_veto.reset()
                    self.bite_detector.reset()
                    self.bite_policy.reset()
                    last_det_hit = None
                    active_cloud_box: Optional[Rect] = None
                    active_cloud_time: float = -1e9
                    lost_start_time: Optional[float] = None
                    center_fallback_logged: bool = False
                    self.recorder.begin_cast(effective_region, {"thresh2": thresh2})
                    self._log(f"[{self.state.value}] Đang canh chừng Dấu Chấm Than (tần số cao, tối đa {timeout_sec}s)...")

                    fast_scan_interval = 0.03  # 30ms (~33 FPS) để phản xạ tức thì khi cá cắn
                    scan_count = 0
                    last_scan_t = None
                    max_scan_gap = 0.0  # watchdog: khoảng nghỉ dài nhất giữa 2 lần quét "!" (phải << 400ms)
                    last_anomaly_check_time = start_wait_time

                    # Peak Candidate Memory: Ghi nhớ frame đạt điểm nghi ngờ cao nhất lúc '!' lóe lên
                    best_candidate_head: Optional[np.ndarray] = None
                    best_candidate_score: float = 0.0
                    best_candidate_template: str = ""
                    best_candidate_time: float = 0.0
                    best_candidate_reason: str = ""
                    while not self._stop_event.is_set() and not self._pause_event.is_set():
                        # Kiểm tra timeout
                        if (time.time() - start_wait_time) > timeout_sec:
                            self._log(f"[HẾT GIỜ] Đã đợi {timeout_sec}s mà không thấy Dấu Chấm Than! Tự động kiểm tra lại màn hình...")
                            self.recorder.dump("timeout")
                            try:
                                timeout_full = self.capturer.capture(None)[0]
                            except Exception:
                                timeout_full = None
                            p_info = {
                                "state": track_res.state if 'track_res' in locals() else "UNKNOWN",
                                "name": loc.name if ('loc' in locals() and loc) else "N/A",
                                "score": loc.score if ('loc' in locals() and loc) else 0.0,
                                "plate": loc.plate.to_tuple() if ('loc' in locals() and loc) else None,
                                "scale": loc.scale if ('loc' in locals() and loc) else 1.0,
                            }
                            b_info = {
                                "threshold": thresh2,
                                "top_score": top_bite_score,
                                "top_template": top_bite_template,
                                "matches": top_matches_dict,
                            }
                            b_info["peak_time_s"] = best_candidate_time
                            b_info["peak_reason"] = best_candidate_reason or (
                                "Không có tín hiệu giống dấu '!'" if top_bite_score < 0.50 else f"Điểm cao nhất {top_bite_score:.2f} < Ngưỡng yêu cầu {thresh2:.2f}"
                            )
                            case_id = self.missed_logger.log_incident(
                                full_frame=timeout_full,
                                head_roi_frame=best_candidate_head if best_candidate_head is not None else last_head_frame,
                                head_roi_coords=effective_region,
                                reason=f"Hết thời gian chờ {timeout_sec}s mà không thấy dấu '!'",
                                plate_info=p_info,
                                bite_analysis=b_info,
                                duration_s=time.time() - start_wait_time,
                                scan_count=scan_count,
                            )
                            self._log(f"📸 [GHI NHẬN HỤT CÁ] Đã chụp ảnh và lưu bộ debug vào 'debug_hut_ca' (Mã: {case_id})")
                            init_state = self._auto_detect_state()
                            self._set_state(init_state)
                            if init_state == BotState.STOPPED:
                                self.stop()
                                return
                            break

                        # Re-locate the character every 0.5s: camera/character may move after the cast.
                        now = time.time()
                        if now - last_locate_time >= relocate_interval:
                            last_locate_time = now
                            full_frame, full_offset = self.capturer.capture(None)

                            # 1. Định vị nhân vật qua PlateTracker (P1a: hue-mask, blob-based, windowed)
                            bot_exclude_rects = self._get_bot_exclude_rects()
                            if bot_exclude_rects:
                                track_res = self.plate_tracker.update(full_frame, full_offset, exclude_rects=bot_exclude_rects)
                            else:
                                track_res = self.plate_tracker.update(full_frame, full_offset)
                            if track_res.state == "LOST":
                                if lost_start_time is None:
                                    lost_start_time = now
                                elif (now - lost_start_time) > 1.5:
                                    self.static_veto.reset()
                            else:
                                lost_start_time = None
                            if track_res.ambiguous:
                                self._log(" -> [CẢNH BÁO] Phát hiện nhiều người chơi có tên màu xanh tương tự. Giữ nguyên mục tiêu hiện tại.")
                            loc = track_res.hit
                            if (track_res.state == "TRACKING" or effective_region is None or is_first_locate) and loc is not None:
                                # P1b: scaled_head_roi theo zoom của camera (above=230px để bao trọn cả danh hiệu badge như Casanova trên đầu, below=24 để không cắt sát chấm dưới dấu '!', pad_x=45 để bao quát cả khi dấu '!' lệch sang bên)
                                s_roi = scaled_head_roi(loc.plate, loc.scale, above=230, below=24, pad_x=45)
                                # Mở rộng bề ngang lên 190px quanh trục bảng tên để bao trọn dấu '!' khi nhân vật quay nghiêng hoặc cầm cần lệch một bên
                                cx = loc.plate.x + loc.plate.w // 2
                                max_w = int(round(190 * loc.scale))
                                if s_roi.w > max_w:
                                    s_roi = Rect(cx - max_w // 2, s_roi.y, max_w, s_roi.h)
                                new_roi = self._clamp_region(s_roi.to_tuple(), full_frame, full_offset)
                                new_roi = self._trim_bot_window_from_roi(new_roi, bot_exclude_rects)
                                if effective_region is None or is_first_locate:
                                    is_first_locate = False
                                    effective_region = self._last_good_head_roi = new_roi
                                    self._log(f" -> Định vị nhân vật '{loc.name}' (độ khớp {loc.score:.2f}, scale {loc.scale:.2f}): vùng đầu = {new_roi}")
                                    last_roi_move_time = now
                                    self.bite_detector.reset()
                                    roi_jump_streak = 0
                                    pending_jump_roi = None
                                else:
                                    dist = math.hypot(new_roi[0] - effective_region[0], new_roi[1] - effective_region[1])
                                    # Fast-Track trục giữa: Nếu ứng viên có score cao (>= 0.75) và tọa độ tâm nằm sát trục giữa màn hình hiện tại
                                    # thì 100% là nhân vật chính chủ trên thuyền, cập nhật tức thì không cần chờ streak!
                                    frame_cx = full_offset[0] + full_frame.shape[1] / 2.0
                                    is_center_player = (loc.score >= 0.75 and abs(cx - frame_cx) <= 0.08 * full_frame.shape[1])
                                    if dist <= 35 or is_center_player:
                                        if is_center_player and dist > 35:
                                            self._log(f" -> [ĐỊNH VỊ NHANH] Cập nhật ngay vị trí nhân vật chính chủ trên thuyền: vùng đầu = {new_roi}")
                                            last_roi_move_time = now
                                            self.bite_detector.reset()
                                        effective_region = self._last_good_head_roi = new_roi
                                        roi_jump_streak = 0
                                        pending_jump_roi = None
                                    else:
                                        # Nhảy vị trí lớn (> 35px): Có thể do người lạ đi ngang hoặc xoay camera
                                        # Mở rộng dung sai dập dềnh của sóng biển từ 25px lên 45px
                                        if pending_jump_roi is not None and math.hypot(new_roi[0] - pending_jump_roi[0], new_roi[1] - pending_jump_roi[1]) <= 45:
                                            roi_jump_streak += 1
                                        else:
                                            roi_jump_streak = 1
                                            pending_jump_roi = new_roi

                                        # Chỉ chấp nhận góc mới nếu duy trì liên tục >= 2 nhịp quét (1.0s)
                                        if roi_jump_streak >= 2:
                                            self._log(f" -> [XOAY CAMERA] Xác nhận vị trí mới của '{loc.name}': vùng đầu = {new_roi}")
                                            effective_region = self._last_good_head_roi = new_roi
                                            last_roi_move_time = now
                                            self.bite_detector.reset()
                                            roi_jump_streak = 0
                                            pending_jump_roi = None

                            # 2. Định vị nút Giật Cần trong vùng thao tác (chỉ tìm khi chưa định vị)
                            if reel_match is None:
                                cand = self._locate_reel_button(full_frame, full_offset, btn_path, reel_floor)
                                if cand.found:
                                    self._log(f" -> Đã định vị nút Giật Cần tại ({cand.x}, {cand.y}) {cand.w}x{cand.h} (độ khớp {cand.confidence:.2f})")
                                    reel_match = cand
                                    reel_ever_seen = True

                            # 3. Kiểm tra sự cố: Cần hỏng, Bảo quản sẵn, hoặc cần giật lên lại (mỗi 1.2s để giữ vòng quét '!' mượt)
                            if (now - start_wait_time) > 1.5 and (now - last_anomaly_check_time) >= 1.2:
                                last_anomaly_check_time = now
                                # Quét nhanh HUD trước (~21ms); chỉ quét modal nặng khi nút Giật Cần ẩn
                                sc2, reel_vis = self._scan_stage2_anomalies(full_frame, full_offset)
                                if reel_vis:
                                    reel_ever_seen = True
                                    if reel_match is None and sc2.get("reel") is not None:
                                        rh2 = sc2["reel"]
                                        reel_match = MatchResult(
                                            found=True,
                                            confidence=rh2.score,
                                            x=rh2.x,
                                            y=rh2.y,
                                            w=rh2.w,
                                            h=rh2.h,
                                            template_name=rh2.template,
                                        )
                                is_bag2, _ = self._is_genuine_bag_full(full_frame, full_offset, sc2["bag_toast"], sc2["bag_speech"])
                                if is_bag2:
                                    self._log("🛑 [TÚI ĐỒ ĐÃ ĐẦY] Game báo túi đã đầy! Dừng bot an toàn để bạn đi bán cá.")
                                    try:
                                        import winsound
                                        winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                                    except Exception:
                                        pass
                                    self.stop()
                                    break

                                if sc2["repair_title"].found or sc2["done_title"].found or sc2["ok"].found:
                                    self._log("⚠️ Cần câu bị hỏng (phát hiện bảng sửa cần)! Vào bước sửa cần...")
                                    self._set_state(BotState.STAGE_REPAIR)
                                    break

                                if sc2["keep"].found:
                                    self._log(f"🔄 [TỰ SỬA TRẠNG THÁI] Popup 'Bảo quản' ({sc2['keep'].score:.2f}) đã mở sẵn! Vào thẳng BƯỚC 3...")
                                    self._set_state(BotState.STAGE_3)
                                    break

                                # ƯU TIÊN SỐ 2: Nút quăng cần hiện lại (cần bị giật lên / chưa vào câu) - qua CastButtonGuard + xác nhận mất nút Giật Cần
                                if self._is_genuine_rod_retracted(sc2, full_frame, full_offset):
                                    wait_duration = time.time() - start_wait_time
                                    if wait_duration < 6.0:
                                        # Cần chưa ở dưới nước đủ lâu -> Đây là hụt lệnh quăng cần (chưa quăng thành công), không tính là mất cá
                                        self._log(f"⚠️ [HỤT LỆNH QUĂNG CẦN] Cần chưa vào nước sau {wait_duration:.1f}s (Nút Quăng Cần vẫn còn, khớp {sc2['cast'].score:.2f})! Quay về BƯỚC 1 quăng lại...")
                                        self._set_state(BotState.STAGE_1)
                                        break

                                    self.stats["lost_before_bite"] += 1
                                    p_info = {
                                        "state": track_res.state,
                                        "name": loc.name if loc else "N/A",
                                        "score": loc.score if loc else 0.0,
                                        "plate": loc.plate.to_tuple() if loc else None,
                                        "scale": loc.scale if loc else 1.0,
                                    }
                                    b_info = {
                                        "threshold": thresh2,
                                        "top_score": top_bite_score,
                                        "top_template": top_bite_template,
                                        "matches": top_matches_dict,
                                    }
                                    # Bổ sung thông tin phân tích khoảnh khắc đỉnh
                                    b_info["peak_time_s"] = best_candidate_time
                                    b_info["peak_reason"] = best_candidate_reason or (
                                        "Không có tín hiệu giống dấu '!'" if top_bite_score < 0.50 else f"Điểm cao nhất {top_bite_score:.2f} < Ngưỡng yêu cầu {thresh2:.2f}"
                                    )
                                    case_id = self.missed_logger.log_incident(
                                        full_frame=full_frame,
                                        head_roi_frame=best_candidate_head if best_candidate_head is not None else last_head_frame,
                                        head_roi_coords=effective_region,
                                        reason="Cần câu bị giật lên lại sau khi ngâm mồi (Cá thoát / Chưa phát hiện dấu '!')",
                                        plate_info=p_info,
                                        bite_analysis=b_info,
                                        duration_s=wait_duration,
                                        scan_count=scan_count,
                                    )
                                    self._log(f"⚠️ Cần câu bị giật lên lại / cá thoát (Nút Quăng Cần hiện lại sau {wait_duration:.1f}s, khớp {sc2['cast'].score:.2f})!")
                                    self._log(f"📸 [GHI NHẬN HỤT CÁ] Đã chụp ảnh và lưu bộ debug vào 'debug_hut_ca' (Mã: {case_id})")
                                    self._log_stats()
                                    self._set_state(BotState.STAGE_1)
                                    break

                        if effective_region is None:
                            if self._last_good_head_roi is not None:
                                effective_region = self._last_good_head_roi
                            elif (now - start_wait_time) >= 2.0 and 'full_frame' in locals() and full_frame is not None:
                                effective_region = self._compute_cold_start_center_roi(
                                    full_frame,
                                    full_offset,
                                    self._get_bot_exclude_rects(),
                                )
                                if effective_region is not None and not center_fallback_logged:
                                    center_fallback_logged = True
                                    self._log(f" -> [TỰ ĐỘNG TÂM MÀN HÌNH] Tên nhân vật đang ẩn/bị che -> Quét vùng đầu giữa màn hình {effective_region}")
                            else:
                                # Never guess: without a located character there is nothing meaningful to scan.
                                if now - last_warn_time > 5.0:
                                    self._log(" -> [CẢNH BÁO] Chưa định vị được nhân vật (tên bị che hoặc ngoài màn hình). Đang thử lại...")
                                    last_warn_time = now
                                time.sleep(fast_scan_interval)
                                continue

                        if effective_region is not None:
                            self.current_head_roi = effective_region

                        frame, offset = self.capturer.capture(effective_region)
                        last_head_frame = frame

                        # P1b Step C: StaticVeto quan sát mỗi nhịp quét
                        self.static_veto.observe(frame, offset)

                        # P2: Cho BiteDetector ăn mỗi khung hình (không phụ thuộc màu)
                        t_det = time.time()
                        det_raw = self.bite_detector.update(frame, t_det, scale=(loc.scale if loc is not None else None))

                        # P1b Step B & C: Quét '!' theo scale của PlateTracker và kiểm tra StaticVeto
                        match2 = MatchResult(found=False)
                        if (now - start_wait_time) >= 1.5 and (now - last_roi_move_time) >= 0.6:
                            scale = loc.scale if loc is not None else 1.0
                            s_clamped = clamp_scale(scale)
                            if loc is not None:
                                head_cx_local = (loc.plate.x + loc.plate.w / 2.0) - offset[0]
                                plate_top_local = loc.plate.y - offset[1]
                                corridor_dx = max(36.0, 54.0 * s_clamped)
                                corridor_min_y = max(0, int(plate_top_local - 162.0 * s_clamped))
                            else:
                                head_cx_local = frame.shape[1] / 2.0
                                corridor_dx = max(36.0, 0.28 * frame.shape[1])
                                corridor_min_y = max(0, int(frame.shape[0] - 186.0 * s_clamped))
                            gray_strip = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                            bm = self.bite_bank.best_match(
                                gray_strip,
                                scale,
                                roi_bgr=frame,
                                center_x=head_cx_local,
                                max_dx=corridor_dx,
                                min_y=corridor_min_y,
                            )
                            if bm is not None:
                                top_matches_dict[bm.name] = max(top_matches_dict.get(bm.name, 0.0), bm.score)
                                if bm.score > top_bite_score:
                                    top_bite_score = bm.score
                                    top_bite_template = bm.name

                                # Ghi nhận vào bộ nhớ khoảnh khắc đỉnh (Peak Candidate)
                                if bm.score > best_candidate_score:
                                    best_candidate_score = bm.score
                                    best_candidate_template = bm.name
                                    best_candidate_head = frame.copy()
                                    best_candidate_time = round(now - start_wait_time, 2)
                                    if bm.score < thresh2:
                                        best_candidate_reason = f"Điểm số ({bm.score:.2f}) thấp hơn ngưỡng kích hoạt ({thresh2:.2f})"

                            if bm is not None and bm.score >= thresh2:
                                vetoed_reason = None
                                # Tầng 1: Lọc biên an toàn ROI (dấu '!' thật không dính sát chạm cụt mép trên dưới < 2px)
                                if bm.y < 2 or (bm.y + bm.h) > (frame.shape[0] - 2):
                                    vetoed_reason = f"Bị loại do dính biên ROI (y={bm.y}, h={bm.h} trên ROI cao {frame.shape[0]})"
                                    bm = None

                                # Tầng 2: Kiểm tra độ dốc biên Sobel & độ tương phản nội vùng của icon '!'
                                # Quét đa kênh BGR để không bị mù trước trường hợp màu đẳng độ chói (như hồ tím + icon hổ phách)
                                if bm is not None:
                                    patch_bgr = frame[bm.y:bm.y + bm.h, bm.x:bm.x + bm.w]
                                    if patch_bgr.size > 0:
                                        max_edge = 0.0
                                        max_std = 0.0
                                        for c in range(3):
                                            ch = patch_bgr[:, :, c]
                                            sx = cv2.Sobel(ch, cv2.CV_32F, 1, 0, ksize=3)
                                            sy = cv2.Sobel(ch, cv2.CV_32F, 0, 1, ksize=3)
                                            m = float(cv2.magnitude(sx, sy).max())
                                            max_edge = max(max_edge, m)
                                            max_std = max(max_std, float(ch.std()))
                                        if max_edge < 25.0 or max_std < 5.0:
                                            vetoed_reason = f"Bị loại do thiếu biên cạnh icon (edge_max={max_edge:.1f} < 25, std={max_std:.1f})"
                                            bm = None

                                # Guardrail B: Dấu '!' trong Play Together luôn là icon phát quang (V >= 135)
                                # Bỏ qua vệt bùn tối / bóng râm / mặt nước ban đêm bị TM_CCOEFF_NORMED phóng đại
                                if bm is not None:
                                    patch_bgr = frame[bm.y:bm.y + bm.h, bm.x:bm.x + bm.w]
                                    if patch_bgr.size > 0:
                                        hsv_p = cv2.cvtColor(patch_bgr, cv2.COLOR_BGR2HSV)
                                        max_v = int(hsv_p[:, :, 2].max())
                                        if max_v < 135:
                                            vetoed_reason = f"Bị loại bởi bộ lọc phát quang (Độ sáng V={max_v} < 135, nghi bóng râm/bùn tối)"
                                            bm = None

                                # Guardrail C: Xác thực sắc độ màu BGR (chống bẫy đẳng độ chói & nhiễu nền tóc/mặt nước phẳng)
                                # Chỉ áp dụng với ứng viên thuận cực trung bình (score < 0.85). Nếu score >= 0.85 hoặc là ứng viên đảo cực trên tuyết trắng (đã qua bộ lọc lõi sáng + StaticVeto) thì không veto
                                if bm is not None and not getattr(bm, "inverted", False) and hasattr(self, "bite_bank") and hasattr(self.bite_bank, "color_score") and bm.score < 0.85:
                                    patch_bgr = frame[bm.y:bm.y + bm.h, bm.x:bm.x + bm.w]
                                    c_score = self.bite_bank.color_score(patch_bgr, bm.name)
                                    if c_score < 0.65:
                                        vetoed_reason = f"Bị loại do sai màu sắc BGR (color_score={c_score:.2f} < 0.65, nghi nước phẳng/tóc)"
                                        bm = None

                                if bm is not None:
                                    gx, gy = offset[0] + bm.x, offset[1] + bm.y
                                    veto_res = self.static_veto.is_static(Rect(gx, gy, bm.w, bm.h), bm.score, bm.template)
                                    if veto_res.static:
                                        self.stats["static_vetoed"] = self.stats.get("static_vetoed", 0) + 1
                                        self._log(f" -> [CHẶN VẬT TĨNH] Bỏ qua '{bm.name}' (khớp {bm.score:.2f}) tại ({gx}, {gy}) vì đã tồn tại từ {veto_res.ref_age:.1f}s trước (điểm cũ {veto_res.ref_score:.2f})")
                                        vetoed_reason = f"Bị chặn bởi StaticVeto (Vật thể tĩnh tồn tại từ {veto_res.ref_age:.1f}s trước)"
                                    else:
                                        # P1d: Chặn bong bóng mong muốn/nhiệm vụ (cloud-like veto)
                                        cloud_res = is_cloud_like(frame, Rect(bm.x, bm.y, bm.w, bm.h))
                                        hit_rect = Rect(bm.x, bm.y, bm.w, bm.h)
                                        in_active_cloud = (active_cloud_box is not None and (now - active_cloud_time) < 2.0 and
                                                           active_cloud_box.contains(hit_rect.center))

                                        if cloud_res.cloud_like or in_active_cloud:
                                            self.stats["shape_vetoed"] = self.stats.get("shape_vetoed", 0) + 1
                                            if cloud_res.cloud_like and cloud_res.blob is not None:
                                                active_cloud_box = cloud_res.blob
                                                active_cloud_time = now
                                                self._log(f" -> [CHẶN BONG BÓNG] Bỏ qua bong bóng mong muốn/nhiệm vụ (đám mây {cloud_res.blob.w}x{cloud_res.blob.h}, aspect {cloud_res.aspect:.2f})")
                                                vetoed_reason = f"Bị chặn bởi CloudVeto (Bong bóng dạng mây {cloud_res.blob.w}x{cloud_res.blob.h})"
                                            else:
                                                active_cloud_time = now
                                                self._log(f" -> [CHẶN BONG BÓNG] Bỏ qua điểm chạm nằm trong vùng bong bóng đang duy trì ({bm.name} tại {bm.x}, {bm.y})")
                                                vetoed_reason = "Bị chặn bởi CloudVeto (Trùng vùng bong bóng nhiệm vụ đang duy trì)"
                                        else:
                                            match2 = MatchResult(found=True, confidence=bm.score, x=gx, y=gy,
                                                                 w=bm.w, h=bm.h, template_name=bm.name)
                                            if hasattr(self, "outcome_recorder") and self.outcome_recorder is not None:
                                                self.outcome_recorder.note_hit(x=gx, y=gy, w=bm.w, h=bm.h,
                                                                               score=round(bm.score, 3), template=bm.name)
                                if vetoed_reason and bm is not None and bm.score >= best_candidate_score:
                                    best_candidate_reason = vetoed_reason

                        # P2: Quyết định kích hoạt giật cần qua TriggerPolicy (off | shadow | confirm | primary)
                        det_hit = det_raw
                        armed = (now - start_wait_time) >= 1.5 and (now - last_roi_move_time) >= 0.6
                        if det_hit is not None and (not armed or is_cloud_like(
                                frame, Rect(det_hit.x, det_hit.y, det_hit.w, det_hit.h)).cloud_like):
                            det_hit = None
                        if det_hit is not None:
                            last_det_hit = det_hit
                        t_now = time.time()
                        self.bite_policy.note_detector(t_now, det_hit is not None)
                        self.bite_policy.note_template(t_now, match2.found)
                        if det_hit is not None and not match2.found:
                            self._log(f" -> [SHADOW:{self.bite_policy.mode}] Detector thấy '!' mà template không thấy: "
                                      f"tương phản {det_hit.contrast:.0f}, {det_hit.w}x{det_hit.h}, fill {det_hit.fill:.2f}")
                        if self.bite_policy.should_reel(t_now):
                            if not match2.found and last_det_hit is not None:
                                d = last_det_hit
                                match2 = MatchResult(found=True, confidence=1.0, x=offset[0] + d.x, y=offset[1] + d.y,
                                                     w=d.w, h=d.h, template_name="bite_detector")
                        else:
                            # Nếu template có độ khớp vượt trội (>= 0.82) đã qua 3 tầng Guardrail Sobel & Biên thì vẫn cho phép giật độc lập
                            if match2.found and match2.confidence >= 0.82:
                                pass
                            else:
                                match2 = MatchResult(found=False)

                        scan_t = time.time()
                        if last_scan_t is not None:
                            max_scan_gap = max(max_scan_gap, scan_t - last_scan_t)
                        last_scan_t = scan_t

                        # --- Step 0 diagnostics: record what the bot sees, every frame ---
                        self.recorder.record(frame, match2.confidence, match2.template_name)
                        scan_count += 1
                        if scan_count % 8 == 0:
                            self.recorder.record_full(self.capturer.capture(None)[0])
                        mark = self.recorder.consume_manual_request()
                        if mark is not None:
                            folder = self.recorder.dump("manual_f3", mark_time=mark)
                            self._log(f" -> [F3] Đã lưu bằng chứng vào: {folder}")

                        if match2.found:
                            pet_box = self.pet_rect_provider() if callable(self.pet_rect_provider) else None
                            if pet_box is not None and is_pet_overlapping_head_roi(pet_box, effective_region):
                                self._log(" -> [BẢO VỆ PET] Pet đang nằm trong vùng đầu và tự chạy ra -> Bỏ qua nhịp giật để không giật nhầm!")
                                time.sleep(fast_scan_interval)
                                continue
                            self._reel_det_agreed = self.bite_policy.detector_recent(time.time())
                            self._last_head_frame_at_bite = frame.copy() if frame is not None else None
                            self._last_bite_score = match2.confidence
                            self._last_bite_tpl = match2.template_name
                            self.stats["bite_seen"] += 1
                            self._log(f" -> PHÁT HIỆN DẤU CHẤM THAN TRÊN ĐẦU! (Độ khớp: {match2.confidence:.2f} [{match2.template_name}] tại {match2.x}, {match2.y})")
                            found_img2 = True
                            break

                        time.sleep(fast_scan_interval)

                    if max_scan_gap > 0.25:
                        self._log(f" -> [HIỆU NĂNG] Vòng quét '!' từng đứng {max_scan_gap*1000:.0f}ms (phải < 250ms, dấu '!' chỉ hiện 400-600ms)")

                    if found_img2 and not self._stop_event.is_set():
                        # Thực hiện hành động: Click vào nút giật cần (đã định vị sẵn trong lúc chờ -> phản xạ tức thì)
                        target_match = reel_match
                        if target_match is None and (btn_path or self.emulator_mode):
                            full_frame, full_offset = self.capturer.capture(None)
                            target_match = self._locate_reel_button(full_frame, full_offset, btn_path, reel_floor)

                        # Khi đã thấy '!', PC dùng phím F (DirectInput), Giả lập LDPlayer click thẳng vào nút Giật Cần
                        self.watchdog.note_progress("reel")
                        if self.control_mode == "emulator_click":
                            if target_match is None or not target_match.found:
                                ff_r, fo_r = self.capturer.capture(None)
                                sr = self.scanner.scan(ff_r, origin=fo_r, names=["reel"])["reel"]
                                if sr.found:
                                    target_match = MatchResult(found=True, confidence=sr.score, x=sr.x, y=sr.y, w=sr.w, h=sr.h, template_name=sr.template)
                            if target_match is not None and target_match.found:
                                rx, ry = self._emulator_box_click_point(target_match.x, target_match.y, target_match.w, target_match.h, margin=12)
                                self._log(f" -> [GIẢ LẬP] KÍCH HOẠT: Click nút Giật Cần tại ({rx}, {ry})!")
                                self.input_sim.click(rx, ry, hold_min_ms=30, hold_max_ms=60)
                            else:
                                self._log(" -> [GIẢ LẬP] Chưa định vị được nút Giật Cần, dự phòng bấm phím F...")
                                self.input_sim.press_key("f", hold_min_ms=30, hold_max_ms=60)
                        else:
                            self._reel_with_chat_unfocus_if_needed(reel_ever_seen=reel_ever_seen)

                        # Chuyển sang STAGE 3
                        self._set_state(BotState.STAGE_3)
                        self._log(f"==> Chuyển sang {self.state.value}")

                # ========================================================
                # STAGE 3: Chờ kết quả -> Tìm và click nút Bảo Quản hoặc phục hồi (Fast Path)
                # ========================================================
                elif self.state == BotState.STAGE_3:
                    wait_sec = delays.get("stage3_wait_delay_sec", 0.0)
                    if wait_sec > 0:
                        self._log(f"[{self.state.value}] Nghỉ {wait_sec}s trước khi quét kết quả...")
                        if not self._sleep_with_check(wait_sec):
                            break

                    img3_path = templates.get("b3_bao_quan") or templates.get("img3")
                    thresh3 = thresholds.get("b3_bao_quan") or thresholds.get("img3", 0.70)

                    img1_path = templates.get("b1_quang_can") or templates.get("img1")
                    thresh1 = thresholds.get("b1_quang_can") or thresholds.get("img1", 0.70)

                    sua_can_title = templates.get("b4_sua_can_title", "assets/B4_SuaCan/title")
                    hoan_thanh_title = templates.get("b4_hoan_thanh_title", "assets/B4_SuaCan/title_hoan_thanh")
                    ok_btn = templates.get("b4_ok_btn", "assets/B4_SuaCan/btn_ok")
                    thresh_repair = thresholds.get("b4_sua_can", 0.70)
                    thresh_ok = thresholds.get("b4_btn_ok", 0.70)

                    self._log(f"[{self.state.value}] Đang quét tìm nút Bảo Quản hoặc trạng thái phục hồi...")
                    timeout_stage3 = 10  # Đợi tối đa 10s (thay vì 25s mù quáng)
                    start_stage3 = time.time()

                    while not self._stop_event.is_set() and not self._pause_event.is_set():
                        now = time.time()
                        elapsed_st3 = now - start_stage3
                        if elapsed_st3 > timeout_stage3:
                            self._log("[HẾT GIỜ] Không tìm thấy nút Bảo Quản sau 10s! Tự động kiểm tra lại màn hình...")
                            init_state = self._auto_detect_state()
                            self._set_state(init_state)
                            if init_state == BotState.STOPPED:
                                self.stop()
                                return
                            break

                        frame3, offset3 = self.capturer.capture(None)

                        # Closed-Loop Perception: Quét đồng thời toàn bộ mục tiêu qua RegionScanner (<25ms)
                        sc3 = self.scanner.scan(frame3, origin=offset3)
                        if self.emulator_mode and not sc3["keep"].found:
                            bk3 = self._detect_emulator_fish_card_keep(frame3, origin=offset3)
                            if bk3 is not None:
                                sc3["keep"] = bk3

                        # 1. ƯU TIÊN SỐ 1: Nút Bảo Quản (bắt được cá bình thường)
                        if sc3["keep"].found:
                            self.watchdog.note_progress("keep")
                            self._log(f" -> Đã thấy popup Bảo Quản ({sc3['keep'].template}, độ khớp {sc3['keep'].score:.2f}).")
                            if self.control_mode == "emulator_click":
                                kh = sc3["keep"]
                                kx, ky = self._emulator_keep_click_point(kh)
                                self._log(f" -> [GIẢ LẬP] Click ngẫu nhiên trong lõi an toàn nút Bảo Quản tại ({kx}, {ky}) (né Khoe/Bán)...")
                                self.input_sim.click(kx, ky, hold_min_ms=hold_min, hold_max_ms=hold_max)
                            else:
                                self._log(" -> [AN TOÀN TUYỆT ĐỐI] Gửi phím SPACE để nhận cá (triệt tiêu 100% rủi ro click nhầm Khoe hoặc Bán)...")
                                self.input_sim.press_key("space")
                            self.stats["caught"] += 1
                            self.stats["caught_det_agreed" if self._reel_det_agreed else "caught_det_missed"] += 1
                            self._log_stats()
                            if self.on_fish_caught:
                                try:
                                    self.on_fish_caught()
                                except Exception:
                                    pass
                            time.sleep(random.uniform(0.20, 0.35))
                            self._log("🔄 HOÀN THÀNH 1 VÒNG CÂU! Tự chuyển vòng mới...")
                            self._set_state(BotState.STAGE_1)
                            break

                        # 1b. GÓI THẺ CÂU ĐƯỢC (Túi thẻ xanh / vàng): Click 'MỞ' -> Space lật thẻ -> Space đóng KẾT QUẢ
                        if sc3["card_open"].found:
                            self.watchdog.note_progress("card_open")
                            self._log(f"🎁 [GÓI THẺ CÂU ĐƯỢC] Phát hiện túi thẻ ({sc3['card_open'].template}, khớp {sc3['card_open'].score:.2f})!")
                            self._log(" -> Click nút 'MỞ' để bắt đầu mở các thẻ...")
                            mo_x, mo_y = self._emulator_box_click_point(sc3["card_open"].x, sc3["card_open"].y, sc3["card_open"].w, sc3["card_open"].h, margin=6)
                            self.input_sim.click(mo_x, mo_y)
                            time.sleep(0.5)

                            # Vòng lặp mở từng thẻ qua phím Space cho đến khi hiện màn hình KẾT QUẢ
                            card_open_start = time.time()
                            last_space_press = 0.0
                            while not self._stop_event.is_set() and not self._pause_event.is_set():
                                if (time.time() - card_open_start) > 25.0:
                                    self._log("⚠️ [HẾT GIỜ] Mở gói thẻ quá 25s! Thoát ra kiểm tra lại...")
                                    break

                                f_card, o_card = self.capturer.capture(None)
                                sc_card = self.scanner.scan(f_card, origin=o_card, names=["card_prompt", "card_ok", "card_title", "cast"])

                                # Nếu đã về màn hình bình thường (nút quăng cần hiện):
                                if sc_card["cast"].found:
                                    self._log("🎣 Màn hình đã quay lại chế độ câu cá.")
                                    break

                                # Nếu tới màn hình KẾT QUẢ (có nút OK hoặc tiêu đề KẾT QUẢ):
                                if sc_card["card_ok"].found or sc_card["card_title"].found:
                                    self._log("✨ [HOÀN TẤT MỞ THẺ] Đã mở hết thẻ! Màn hình KẾT QUẢ xuất hiện -> Đóng kết quả...")
                                    if self.control_mode == "emulator_click":
                                        if sc_card["card_ok"].found:
                                            cok = sc_card["card_ok"]
                                            cx, cy = self._emulator_box_click_point(cok.x, cok.y, cok.w, cok.h, margin=6)
                                        else:
                                            cx, cy = self._emulator_box_click_point(o_card[0] + int(f_card.shape[1] * 0.40), o_card[1] + int(f_card.shape[0] * 0.46), int(f_card.shape[1] * 0.20), int(f_card.shape[0] * 0.16), margin=6)
                                        self.input_sim.click(cx, cy)
                                    else:
                                        self.input_sim.press_key("space")
                                    time.sleep(0.6)
                                    break

                                # Nếu đang có dòng chữ 'Xin hãy nhấn nút [Space]':
                                if sc_card["card_prompt"].found:
                                    now_card = time.time()
                                    if now_card - last_space_press >= 0.4:
                                        self._log("🃏 Phát hiện prompt mở thẻ -> Mở thẻ tiếp theo...")
                                        if self.control_mode == "emulator_click":
                                            cx, cy = self._emulator_box_click_point(o_card[0] + int(f_card.shape[1] * 0.40), o_card[1] + int(f_card.shape[0] * 0.46), int(f_card.shape[1] * 0.20), int(f_card.shape[0] * 0.16), margin=6)
                                            self.input_sim.click(cx, cy)
                                        else:
                                            self.input_sim.press_key("space")
                                        last_space_press = now_card
                                        time.sleep(0.35)
                                        continue

                                time.sleep(0.06)

                            self.stats["caught"] = self.stats.get("caught", 0) + 1
                            self._log("🔄 MỞ TÚI THẺ THÀNH CÔNG! Quay lại BƯỚC 1 để tiếp tục quăng cần...")
                            self._set_state(BotState.STAGE_1)
                            break

                        # Nếu màn hình đang ở giữa chừng hoạt cảnh mở thẻ (prompt Space):
                        if sc3["card_prompt"].found:
                            self._log("🃏 [GÓI THẺ ĐANG MỞ] Đang ở màn hình lật thẻ -> Lật thẻ...")
                            if self.control_mode == "emulator_click":
                                cx, cy = self._emulator_box_click_point(offset3[0] + int(frame3.shape[1] * 0.40), offset3[1] + int(frame3.shape[0] * 0.46), int(frame3.shape[1] * 0.20), int(frame3.shape[0] * 0.16), margin=6)
                                self.input_sim.click(cx, cy)
                            else:
                                self.input_sim.press_key("space")
                            time.sleep(0.4)

                        # Nếu màn hình đang ở KẾT QUẢ mở thẻ:
                        if sc3["card_ok"].found or sc3["card_title"].found:
                            self._log("✨ [KẾT QUẢ GÓI THẺ] Màn hình KẾT QUẢ đang mở -> Quay lại câu cá...")
                            if self.control_mode == "emulator_click":
                                if sc3["card_ok"].found:
                                    cok3 = sc3["card_ok"]
                                    cx, cy = self._emulator_box_click_point(cok3.x, cok3.y, cok3.w, cok3.h, margin=6)
                                else:
                                    cx, cy = self._emulator_box_click_point(offset3[0] + int(frame3.shape[1] * 0.40), offset3[1] + int(frame3.shape[0] * 0.46), int(frame3.shape[1] * 0.20), int(frame3.shape[0] * 0.16), margin=6)
                                self.input_sim.click(cx, cy)
                            else:
                                self.input_sim.press_key("space")
                            time.sleep(0.6)
                            self._set_state(BotState.STAGE_1)
                            break

                        # 0. Túi đồ đã đầy
                        is_bag3, _ = self._is_genuine_bag_full(frame3, offset3, sc3["bag_toast"], sc3["bag_speech"])
                        if is_bag3:
                            self._log("🛑 [TÚI ĐỒ ĐÃ ĐẦY] Game báo túi đã đầy! Dừng bot an toàn để bạn đi bán cá.")
                            try:
                                import winsound
                                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                            except Exception:
                                pass
                            self.stop()
                            break

                        # 2. ƯU TIÊN SỐ 2: Cần câu bị hỏng (Modal Sửa Cần xuất hiện khi giật cần)
                        if sc3["repair_title"].found or sc3["done_title"].found or sc3["ok"].found:
                            self._log("⚠️ Cần câu bị hỏng (phát hiện bảng sửa cần)! Vào bước sửa cần...")
                            self._set_state(BotState.STAGE_REPAIR)
                            break

                        # 3. ƯU TIÊN SỐ 3: Đứt dây / hụt cá -> Nút Quăng Cần xuất hiện lại (chỉ khi không có bảng sửa cần)
                        if sc3["cast"].found:
                            self.stats["missed_after_click"] += 1
                            self.stats["miss_det_agreed" if self._reel_det_agreed else "miss_det_rejected"] += 1
                            case_id = self.missed_logger.log_incident(
                                full_frame=frame3,
                                head_roi_frame=self._last_head_frame_at_bite,
                                head_roi_coords=self._last_good_head_roi,
                                reason="Giật cần nhưng hụt cá / đứt dây (Thấy '!' nhưng không hiện popup Bảo Quản)",
                                plate_info={
                                    "name": self.plate_tracker._last.name if hasattr(self, "plate_tracker") and self.plate_tracker._last else "N/A",
                                    "state": "REELED_MISSED",
                                    "score": self.plate_tracker._last.score if hasattr(self, "plate_tracker") and self.plate_tracker._last else 0.0,
                                    "plate": self.plate_tracker._last.plate.to_tuple() if hasattr(self, "plate_tracker") and self.plate_tracker._last else None,
                                    "scale": self.plate_tracker._last.scale if hasattr(self, "plate_tracker") and self.plate_tracker._last else 1.0,
                                },
                                bite_analysis={"threshold": thresholds.get("b2_cham_than", 0.72), "top_score": self._last_bite_score, "top_template": self._last_bite_tpl},
                                duration_s=elapsed_st3,
                                scan_count=0,
                            )
                            self._log(f"⚠️ [ĐỨT DÂY / HỤT CÁ] Nút Quăng Cần ({sc3['cast'].template}, {sc3['cast'].score:.2f}) đã mở lại!")
                            self._log(f"📸 [GHI NHẬN HỤT CÁ] Đã chụp ảnh và lưu bộ debug vào 'debug_hut_ca' (Mã: {case_id})")
                            self._log_stats()
                            self._set_state(BotState.STAGE_1)
                            break

                        # 4. ƯU TIÊN SỐ 4 (CLOSED-LOOP RECOVERY CHỐNG KẸT): NÚT GIẬT CẦN VẪN CÒN TRÊN MÀN HÌNH!
                        # Nếu đã vào BƯỚC 3 mà sau 0.8s nút Giật Cần vẫn còn, chứng tỏ thực tế nhân vật VẪN ĐANG CÂU CÁ.
                        # Lập tức tự sửa trạng thái quay lại BƯỚC 2 tiếp tục canh cá, không được đứng chờ mù quáng!
                        if elapsed_st3 > 0.8 and self._is_genuine_reel_visible(sc3.get("reel"), sc3.get("cast"), frame3, offset3):
                            self._log(f"🔄 [TỰ SỬA TRẠNG THÁI] Nút Giật Cần vẫn còn ({sc3['reel'].score:.2f})! Màn hình chứng minh vẫn đang câu cá -> Quay lại BƯỚC 2 canh cá tiếp...")
                            self._set_state(BotState.STAGE_2)
                            break

                        time.sleep(0.04)

                # ========================================================
                # STAGE REPAIR: Sửa cần câu bị hỏng (2 giai đoạn: Bấm Tiền -> Bấm OK)
                # ========================================================
                elif self.state == BotState.STAGE_REPAIR:
                    self._log("🔧 [BƯỚC PHỤ: Sửa Cần] Đang xử lý sửa cần câu tự động...")
                    btn_sua_can = templates.get("b4_sua_can_btn", "assets/B4_SuaCan/button")
                    sua_can_title = templates.get("b4_sua_can_title", "assets/B4_SuaCan/title")
                    hoan_thanh_title = templates.get("b4_hoan_thanh_title", "assets/B4_SuaCan/title_hoan_thanh")
                    thresh_repair = thresholds.get("b4_sua_can", 0.70)
                    thresh_ok = thresholds.get("b4_btn_ok", 0.70)

                    # Kiểm tra xem có đang ở sẵn Modal 2 ("Sửa chữa hoàn thành" với nút OK) hay không
                    frame_init, off_init = self.capturer.capture(None)
                    sc_init = self.scanner.scan(frame_init, origin=off_init, names=["done_title", "ok"])
                    already_in_modal2 = sc_init["done_title"].found or sc_init["ok"].found

                    repair_cash_clicked = already_in_modal2
                    if already_in_modal2:
                        self._log(" -> Phát hiện bảng 'Sửa chữa hoàn thành' đã mở sẵn! Vào thẳng bước ấn SPACE.")

                    # GIAI ĐOẠN 1: Bấm nút Tiền Sao sửa cần (nếu chưa ở Modal 2)
                    if not repair_cash_clicked:
                        start_repair = time.time()
                        while not self._stop_event.is_set() and not self._pause_event.is_set():
                            if (time.time() - start_repair) > 8.0:
                                self._log("[HẾT GIỜ] Không tìm thấy nút sửa cần trong 8s. Tự động kiểm tra lại màn hình...")
                                init_state = self._auto_detect_state()
                                self._set_state(init_state)
                                if init_state == BotState.STOPPED:
                                    self.stop()
                                    return
                                break

                            frame_r, off_r = self.capturer.capture(None)

                            # Dùng RegionScanner để kiểm tra modal hoàn thành & nút sửa cần (~30ms)
                            sc_hits = self.scanner.scan(frame_r, origin=off_r, names=["done_title", "ok", "repair_title", "repair_btn"])
                            if sc_hits["done_title"].found or sc_hits["ok"].found:
                                self._log(" -> Đã phát hiện bảng 'Sửa chữa hoàn thành'. Chuyển ngay sang bước ấn OK...")
                                repair_cash_clicked = True
                                break

                            m_title = MatchResult(found=sc_hits["repair_title"].found, confidence=sc_hits["repair_title"].score,
                                                  x=sc_hits["repair_title"].x - off_r[0], y=sc_hits["repair_title"].y - off_r[1],
                                                  w=sc_hits["repair_title"].w, h=sc_hits["repair_title"].h, template_name=sc_hits["repair_title"].template)
                            m_cash = MatchResult(found=sc_hits["repair_btn"].found, confidence=sc_hits["repair_btn"].score,
                                                 x=sc_hits["repair_btn"].x - off_r[0], y=sc_hits["repair_btn"].y - off_r[1],
                                                 w=sc_hits["repair_btn"].w, h=sc_hits["repair_btn"].h, template_name=sc_hits["repair_btn"].template)

                            # Định vị toàn bộ bề mặt nút bấm màu xanh (bất chấp mệnh giá tiền)
                            full_btn = self._find_repair_button(frame_r, title_match=m_title, cash_match=m_cash)
                            if full_btn is not None and full_btn.found:
                                full_btn.x += off_r[0]
                                full_btn.y += off_r[1]
                                cx, cy = self.matcher.get_random_click_point(full_btn, margin=8)
                                self._log(f" -> Đã định vị nút Sửa Cần ({full_btn.w}x{full_btn.h}). Click ngẫu nhiên khắp nút tại ({cx}, {cy})")
                                self.input_sim.focus_game_window()
                                self.input_sim.click(cx, cy, hold_min_ms=hold_min, hold_max_ms=hold_max)
                                repair_cash_clicked = True
                                time.sleep(random.uniform(0.6, 0.9))  # Chờ hiệu ứng hiện modal hoàn thành
                                break

                            time.sleep(scan_interval)

                    # GIAI ĐOẠN 2: Bấm phím SPACE xác nhận hoàn thành sửa cần (né chuột 100%)
                    if repair_cash_clicked and not self._stop_event.is_set() and not self._pause_event.is_set():
                        self._log(" -> Đang chờ bảng 'Sửa chữa hoàn thành' để bấm phím SPACE...")
                        start_ok = time.time()
                        ok_clicked = False

                        while not self._stop_event.is_set() and not self._pause_event.is_set():
                            if (time.time() - start_ok) > 8.0:
                                self._log("[HẾT GIỜ] Không tìm thấy bảng hoàn thành trong 8s. Tự động kiểm tra lại màn hình...")
                                init_state = self._auto_detect_state()
                                self._set_state(init_state)
                                if init_state == BotState.STOPPED:
                                    self.stop()
                                    return
                                break

                            frame_ok, off_ok = self.capturer.capture(None)
                            sc_ok_hits = self.scanner.scan(frame_ok, origin=off_ok, names=["done_title", "ok"])

                            btn_ok_match = None
                            modal2_present = sc_ok_hits["done_title"].found or sc_ok_hits["ok"].found
                            if not modal2_present or self.control_mode == "emulator_click":
                                m_title_ht = MatchResult(found=sc_ok_hits["done_title"].found, confidence=sc_ok_hits["done_title"].score,
                                                         x=sc_ok_hits["done_title"].x - off_ok[0], y=sc_ok_hits["done_title"].y - off_ok[1],
                                                         w=sc_ok_hits["done_title"].w, h=sc_ok_hits["done_title"].h, template_name=sc_ok_hits["done_title"].template)
                                btn_ok_match = self._find_ok_button(frame_ok, title_match=m_title_ht, screen_offset=off_ok)
                                if btn_ok_match is not None and btn_ok_match.found:
                                    modal2_present = True

                            if modal2_present:
                                self.input_sim.focus_game_window()
                                if self.control_mode == "emulator_click":
                                    if sc_ok_hits["ok"].found:
                                        okx, oky = self._emulator_box_click_point(sc_ok_hits["ok"].x, sc_ok_hits["ok"].y, sc_ok_hits["ok"].w, sc_ok_hits["ok"].h, margin=6)
                                    elif btn_ok_match is not None and btn_ok_match.found:
                                        okx, oky = self._emulator_box_click_point(btn_ok_match.x, btn_ok_match.y, btn_ok_match.w, btn_ok_match.h, margin=6)
                                    else:
                                        okx, oky = None, None
                                    if okx is not None:
                                        self._log(f" -> [GIẢ LẬP] Click nút OK sửa cần tại ({okx}, {oky})...")
                                        self.input_sim.click(okx, oky, hold_min_ms=hold_min, hold_max_ms=hold_max)
                                    else:
                                        self.input_sim.press_key("space", hold_min_ms=50, hold_max_ms=90)
                                else:
                                    self._log(" -> Đã phát hiện bảng 'Sửa chữa hoàn thành'. Bấm phím SPACE để xác nhận OK (DirectInput, né chuột 100%)...")
                                    self.input_sim.press_key("space", hold_min_ms=50, hold_max_ms=90)
                                ok_clicked = True
                                self.watchdog.note_progress("repair-ok")
                                break

                            time.sleep(scan_interval)

                        if ok_clicked:
                            # Chờ modal đóng hoàn toàn
                            time.sleep(random.uniform(0.8, 1.2))
                            self._log("✅ SỬA CẦN HOÀN THÀNH VÀ ĐÃ BẤM SPACE! Quay lại BƯỚC 1 để tiếp tục quăng cần...")
                            self._set_state(BotState.STAGE_1)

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
