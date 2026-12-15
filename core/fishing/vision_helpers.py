"""Stateless & pure vision verification, ROI clamping, and button-location helpers for Fishing."""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple

import cv2
import numpy as np

from core.cast_button_guard import CastButtonGuard
from core.detector import MatchResult, TemplateMatcher
from core.geometry import Rect
from core.region_scan import RegionScanner, ScanHit


class FishingVisionHelper:
    """Encapsulates computer-vision candidate checks, ROI trimming, and button segmentation."""

    @staticmethod
    def clamp_region(
        region: Tuple[int, int, int, int],
        frame: np.ndarray,
        offset: Tuple[int, int],
    ) -> Tuple[int, int, int, int]:
        """Keeps a capture region inside the captured monitor so mss never gets an off-screen box."""
        x, y, w, h = region
        ox, oy = offset
        fh, fw = frame.shape[:2]
        x0, y0 = max(ox, x), max(oy, y)
        x1, y1 = min(ox + fw, x + w), min(oy + fh, y + h)
        return (x0, y0, max(1, x1 - x0), max(1, y1 - y0))

    @staticmethod
    def trim_bot_window_from_roi(
        roi: Tuple[int, int, int, int],
        exclude_rects: Sequence[Rect],
    ) -> Tuple[int, int, int, int]:
        """Trims side overlap when the bot overlay window intrudes into the left/right edge of Head ROI."""
        rx, ry, rw, rh = roi
        for er in exclude_rects:
            if er.bottom <= ry or er.y >= ry + rh:
                continue
            if er.x <= rx < er.right < rx + int(rw * 0.45):
                new_x = min(rx + rw - 80, er.right + 4)
                if new_x > rx:
                    rw -= new_x - rx
                    rx = new_x
            elif rx + int(rw * 0.55) < er.x < rx + rw <= er.right:
                new_right = max(rx + 80, er.x - 4)
                if new_right < rx + rw:
                    rw = new_right - rx
        return (rx, ry, rw, rh)

    @classmethod
    def compute_cold_start_center_roi(
        cls,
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
        roi = cls.clamp_region((rx_f, ry_f, rw_f, rh_f), full_frame, full_offset)
        return cls.trim_bot_window_from_roi(roi, exclude_rects)

    @staticmethod
    def emulator_keep_click_point(kh: ScanHit, matcher: TemplateMatcher) -> Tuple[int, int]:
        """Generates a non-repeating random click inside the safe inner core of the Bảo quản pill."""
        cx0 = kh.x + int(kh.w * 0.25)
        cy0 = kh.y + int(kh.h * 0.22)
        cw = max(12, int(kh.w * 0.50))
        ch = max(10, int(kh.h * 0.56))
        return matcher.get_random_click_point(
            MatchResult(found=True, confidence=kh.score, x=cx0, y=cy0, w=cw, h=ch, template_name=kh.template),
            margin=2,
        )

    @staticmethod
    def emulator_box_click_point(
        x: int,
        y: int,
        w: int,
        h: int,
        matcher: TemplateMatcher,
        margin: int = 8,
    ) -> Tuple[int, int]:
        """Generates a non-repeating random click inside a button bounding box."""
        return matcher.get_random_click_point(
            MatchResult(found=True, confidence=1.0, x=int(x), y=int(y), w=max(12, int(w)), h=max(12, int(h))),
            margin=margin,
        )

    @staticmethod
    def detect_emulator_fish_card_keep(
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
    def is_genuine_bag_full(
        frame_bgr: np.ndarray,
        origin: Tuple[int, int],
        hit_toast: ScanHit,
        hit_speech: ScanHit,
    ) -> Tuple[bool, Optional[ScanHit]]:
        """Verifies bag-full matches using patch contrast & luminance checks."""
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

    @staticmethod
    def is_genuine_reel_visible(
        reel_hit: Optional[ScanHit],
        cast_hit: Optional[ScanHit],
        full_frame: Optional[np.ndarray],
        full_offset: Tuple[int, int],
        emulator_mode: bool,
        cast_guard: CastButtonGuard,
    ) -> bool:
        """Confirms the Stage 2 Reel button is visible, even if partially occluded (>= 0.56)."""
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
            if cast_guard.verify_candidate(cand_c, cast_hit.score, origin=full_offset, frame_wh=(fw, fh)).valid:
                return False
        rcx = (reel_hit.x - full_offset[0]) + reel_hit.w / 2.0
        rcy = (reel_hit.y - full_offset[1]) + reel_hit.h / 2.0
        rel_x = rcx / float(fw)
        rel_y = rcy / float(fh)
        if emulator_mode:
            return (0.835 <= rel_x <= 0.935) and (0.745 <= rel_y <= 0.865)
        return (0.875 <= rel_x <= 0.940) and (0.805 <= rel_y <= 0.875)

    @classmethod
    def is_genuine_rod_retracted(
        cls,
        sc2: Dict[str, ScanHit],
        full_frame: np.ndarray,
        full_offset: Tuple[int, int],
        scanner: RegionScanner,
        emulator_mode: bool,
        cast_guard: CastButtonGuard,
    ) -> bool:
        """Requires a CastButtonGuard-valid cast button AND absence of Stage 2 Reel button."""
        cast_hit = sc2.get("cast")
        if cast_hit is None or not cast_hit.found:
            return False

        reel_hit = sc2.get("reel")
        if reel_hit is None:
            reel_hit = scanner.scan(full_frame, origin=full_offset, names=["reel"]).get("reel")
        if cls.is_genuine_reel_visible(reel_hit, None, full_frame, full_offset, emulator_mode, cast_guard):
            return False

        fh, fw = full_frame.shape[:2]
        cand_center = (cast_hit.x + cast_hit.w // 2, cast_hit.y + cast_hit.h // 2)
        verify_res = cast_guard.verify_candidate(
            cand_center,
            cast_hit.score,
            origin=full_offset,
            frame_wh=(fw, fh),
        )
        return bool(verify_res.valid)

    @classmethod
    def scan_stage2_anomalies(
        cls,
        full_frame: np.ndarray,
        full_offset: Tuple[int, int],
        scanner: RegionScanner,
        emulator_mode: bool,
        cast_guard: CastButtonGuard,
    ) -> Tuple[Dict[str, ScanHit], bool]:
        """Fast-path Stage 2 anomaly scan (~21ms when reel is visible)."""
        sc_fast = scanner.scan(full_frame, origin=full_offset, names=["reel", "keep", "cast"])
        sc2: Dict[str, ScanHit] = dict(sc_fast)
        for k in ("bag_toast", "bag_speech", "repair_title", "done_title", "ok"):
            sc2.setdefault(k, ScanHit(False, 0.0))

        keep_hit = sc2.get("keep")
        if emulator_mode and (keep_hit is None or not keep_hit.found):
            bk2 = cls.detect_emulator_fish_card_keep(full_frame, origin=full_offset)
            if bk2 is not None:
                sc2["keep"] = bk2
                keep_hit = bk2

        reel_vis = cls.is_genuine_reel_visible(
            sc2.get("reel"), sc2.get("cast"), full_frame, full_offset, emulator_mode, cast_guard
        )
        keep_found = bool(keep_hit is not None and keep_hit.found)
        if not reel_vis and not keep_found and not cls.is_genuine_rod_retracted(
            sc2, full_frame, full_offset, scanner, emulator_mode, cast_guard
        ):
            sc_modals = scanner.scan(
                full_frame,
                origin=full_offset,
                names=["bag_toast", "bag_speech", "repair_title", "done_title", "ok"],
            )
            sc2.update(sc_modals)
        return sc2, reel_vis

    @staticmethod
    def locate_reel_button(
        full_frame: np.ndarray,
        full_offset: Tuple[int, int],
        btn_path: Optional[str],
        reel_floor: float,
        emulator_mode: bool,
        scanner: RegionScanner,
        matcher: TemplateMatcher,
    ) -> MatchResult:
        """Locates Stage 2 Reel button; uses multi-scale RegionScanner exclusively in emulator_mode."""
        if emulator_mode:
            sc_reel = scanner.scan(full_frame, origin=full_offset, names=["reel"])["reel"]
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
            matcher.match(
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
            sc_reel = scanner.scan(full_frame, origin=full_offset, names=["reel"])["reel"]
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

    @staticmethod
    def find_repair_button(
        frame: np.ndarray,
        title_match: Optional[MatchResult] = None,
        cash_match: Optional[MatchResult] = None,
    ) -> Optional[MatchResult]:
        """Dynamically locates the blue capsule repair button via HSV color segmentation."""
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
                template_name="nut_sua_can_xanh",
            )

        if cash_match and cash_match.found:
            btn_x = max(0, cash_match.x - int(cash_match.w * 0.8))
            btn_w = int(cash_match.w * 4.0)
            return MatchResult(
                found=True,
                x=btn_x,
                y=cash_match.y - 5,
                w=btn_w,
                h=cash_match.h + 10,
                confidence=1.0,
                template_name="nut_sua_can_expanded",
            )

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
                template_name="nut_sua_can_inferred",
            )

        return None

    @staticmethod
    def find_ok_button(
        frame: np.ndarray,
        title_match: Optional[MatchResult],
        screen_offset: Tuple[int, int],
        config: Dict[str, Any],
        matcher: TemplateMatcher,
    ) -> Optional[MatchResult]:
        """Locates the blue OK pill button on the 'Sửa chữa hoàn thành' modal."""
        ok_tpl = config.get("templates", {}).get("b4_ok_btn", "assets/B4_SuaCan/btn_ok")
        thresh_ok = config.get("thresholds", {}).get("b4_btn_ok", 0.70)

        th, tw = frame.shape[:2]
        c_y1, c_y2 = int(th * 0.40), int(th * 0.90)
        c_x1, c_x2 = int(tw * 0.20), int(tw * 0.80)
        c_roi = frame[c_y1:c_y2, c_x1:c_x2]
        c_off = (screen_offset[0] + c_x1, screen_offset[1] + c_y1)
        m_tpl = matcher.match_any(c_roi, ok_tpl, threshold=thresh_ok, screen_offset=c_off, multi_scale=False)
        if m_tpl.found:
            return m_tpl

        sua_can_title = config.get("templates", {}).get("b4_sua_can_title", "assets/B4_SuaCan/title")
        thresh_repair = config.get("thresholds", {}).get("b4_sua_can", 0.70)
        m_modal1 = matcher.match_any(frame, sua_can_title, threshold=thresh_repair, screen_offset=screen_offset)
        if m_modal1.found:
            return None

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
                    template_name="btn_ok_hsv",
                )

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
                template_name="btn_ok_inferred",
            )

        return None