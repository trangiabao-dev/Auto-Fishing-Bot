"""Template matching, HUD/modal detectors, scrollbar metrics, and safe click helpers for Farm."""
from __future__ import annotations

import os
import random
import time
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

import cv2
import numpy as np

if TYPE_CHECKING:
    from core.farm.engine import FarmEngine


class FarmVisionService:
    """Encapsulates all computer-vision recognition and UI safety interactions for Farm."""

    def __init__(self, engine: "FarmEngine") -> None:
        self._eng = engine

    def load_templates(self) -> bool:
        assets_dir = self._eng.assets_dir
        tpl_files = {
            "harvest_b1": os.path.join(assets_dir, "thu_hoach", "B1.png"),
            "harvest_b2": os.path.join(assets_dir, "thu_hoach", "B2.png"),
            "core_b1_ban": os.path.join(assets_dir, "thu_hoach", "core_b1_ban.png"),
            "core_b2_harvest": os.path.join(assets_dir, "thu_hoach", "core_b2_harvest.png"),
            "btn_loc": os.path.join(assets_dir, "thu_hoach", "B3.jpg"),
            "chk_dot_bien": os.path.join(assets_dir, "thu_hoach", "B4.jpg"),
            "tab_nong_san": os.path.join(assets_dir, "thu_hoach", "B5.jpg"),
            "item_hat_de": os.path.join(assets_dir, "thu_hoach", "item_hat_de.png"),
            "btn_cai_dat_loc": os.path.join(assets_dir, "thu_hoach", "B7.jpg"),
            "toast_day_tui": os.path.join(assets_dir, "thu_hoach", "anh thong bao day tui.jpg"),
            "btn_thu_hoach": os.path.join(assets_dir, "thu_hoach", "nut thu hoach.jpg"),
            "tpl_het_trai_1080p": os.path.join(assets_dir, "thu_hoach", "tpl_het_trai_1080p.png"),
            "btn_close_x": os.path.join(assets_dir, "thu_hoach", "btn_close_x.png"),
            "oliver_basket": os.path.join(assets_dir, "ban", "B1.jpg"),
            "oliver_sell_crops": os.path.join(assets_dir, "ban", "B2.jpg"),
            "oliver_sell_crops_old": os.path.join(assets_dir, "ban", "B2_old_cay_trong.jpg"),
            "oliver_dialogue_smile": os.path.join(assets_dir, "ban", "icon_dialogue_smile.png"),
            "sell_chon_tu_dong": os.path.join(assets_dir, "ban", "B3.jpg"),
            "sell_coin_btn": os.path.join(assets_dir, "ban", "B4.jpg"),
            "sell_confirm_btn": os.path.join(assets_dir, "ban", "B5.jpg"),
            "sell_confirm_high_tier": os.path.join(assets_dir, "ban", "B6.jpg"),
            "sell_ok_btn": (
                os.path.join(assets_dir, "ban", "B7.jpg")
                if os.path.exists(os.path.join(assets_dir, "ban", "B7.jpg"))
                else os.path.join(assets_dir, "ban", "B6.jpg")
            ),
            "prompt_space_cyan": os.path.join(assets_dir, "prompt_space_cyan.png"),
            "prompt_space_brown": os.path.join(assets_dir, "prompt_space_brown_1080p.png"),
            "btn_khong_thoat": os.path.join(assets_dir, "btn_khong_thoat.png"),
            "btn_space_ok": os.path.join(assets_dir, "btn_space_ok.png"),
        }
        for k, p in tpl_files.items():
            if os.path.exists(p):
                img = cv2.imread(p)
                if img is not None:
                    self._eng._templates[k] = img

        th_dir = os.path.join(assets_dir, "thu_hoach")
        if os.path.exists(th_dir):
            for fname in os.listdir(th_dir):
                if fname.startswith("item_") and fname.endswith(".png"):
                    key = fname[:-4]
                    if key not in self._eng._templates:
                        img = cv2.imread(os.path.join(th_dir, fname))
                        if img is not None:
                            self._eng._templates[key] = img

        has_b1 = ("core_b1_ban" in self._eng._templates) or ("harvest_b1" in self._eng._templates)
        has_b2 = ("core_b2_harvest" in self._eng._templates) or ("harvest_b2" in self._eng._templates)
        has_oliver = "oliver_basket" in self._eng._templates

        if not (has_b1 and has_b2 and has_oliver):
            self._eng._log(f"⚠️ [LỖI TẢI ẢNH MẪU] Thư mục '{assets_dir}' thiếu ảnh mẫu cốt lõi (Bán/Thu hoạch/Oliver)!")
            return False
        return True

    def get_fruit_template_key(self, fruit_name: str) -> Optional[str]:
        fn = fruit_name.lower().strip()
        if "sầu" in fn or "riêng" in fn:
            return "item_sau_rieng"
        if "dừa" in fn:
            return "item_dua"
        if "xoài" in fn:
            return "item_xoai"
        if "đậu" in fn:
            return "item_cay_dau"
        if "đu" in fn or "đủ" in fn:
            return "item_du_du"
        if "dẻ" in fn:
            return "item_hat_de"

        slug = f"item_{fn.replace(' ', '_')}"
        return slug if slug in self._eng._templates else None

    def get_scale_candidates(self, fh: int, multiscale: bool = True) -> List[float]:
        if not multiscale:
            return [1.0]

        if getattr(self._eng, "_detected_ui_scale", None) is not None:
            det_s = round(self._eng._detected_ui_scale, 2)
            cands = [det_s]
            for delta in (-0.03, 0.03):
                adj = round(det_s + delta, 2)
                if 0.35 <= adj <= 2.5 and adj not in cands:
                    cands.append(adj)
            return cands

        candidates: List[float] = []
        dr_scale = getattr(getattr(self._eng, "digit_reader", None), "detected_scale", None)
        if dr_scale is not None:
            dr_s = round(float(dr_scale), 2)
            if 0.35 <= dr_s <= 2.5:
                candidates.append(dr_s)

        base_s = round(fh / 1080.0, 2)
        if base_s not in candidates:
            candidates.append(base_s)

        for s in (1.0, 0.75, 0.70, 0.67, 0.53, 0.50):
            if s not in candidates:
                candidates.append(s)
        return candidates

    def find_template(
        self,
        frame: np.ndarray,
        tpl_key: str,
        threshold: float = 0.80,
        roi: Optional[Tuple[int, int, int, int]] = None,
        multiscale: bool = True,
    ) -> Optional[Tuple[int, int, int, int]]:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return None
        tpl = self._eng._templates.get(tpl_key)
        if tpl is None:
            return None

        search_area = frame
        ox, oy = 0, 0
        if roi is not None:
            rx, ry, rw, rh = roi
            rx0 = max(0, rx)
            ry0 = max(0, ry)
            rx1 = min(frame.shape[1], rx + rw)
            ry1 = min(frame.shape[0], ry + rh)
            if rx1 <= rx0 or ry1 <= ry0:
                return None
            search_area = frame[ry0:ry1, rx0:rx1]
            ox, oy = rx0, ry0

        gray_f = cv2.cvtColor(search_area, cv2.COLOR_BGR2GRAY) if len(search_area.shape) == 3 else search_area
        gray_t = cv2.cvtColor(tpl, cv2.COLOR_BGR2GRAY) if len(tpl.shape) == 3 else tpl

        candidates = self.get_scale_candidates(frame.shape[0], multiscale=multiscale)
        best_val = 0.0
        best_loc = None
        best_size = None
        best_s = 1.0

        for s in candidates:
            tw = int(gray_t.shape[1] * s)
            th = int(gray_t.shape[0] * s)
            if gray_f.shape[0] >= th and gray_f.shape[1] >= tw and tw >= 8 and th >= 8:
                scaled_t = cv2.resize(gray_t, (tw, th), interpolation=cv2.INTER_LINEAR)
                res = cv2.matchTemplate(gray_f, scaled_t, cv2.TM_CCOEFF_NORMED)
                _, v, _, l = cv2.minMaxLoc(res)
                if v > best_val:
                    best_val = v
                    best_loc = l
                    best_size = (tw, th)
                    best_s = s
                if v >= 0.80:
                    break

        if best_val >= threshold and best_loc is not None and best_size is not None:
            if best_val >= 0.75 and getattr(self._eng, "_detected_ui_scale", None) is None:
                self._eng._detected_ui_scale = best_s
            return (ox + best_loc[0], oy + best_loc[1], best_size[0], best_size[1])
        return None

    def click_rect(self, rect: Tuple[int, int, int, int], margin_ratio: float = 0.2) -> None:
        rx, ry, rw, rh = rect
        if abs(rw / max(1, rh) - (90 / 115)) < 0.15 and rh >= 80:
            mx = int(rw * 0.25)
            cx = random.randint(rx + mx, rx + rw - mx)
            cy = random.randint(ry + int(rh * 0.18), ry + int(rh * 0.52))
            self._eng.input_sim.click(cx, cy)
            return

        mx = int(rw * margin_ratio)
        my = int(rh * margin_ratio)
        cx = random.randint(rx + mx, rx + rw - mx)
        cy = random.randint(ry + my, ry + rh - my)
        self._eng.input_sim.click(cx, cy)

    def click_hud_harvest_button(self, hit: Tuple[int, int, int, int], frame_width: Optional[int] = None) -> None:
        rx, ry, rw, rh = hit
        if rw < 70:
            cx = rx + rw // 2 + random.randint(-6, 6)
            cy = ry + rh // 2 + random.randint(-6, 6)
        else:
            cx = rx + int(46 * rw / 90.0) + random.randint(-8, 8)
            cy = ry + int(38 * rh / 115.0) + random.randint(-8, 8)

        if frame_width and cx < int(frame_width * 0.40):
            self._eng._log(f"⚠️ [VÙNG CẤM AN TOÀN] Từ chối click nút Thu hoạch tại X={cx} vì nằm trong khu vực chat/joystick (X < 40%)!")
            return
        self._eng.input_sim.click(cx, cy)

    def click_hud_sell_button(self, hit: Tuple[int, int, int, int], frame_width: Optional[int] = None) -> None:
        rx, ry, rw, rh = hit
        if rw < 70:
            cx = rx + rw // 2 + random.randint(-6, 6)
            cy = ry + rh // 2 + random.randint(-6, 6)
        else:
            cx = rx + int(48 * rw / 90.0) + random.randint(-8, 8)
            cy = ry + int(42 * rh / 115.0) + random.randint(-8, 8)

        if frame_width and cx < int(frame_width * 0.40):
            self._eng._log(f"⚠️ [VÙNG CẤM AN TOÀN] Từ chối click nút Bán tại X={cx} vì nằm trong khu vực chat/joystick (X < 40%)!")
            return
        self._eng.input_sim.click(cx, cy)

    @staticmethod
    def has_blue_checkbox(roi_bgr: Optional[np.ndarray]) -> bool:
        if roi_bgr is None or roi_bgr.size == 0:
            return False
        hsv = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, np.array([95, 140, 140], dtype=np.uint8), np.array([125, 255, 255], dtype=np.uint8))
        nz = int(cv2.countNonZero(mask))
        area = roi_bgr.shape[0] * roi_bgr.shape[1]
        return nz >= max(25, int(area * 0.08))

    def is_harvest_window_showing_fruit(self, frame: np.ndarray, fruit_name: str) -> bool:
        in_window = (
            self.find_template(frame, "btn_loc", threshold=0.68) is not None
            or self.find_template(frame, "btn_thu_hoach", threshold=0.68) is not None
            or self.is_filter_empty(frame)
        )
        if not in_window:
            return False

        cards = self._eng.digit_reader.scan_cards(frame)
        if not cards:
            return self.is_filter_empty(frame)

        fruit_key = self.get_fruit_template_key(fruit_name)
        if not fruit_key or fruit_key not in self._eng._templates:
            return True

        tpl = self._eng._templates[fruit_key]
        res = cv2.matchTemplate(frame, tpl, cv2.TM_CCOEFF_NORMED)
        return bool(res.max() >= 0.44)

    def is_bag_full(self, frame: np.ndarray) -> bool:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return False
        fh, fw = frame.shape[:2]
        roi_toast = (int(fw * 0.15), int(fh * 0.05), int(fw * 0.70), int(fh * 0.50))
        return self.find_template(frame, "toast_day_tui", threshold=0.85, roi=roi_toast) is not None

    def find_quit_game_cancel_button(
        self, frame: np.ndarray, threshold: float = 0.70
    ) -> Optional[Tuple[int, int, int, int]]:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return None
        tpl = self._eng._templates.get("btn_khong_thoat")
        if tpl is None:
            return None

        fh, fw = frame.shape[:2]
        rx0, rx1 = int(fw * 0.20), int(fw * 0.80)
        ry0, ry1 = int(fh * 0.25), int(fh * 0.75)
        roi = frame[ry0:ry1, rx0:rx1]
        if roi.size == 0:
            return None

        base_s = fw / 1024.0
        scales = [base_s * factor for factor in (0.80, 0.90, 1.00, 1.10, 1.20)]

        gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if len(roi.shape) == 3 else roi
        gray_tpl = cv2.cvtColor(tpl, cv2.COLOR_BGR2GRAY) if len(tpl.shape) == 3 else tpl

        best_val = -1.0
        best_loc = None
        best_size = None

        for s in scales:
            tw = int(gray_tpl.shape[1] * s)
            th = int(gray_tpl.shape[0] * s)
            if tw >= gray_roi.shape[1] or th >= gray_roi.shape[0] or tw < 20 or th < 10:
                continue
            tpl_s = cv2.resize(gray_tpl, (tw, th), interpolation=cv2.INTER_AREA if s < 1.0 else cv2.INTER_LINEAR)
            res = cv2.matchTemplate(gray_roi, tpl_s, cv2.TM_CCOEFF_NORMED)
            _, max_v, _, max_l = cv2.minMaxLoc(res)
            if max_v > best_val:
                best_val = max_v
                best_loc = (rx0 + max_l[0], ry0 + max_l[1])
                best_size = (tw, th)
            if max_v >= 0.85:
                break

        if best_val >= threshold and best_loc is not None and best_size is not None:
            return (best_loc[0], best_loc[1], best_size[0], best_size[1])
        return None

    def dismiss_quit_game_dialog_if_present(self, frame: np.ndarray) -> bool:
        btn = self.find_quit_game_cancel_button(frame)
        if btn is not None:
            self._eng._log("🛡️ [CHẶN THOÁT GAME] Phát hiện bảng 'Bạn có chắc muốn thoát trò chơi không?'! Nhận diện và bấm 'Không, tôi muốn chơi thêm chút nữa.'...")
            self.click_rect(btn)
            time.sleep(0.5)
            return True
        return False

    def handle_space_prompt_if_present(self, frame: np.ndarray) -> bool:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return False

        tpl_c = self._eng._templates.get("prompt_space_cyan")
        tpl_ok = self._eng._templates.get("sell_ok_btn")
        tpl_s_ok = self._eng._templates.get("btn_space_ok")

        is_cyan_prompt = False
        fh, fw = frame.shape[:2]
        c_roi = frame[int(fh * 0.35):, int(fw * 0.15):int(fw * 0.85)]
        if c_roi.size > 0:
            if tpl_c is not None and cv2.matchTemplate(c_roi, tpl_c, cv2.TM_CCOEFF_NORMED).max() >= 0.78:
                is_cyan_prompt = True
            elif tpl_ok is not None and cv2.matchTemplate(c_roi, tpl_ok, cv2.TM_CCOEFF_NORMED).max() >= 0.75:
                is_cyan_prompt = True
            elif tpl_s_ok is not None and cv2.matchTemplate(c_roi, tpl_s_ok, cv2.TM_CCOEFF_NORMED).max() >= 0.78:
                is_cyan_prompt = True

        if not is_cyan_prompt:
            if tpl_c is not None and cv2.matchTemplate(frame, tpl_c, cv2.TM_CCOEFF_NORMED).max() >= 0.78:
                is_cyan_prompt = True
            elif tpl_ok is not None and cv2.matchTemplate(frame, tpl_ok, cv2.TM_CCOEFF_NORMED).max() >= 0.75:
                is_cyan_prompt = True

        if is_cyan_prompt:
            self._eng._log("⌨️ [SPACE PROMPT] Phát hiện bảng thông báo/nút Space [␣]! Bấm phím Space (né chuột 100%)...")
            self._eng._fixed_harvest_point = None
            self._eng._fixed_card_kg_pos = None
            self._eng.input_sim.press_key("space")
            time.sleep(0.4)
            return True

        is_harvest_window = self.find_template(frame, "btn_loc", threshold=0.70) is not None
        if not is_harvest_window:
            tpl_b = self._eng._templates.get("prompt_space_brown")
            if tpl_b is not None:
                roi_b = frame[int(fh * 0.60):, :]
                res_b = cv2.matchTemplate(roi_b, tpl_b, cv2.TM_CCOEFF_NORMED)
                if res_b.max() >= 0.76:
                    self._eng._log("⌨️ [SPACE PROMPT] Phát hiện bong bóng thoại có ký hiệu phím Space [␣] (nâu)! Bấm phím Space (né chuột 100%)...")
                    self._eng.input_sim.press_key("space")
                    time.sleep(0.4)
                    return True

        return False

    def is_filter_empty(self, frame: np.ndarray) -> bool:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return False
        fh, fw = frame.shape[:2]
        roi = (int(fw * 0.15), int(fh * 0.25), int(fw * 0.70), int(fh * 0.50))
        return self.find_template(frame, "tpl_het_trai_1080p", threshold=0.68, roi=roi) is not None

    def find_oliver_basket(self, frame: np.ndarray, threshold: float = 0.70) -> Optional[Tuple[int, int, int, int]]:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return None
        if self._eng._templates.get("oliver_basket") is None:
            return None

        if (
            self.find_template(frame, "btn_cai_dat_loc", threshold=0.65) is not None
            or self.find_template(frame, "chk_dot_bien", threshold=0.65) is not None
            or self.is_harvest_window_open(frame)
        ):
            return None

        fh, fw = frame.shape[:2]
        center_roi = (int(fw * 0.20), int(fh * 0.05), int(fw * 0.65), int(fh * 0.70))
        hit = self.find_template(frame, "oliver_basket", threshold=threshold, roi=center_roi)
        if not hit:
            hit = self.find_template(frame, "oliver_basket", threshold=threshold)
        if hit:
            bx, by, bw, bh = hit
            roi = frame[by : by + bh, bx : bx + bw]
            if roi.size > 0:
                gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY) if len(roi.shape) == 3 else roi
                if gray_roi.mean() >= 120:
                    return hit
        return None

    def _call_find_template(
        self,
        frame: np.ndarray,
        tpl_key: str,
        threshold: float = 0.80,
        roi: Optional[Tuple[int, int, int, int]] = None,
    ) -> Optional[Tuple[int, int, int, int]]:
        if "find_template" in self._eng.__dict__:
            return self._eng.find_template(frame, tpl_key, threshold=threshold, roi=roi)
        return self.find_template(frame, tpl_key, threshold=threshold, roi=roi)

    def _find_hud_button_adaptive(
        self,
        frame: np.ndarray,
        keys: Tuple[str, ...],
        threshold: float,
    ) -> Optional[Tuple[int, int, int, int]]:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return None

        fh, fw = frame.shape[:2]
        min_safe_x = int(fw * 0.40)
        hud_roi = (min_safe_x, int(fh * 0.01), int(fw * 0.59), int(fh * 0.95))
        safe_fallback_roi = (int(fw * 0.35), int(fh * 0.01), int(fw * 0.64), int(fh * 0.98))

        for roi in (hud_roi, safe_fallback_roi):
            for key in keys:
                hit = self._call_find_template(frame, key, threshold=threshold, roi=roi)
                if hit and (hit[0] + hit[2] // 2) >= min_safe_x:
                    return hit

        rx, ry, rw, rh = hud_roi
        rx0, ry0 = max(0, rx), max(0, ry)
        rx1, ry1 = min(fw, rx + rw), min(fh, ry + rh)
        if rx1 <= rx0 or ry1 <= ry0:
            return None
        gray_f = cv2.cvtColor(frame[ry0:ry1, rx0:rx1], cv2.COLOR_BGR2GRAY)
        base_s = fh / 1080.0
        extra_scales = sorted({
            round(s, 2)
            for s in (
                *(base_s * f for f in (0.75, 0.85, 0.92, 1.0, 1.08, 1.15, 1.25, 1.33, 1.35, 1.45)),
                1.0, 0.75, 0.70, 0.67, 0.53, 0.50,
            )
            if 0.35 <= s <= 2.5
        })
        relaxed_thresh = max(0.54, threshold - 0.16)

        best_val = 0.0
        best_rect: Optional[Tuple[int, int, int, int]] = None
        for key in keys:
            tpl = self._eng._templates.get(key)
            if tpl is None:
                continue
            gray_t = cv2.cvtColor(tpl, cv2.COLOR_BGR2GRAY) if len(tpl.shape) == 3 else tpl
            for s in extra_scales:
                tw, th = int(gray_t.shape[1] * s), int(gray_t.shape[0] * s)
                if gray_f.shape[0] >= th and gray_f.shape[1] >= tw and tw >= 8 and th >= 8:
                    scaled_t = cv2.resize(gray_t, (tw, th), interpolation=cv2.INTER_LINEAR)
                    res = cv2.matchTemplate(gray_f, scaled_t, cv2.TM_CCOEFF_NORMED)
                    _, v, _, l = cv2.minMaxLoc(res)
                    rect = (rx0 + l[0], ry0 + l[1], tw, th)
                    if v > best_val and (rect[0] + rect[2] // 2) >= min_safe_x:
                        best_val = v
                        best_rect = rect

        if best_val >= relaxed_thresh and best_rect is not None:
            return best_rect
        return None

    def find_hud_sell_button(self, frame: np.ndarray, threshold: float = 0.70) -> Optional[Tuple[int, int, int, int]]:
        return self._find_hud_button_adaptive(frame, ("core_b1_ban", "harvest_b1"), threshold)

    def find_hud_harvest_button(self, frame: np.ndarray, threshold: float = 0.70) -> Optional[Tuple[int, int, int, int]]:
        return self._find_hud_button_adaptive(frame, ("core_b2_harvest", "harvest_b2"), threshold)

    def find_filter_button(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return None

        fh, fw = frame.shape[:2]
        top_right_roi = (int(fw * 0.55), 0, int(fw * 0.45), int(fh * 0.40))
        hit = self.find_template(frame, "btn_loc", threshold=0.52, roi=top_right_roi)
        if hit:
            return hit
        hit = self.find_template(frame, "btn_loc", threshold=0.52)
        if hit:
            return hit

        if self.is_filter_modal_open(frame):
            return None

        close_hit = self.find_close_button(frame)
        if close_hit:
            cx, cy, _, _ = close_hit
            s = getattr(self._eng, "_detected_ui_scale", None) or (fh / 1080.0)
            lx = cx - int(190 * s)
            ly = cy + int(10 * s)
            lw = int(180 * s)
            lh = int(50 * s)
            if 0 <= lx and lx + lw <= fw and 0 <= ly and ly + lh <= fh:
                return (lx, ly, lw, lh)

        return None

    def find_tab_nong_san(self, frame: np.ndarray, threshold: float = 0.58) -> Optional[Tuple[int, int, int, int]]:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return None
        fh, fw = frame.shape[:2]
        roi_tab = (int(fw * 0.08), int(fh * 0.08), int(fw * 0.40), int(fh * 0.45))
        hit = self.find_template(frame, "tab_nong_san", threshold=threshold, roi=roi_tab)
        if hit is not None:
            return hit
        return self.find_template(frame, "tab_nong_san", threshold=threshold)

    def find_dot_bien(self, frame: np.ndarray, threshold: float = 0.55) -> Optional[Tuple[int, int, int, int]]:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return None
        fh, fw = frame.shape[:2]
        roi_chk = (int(fw * 0.08), int(fh * 0.50), int(fw * 0.55), int(fh * 0.45))
        hit = self.find_template(frame, "chk_dot_bien", threshold=threshold, roi=roi_chk)
        if hit is not None:
            return hit
        return self.find_template(frame, "chk_dot_bien", threshold=threshold)

    def is_filter_modal_open(self, frame: np.ndarray) -> bool:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return False
        fh, fw = frame.shape[:2]
        roi_apply = (int(fw * 0.20), int(fh * 0.55), int(fw * 0.60), int(fh * 0.43))
        if self.find_template(frame, "btn_cai_dat_loc", threshold=0.55, roi=roi_apply) is not None:
            return True
        roi_chk = (int(fw * 0.05), int(fh * 0.45), int(fw * 0.60), int(fh * 0.50))
        if self.find_template(frame, "chk_dot_bien", threshold=0.55, roi=roi_chk) is not None:
            return True
        return False

    def find_close_button(self, frame: np.ndarray, allow_fallback: bool = False) -> Optional[Tuple[int, int, int, int]]:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return None
        fh, fw = frame.shape[:2]
        top_right_roi = (int(fw * 0.55), 0, int(fw * 0.45), int(fh * 0.40))
        hit = self.find_template(frame, "btn_close_x", threshold=0.62, roi=top_right_roi)
        if hit:
            return hit
        hit = self.find_template(frame, "btn_close_x", threshold=0.62)
        if hit:
            return hit
        if allow_fallback:
            return (int(fw * 0.831), int(fh * 0.136), int(67 * (fh / 1080.0)), int(60 * (fh / 1080.0)))
        return None

    def is_harvest_window_open(self, frame: np.ndarray) -> bool:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return False

        fh, fw = frame.shape[:2]
        top_right_roi = (int(fw * 0.55), int(fh * 0.02), int(fw * 0.40), int(fh * 0.35))
        has_loc = self.find_template(frame, "btn_loc", threshold=0.52, roi=top_right_roi) is not None
        has_empty = self.is_filter_empty(frame)
        has_cards_btn = self.find_template(frame, "btn_thu_hoach", threshold=0.68) is not None

        if not (has_loc or has_empty or has_cards_btn):
            return False

        if self.is_filter_modal_open(frame):
            return False

        roi_shop = (int(fw * 0.40), int(fh * 0.70), int(fw * 0.40), int(fh * 0.25))
        if self.find_template(frame, "sell_chon_tu_dong", threshold=0.65, roi=roi_shop) is not None:
            return False

        return True

    def find_shop_coin_button(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return None

        fh, fw = frame.shape[:2]
        rx0, rx1 = int(fw * 0.60), fw
        ry0, ry1 = int(fh * 0.72), fh
        roi = (rx0, ry0, rx1 - rx0, ry1 - ry0)

        hit = self.find_template(frame, "sell_coin_btn", threshold=0.55, roi=roi)
        if hit:
            if self.has_shop_coin_badge(frame, hit):
                return hit
            tpl = self._eng._templates.get("sell_coin_btn")
            if tpl is not None:
                hx, hy, hw, hh = hit
                roi_c = frame[hy : hy + hh, hx : hx + hw]
                if roi_c.shape[:2] == tpl.shape[:2]:
                    r = cv2.matchTemplate(roi_c, tpl, cv2.TM_CCOEFF_NORMED)
                    if float(r.max()) >= 0.70:
                        return hit

        roi_img = frame[ry0:ry1, rx0:rx1]
        if roi_img.size > 0:
            hsv = cv2.cvtColor(roi_img, cv2.COLOR_BGR2HSV)
            mask = cv2.inRange(hsv, np.array([90, 120, 120]), np.array([115, 255, 255]))
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in contours:
                x, y, w, h = cv2.boundingRect(c)
                if w >= int(fw * 0.10) and h >= int(fh * 0.06) and (w / float(h)) >= 1.8:
                    btn_rect = (rx0 + x, ry0 + y, w, h)
                    if self.has_shop_coin_badge(frame, btn_rect):
                        return btn_rect

        return None

    def has_shop_coin_badge(self, frame: np.ndarray, coin_rect: Tuple[int, int, int, int]) -> bool:
        x, y, w, h = coin_rect
        fh, fw = frame.shape[:2]
        bx0 = x + int(w * 0.65)
        bx1 = min(fw, x + int(w * 1.15))
        by0 = max(0, y - int(h * 0.35))
        by1 = min(fh, y + int(h * 0.50))
        if by1 <= by0 or bx1 <= bx0:
            return False
        roi = frame[by0:by1, bx0:bx1]
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        m1 = cv2.inRange(hsv, np.array([0, 100, 100]), np.array([15, 255, 255]))
        m2 = cv2.inRange(hsv, np.array([165, 100, 100]), np.array([180, 255, 255]))
        return float(np.sum((m1 | m2) > 0)) > 15

    def find_shop_auto_select_button(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return None
        fh, fw = frame.shape[:2]
        roi_auto = (int(fw * 0.35), int(fh * 0.65), int(fw * 0.50), int(fh * 0.33))
        hit = self.find_template(frame, "sell_chon_tu_dong", threshold=0.50, roi=roi_auto)
        if hit is not None:
            return hit
        return self.find_template(frame, "sell_chon_tu_dong", threshold=0.50)

    def find_oliver_sell_option(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return None

        hit = self.find_template(frame, "oliver_sell_crops", threshold=0.62)
        if hit is not None:
            return hit

        hit = self.find_template(frame, "oliver_sell_crops_old", threshold=0.62)
        if hit is not None:
            return hit

        fh, fw = frame.shape[:2]
        roi_x0 = int(fw * 0.40)
        roi_y0 = int(fh * 0.30)
        roi_x1 = int(fw * 0.95)
        roi_y1 = int(fh * 0.85)
        roi = frame[roi_y0:roi_y1, roi_x0:roi_x1]
        if roi.size > 0:
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            mask = cv2.inRange(hsv, np.array([85, 35, 180]), np.array([105, 255, 255]))
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for cnt in contours:
                area = cv2.contourArea(cnt)
                if area > 5000:
                    x, y, w, h = cv2.boundingRect(cnt)
                    aspect = w / max(1, h)
                    if 4.0 <= aspect <= 8.5 and w > 200 and h > 30:
                        return (roi_x0 + x, roi_y0 + y, w, h)

        return None

    def is_shop_open(self, frame: np.ndarray) -> bool:
        if frame is None or not isinstance(frame, np.ndarray) or frame.size == 0:
            return False

        close_btn = self.find_close_button(frame)
        if not close_btn:
            return False

        if self.is_filter_modal_open(frame):
            return False

        if self.is_harvest_window_open(frame):
            return False

        if self.find_shop_auto_select_button(frame) is not None:
            return True
        if self.find_shop_coin_button(frame) is not None:
            return True

        return False

    def find_sell_confirm_button(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        fh, fw = frame.shape[:2]
        ry0, ry1 = int(fh * 0.60), int(fh * 0.85)
        rx0, rx1 = int(fw * 0.35), int(fw * 0.65)
        if ry1 <= fh and rx1 <= fw:
            roi = frame[ry0:ry1, rx0:rx1]
            hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
            mask = cv2.inRange(hsv, np.array([90, 120, 120]), np.array([115, 255, 255]))
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for c in contours:
                x, y, w, h = cv2.boundingRect(c)
                if w > 100 and h > 35:
                    return (rx0 + x, ry0 + y, w, h)
        return self.find_template(frame, "sell_confirm_btn", threshold=0.55)

    def find_high_tier_confirm_button(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        fh, fw = frame.shape[:2]
        ry0, ry1 = int(fh * 0.60), int(fh * 0.85)
        if ry1 > fh:
            return None

        rx_orange0, rx_orange1 = int(fw * 0.28), int(fw * 0.50)
        roi_orange = frame[ry0:ry1, rx_orange0:rx_orange1]
        hsv_orange = cv2.cvtColor(roi_orange, cv2.COLOR_BGR2HSV)
        mask_orange = cv2.inRange(hsv_orange, np.array([10, 140, 140]), np.array([25, 255, 255]))
        contours_o, _ = cv2.findContours(mask_orange, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        has_orange = any(cv2.boundingRect(c)[2] > 70 and cv2.boundingRect(c)[3] > 30 for c in contours_o)
        if not has_orange:
            return None

        rx_cyan0, rx_cyan1 = int(fw * 0.48), int(fw * 0.72)
        roi_cyan = frame[ry0:ry1, rx_cyan0:rx_cyan1]
        hsv_cyan = cv2.cvtColor(roi_cyan, cv2.COLOR_BGR2HSV)
        mask_cyan = cv2.inRange(hsv_cyan, np.array([90, 120, 120]), np.array([115, 255, 255]))
        contours_c, _ = cv2.findContours(mask_cyan, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in contours_c:
            x, y, w, h = cv2.boundingRect(c)
            if w > 80 and h > 30:
                return (rx_cyan0 + x, ry0 + y, w, h)

        return self.find_template(frame, "sell_confirm_high_tier", threshold=0.68)

    def get_scrollbar_info(self, frame: np.ndarray) -> Tuple[float, float, bool]:
        fh, fw = frame.shape[:2]
        rx0, rx1 = int(fw * (1625 / 1920)), int(fw * (1655 / 1920))
        ry0, ry1 = int(fh * (235 / 1080)), int(fh * (850 / 1080))
        if ry1 > fh or rx1 > fw:
            return 1.0, 1.0, True

        crop = frame[ry0:ry1, rx0:rx1]
        if crop.size == 0:
            return 1.0, 1.0, True

        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        w_crop = crop.shape[1]
        cx0, cx1 = int(w_crop * 0.35), int(w_crop * 0.65)
        sb_center = gray[:, cx0:cx1].mean(axis=1)

        is_thumb = sb_center > 225
        thumb_idx = np.where(is_thumb)[0]
        if len(thumb_idx) == 0:
            return 1.0, 1.0, True

        t_bottom = thumb_idx.max() / float(len(sb_center))
        thumb_height_ratio = (thumb_idx.max() - thumb_idx.min()) / float(len(sb_center))
        is_at_bottom = bool(t_bottom >= 0.95)
        return thumb_height_ratio, t_bottom, is_at_bottom

    def count_sellable_crops_in_shop(self, frame: np.ndarray) -> int:
        fh, fw = frame.shape[:2]
        rx = int(fw * (780 / 1920))
        ry = int(fh * (240 / 1080))
        rw = int(fw * (860 / 1920))
        rh = int(fh * (520 / 1080))
        if ry + rh > fh or rx + rw > fw or rw <= 0 or rh <= 0:
            return 0

        grid = frame[ry : ry + rh, rx : rx + rw]
        gray = cv2.cvtColor(grid, cv2.COLOR_BGR2GRAY)
        mask = (gray > 240).astype(np.uint8) * 255
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        min_w = int(100 * (fw / 1920))
        min_h = int(120 * (fh / 1080))

        sellable = 0
        for cnt in contours:
            x, y, w, h = cv2.boundingRect(cnt)
            if w > min_w and h > min_h:
                lock_w = int(50 * (fw / 1920))
                lock_h = int(50 * (fh / 1080))
                lock_roi = gray[y : min(y + lock_h, grid.shape[0]), x : min(x + lock_w, grid.shape[1])]
                dark_pixels = (lock_roi < 175).sum()
                area = max(1, lock_roi.shape[0] * lock_roi.shape[1])
                is_locked = (dark_pixels / float(area)) > 0.008
                if not is_locked:
                    sellable += 1

        return sellable