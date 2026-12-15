"""Locked-slot crop harvesting, active settlement guard, scrolling, and Category A/B loops."""
from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING, List, Optional, Tuple

import cv2
import numpy as np

from core.digit_reader import HarvestCard
from core.farm.models import FarmState

if TYPE_CHECKING:
    from core.farm.engine import FarmEngine


class CropHarvesterService:
    """Executes Category A (OCR weight threshold) and Category B (rapid batch) harvest routines."""

    def __init__(self, engine: "FarmEngine") -> None:
        self._eng = engine

    @staticmethod
    def has_harvest_button_near(frame: np.ndarray, pt: Tuple[int, int]) -> bool:
        cx, cy = pt
        fh, fw = frame.shape[:2]
        r = 30
        x0, x1 = max(0, cx - r), min(fw, cx + r)
        y0, y1 = max(0, cy - r), min(fh, cy + r)
        roi = frame[y0:y1, x0:x1]
        if roi.size == 0:
            return False
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, np.array([90, 100, 100]), np.array([115, 255, 255]))
        return float(np.mean(mask > 0)) >= 0.15

    def wait_for_card_shift(self, pt: Tuple[int, int], pre_frame: np.ndarray) -> np.ndarray:
        eng = self._eng
        if (
            not hasattr(eng, "capturer")
            or eng.capturer is None
            or pre_frame is None
            or not isinstance(pre_frame, np.ndarray)
            or pre_frame.size == 0
        ):
            time.sleep(max(getattr(eng.cfg_mgr, "shift_delay_s", 0.20), 0.15))
            return pre_frame

        cx, cy = pt
        fh, fw = pre_frame.shape[:2]
        x0, x1 = max(0, cx - 35), min(fw, cx + 35)
        y0, y1 = max(0, cy - 20), min(fh, cy + 20)
        crop = pre_frame[y0:y1, x0:x1]
        if crop.size == 0 or crop.shape[0] < 2 or crop.shape[1] < 2:
            time.sleep(0.05)
            return pre_frame

        pre_roi = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        deadline = time.time() + 0.55
        time.sleep(0.12)

        last_f = pre_frame
        while time.time() < deadline:
            cap_res = eng.capturer.capture(None)
            f_cur = cap_res[0] if (isinstance(cap_res, tuple) and len(cap_res) > 0) else cap_res
            if f_cur is None or not isinstance(f_cur, np.ndarray) or f_cur.size == 0:
                time.sleep(0.04)
                continue
            cur_crop = f_cur[y0:y1, x0:x1]
            if cur_crop.size == 0 or cur_crop.shape != crop.shape:
                time.sleep(0.04)
                continue
            cur_roi = cv2.cvtColor(cur_crop, cv2.COLOR_BGR2GRAY)
            diff = float(np.mean(cv2.absdiff(cur_roi, pre_roi)))
            last_f = f_cur
            if diff > 12.0:
                time.sleep(0.08)
                cap_fin = eng.capturer.capture(None)
                f_settled = cap_fin[0] if (isinstance(cap_fin, tuple) and len(cap_fin) > 0) else cap_fin
                if f_settled is not None and isinstance(f_settled, np.ndarray) and f_settled.size > 0:
                    return f_settled
                return last_f
            time.sleep(0.04)

        return last_f

    @staticmethod
    def group_cards_by_row(cards: List[HarvestCard]) -> List[List[HarvestCard]]:
        rows: List[List[HarvestCard]] = []
        for c in cards:
            placed = False
            for r in rows:
                if abs(r[0].btn_y - c.btn_y) < 25:
                    r.append(c)
                    placed = True
                    break
            if not placed:
                rows.append([c])
        return sorted(rows, key=lambda r: r[0].btn_y)

    def align_boundary_row_to_top(self, frame: np.ndarray, max_kg: float) -> Tuple[np.ndarray, bool]:
        eng = self._eng
        cards = eng.digit_reader.scan_cards(frame)
        rows = self.group_cards_by_row(cards)
        if not rows or len(rows) < 2:
            return frame, False

        row1_y = rows[0][0].btn_y
        boundary_idx = None
        for idx in range(len(rows) - 1, -1, -1):
            if any(0.0 < c.weight < max_kg for c in rows[idx]):
                boundary_idx = idx

        if boundary_idx is not None and boundary_idx > 0:
            has_heavy_above = any(any(c.weight >= max_kg for c in rows[i]) for i in range(boundary_idx))
            if has_heavy_above:
                boundary_y = rows[boundary_idx][0].btn_y
                raw_dy = boundary_y - row1_y
                calibrated_dy = int(raw_dy * 0.72)
                if calibrated_dy > 20:
                    eng._log(
                        f"📜 [CĂN CHỈNH RANH GIỚI] Thấy quả lớn ở phía trên và quả nhỏ bắt đầu ở Hàng {boundary_idx + 1} (Y={boundary_y}). Đang lướt chuẩn xác đưa dòng ranh giới lên Hàng 1 (dy={calibrated_dy}px)..."
                    )
                    eng.scroll_harvest_list_down(frame, dy=calibrated_dy)
                    eng._did_scroll_boundary = True
                    time.sleep(0.30)
                    cap_res = eng.capturer.capture(None) if hasattr(eng, "capturer") and eng.capturer else None
                    f_aligned = (
                        cap_res[0]
                        if (isinstance(cap_res, tuple) and len(cap_res) > 0 and cap_res[0] is not None)
                        else frame
                    )
                    return f_aligned, True

        return frame, False

    def can_harvest_list_scroll(self, cards: List[HarvestCard], frame: np.ndarray) -> bool:
        if not cards:
            return False

        thumb_ratio, bottom_ratio, is_at_bottom = self._eng.get_scrollbar_info(frame)
        if is_at_bottom and bottom_ratio >= 0.95 and thumb_ratio < 0.85:
            return False

        if len(cards) < 6:
            return False

        if len(cards) % 2 != 0:
            return False

        return True

    def scroll_harvest_list_up(self, frame: np.ndarray, dy: Optional[int] = None) -> bool:
        eng = self._eng
        fh, fw = frame.shape[:2]
        if dy is not None and dy > 0:
            drag_x = int(fw * (400 / 1920))
            y0 = int(fh * (350 / 1080))
            y1 = min(int(fh * 0.85), y0 + dy)
            eng.input_sim.drag(drag_x, y0, drag_x, y1, duration_s=0.35, steps=20)
        else:
            rx = int(fw * random.uniform(0.18, 0.28))
            ry = int(fh * random.uniform(0.40, 0.65))
            eng.input_sim.move_to(rx, ry, human_curve=False)
            time.sleep(0.04)
            for _ in range(2):
                notches = random.randint(2, 3)
                eng.input_sim.scroll(delta=120 * notches)
                time.sleep(0.08)
        time.sleep(0.25)
        return True

    def scroll_harvest_list_down(self, frame: np.ndarray, dy: Optional[int] = None) -> bool:
        eng = self._eng
        fh, fw = frame.shape[:2]
        cards_before = eng.digit_reader.scan_cards(frame)
        sig_before = [(round(c.weight, 2), getattr(c, "kg_y", 0)) for c in cards_before]

        if dy is not None and dy > 0:
            drag_x = int(fw * (400 / 1920))
            y0 = int(fh * (680 / 1080))
            y1 = max(int(fh * 0.15), y0 - dy)
            eng.input_sim.drag(drag_x, y0, drag_x, y1, duration_s=0.35, steps=20)
        else:
            rx = int(fw * random.uniform(0.18, 0.28))
            ry = int(fh * random.uniform(0.40, 0.65))
            eng.input_sim.move_to(rx, ry, human_curve=False)
            time.sleep(0.04)
            notches = random.randint(2, 3)
            eng.input_sim.scroll(delta=-120 * notches)

        time.sleep(0.25)

        cap_res = eng.capturer.capture(None) if hasattr(eng, "capturer") and eng.capturer else None
        new_frame = (
            cap_res[0]
            if (isinstance(cap_res, tuple) and len(cap_res) > 0 and cap_res[0] is not None)
            else frame
        )
        cards_after = eng.digit_reader.scan_cards(new_frame)
        sig_after = [(round(c.weight, 2), getattr(c, "kg_y", 0)) for c in cards_after]

        if not sig_before and not sig_after:
            return False

        return sig_before != sig_after

    def execute_harvest_round(self, frame: np.ndarray, max_kg: float) -> Tuple[bool, bool]:
        eng = self._eng
        if eng.is_filter_empty(frame):
            eng._fixed_harvest_point = None
            return False, False

        if eng._fixed_harvest_point is not None:
            cx, cy = eng._fixed_harvest_point
            if not self.has_harvest_button_near(frame, (cx, cy)):
                time.sleep(0.12)
                cap_conf = eng.capturer.capture(None) if hasattr(eng, "capturer") and eng.capturer else None
                f_confirm = (
                    cap_conf[0]
                    if (isinstance(cap_conf, tuple) and len(cap_conf) > 0 and cap_conf[0] is not None)
                    else frame
                )
                if not self.has_harvest_button_near(f_confirm, (cx, cy)):
                    eng._log(f"ℹ️ [HẾT QUẢ TẠI Ô] Ô thu hoạch cố định ({cx}, {cy}) đã hết quả (trở thành khoảng trắng)! Chọn vị trí khác...")
                    eng._fixed_harvest_point = None
                    eng._fixed_card_kg_pos = None
                    eng._fixed_point_unsettled_count = 0

            if eng._fixed_harvest_point is not None:
                card_weight = None
                card_index = getattr(eng, "_fixed_card_index", 1)

                if getattr(eng, "_fixed_card_kg_pos", None) is not None:
                    kg_x, kg_y = eng._fixed_card_kg_pos
                    card_weight = eng.digit_reader.read_weight_at_pos(frame, kg_x, kg_y)

                if card_weight is None or card_weight >= 9000.0:
                    cards = eng.digit_reader.scan_cards(frame)
                    under = [c for c in cards if c.btn_x <= cx <= c.btn_x + c.btn_w and c.btn_y <= cy <= c.btn_y + c.btn_h]
                    if under:
                        card = under[0]
                        card_weight = card.weight
                        card_index = getattr(card, "card_index", 1)
                        if getattr(card, "kg_x", None) is not None and getattr(card, "kg_y", None) is not None:
                            eng._fixed_card_kg_pos = (card.kg_x, card.kg_y)
                        else:
                            eng._fixed_card_kg_pos = None
                        eng._fixed_card_index = card_index
                    else:
                        card_weight = 9999.0

                if 0.0 < card_weight < max_kg:
                    eng._fixed_point_unsettled_count = 0
                    eng._log(f"🧺 [THU HOẠCH CỐ ĐỊNH] Đang thu ô #{card_index}: {card_weight:.2f}kg (< {max_kg:.2f}kg) tại ({cx}, {cy})...")
                    eng.input_sim.click(cx, cy, hold_min_ms=20, hold_max_ms=40)
                    eng.stats["harvested_count"] += 1

                    f_settled = self.wait_for_card_shift((cx, cy), frame)
                    eng._last_settled_frame = f_settled

                    if getattr(eng, "_fixed_card_kg_pos", None) is not None:
                        kx, ky = eng._fixed_card_kg_pos
                        shifted_w = eng.digit_reader.read_weight_at_pos(f_settled, kx, ky)
                        if shifted_w >= max_kg and shifted_w < 9000.0:
                            eng._log(
                                f"🛡️ [VETO BẢO VỆ TUYỆT ĐỐI] Quả vừa dồn vào ô ({cx},{cy}) là {shifted_w:.2f}kg >= {max_kg:.2f}kg! VETO, hủy ô cố định bảo vệ quả lớn!"
                            )
                            eng._fixed_harvest_point = None
                            eng._fixed_card_kg_pos = None

                    return True, False
                if card_weight >= max_kg and card_weight < 9000.0:
                    eng._log(
                        f"🛡️ [VETO BẢO VỆ TUYỆT ĐỐI] Quả dồn vào ô ({cx},{cy}) là {card_weight:.2f}kg >= {max_kg:.2f}kg! Hủy click bảo vệ quả lớn, chuyển sang nút khác..."
                    )
                    eng._fixed_harvest_point = None
                    eng._fixed_card_kg_pos = None
                    eng._fixed_point_unsettled_count = 0
                else:
                    eng._fixed_point_unsettled_count = getattr(eng, "_fixed_point_unsettled_count", 0) + 1
                    if eng._fixed_point_unsettled_count >= 3:
                        eng._log(f"🛡️ [BẢO VỆ AN TOÀN] Ô cố định ({cx},{cy}) không thể xác định số kg an toàn! Đổi sang vị trí khác để tránh thu nhầm...")
                        eng._fixed_harvest_point = None
                        eng._fixed_card_kg_pos = None
                        eng._fixed_point_unsettled_count = 0
                    else:
                        time.sleep(0.08)
                        return False, False

        f_aligned, aligned = self.align_boundary_row_to_top(frame, max_kg)
        if aligned:
            frame = f_aligned
            eng._last_settled_frame = f_aligned

        cards = eng.digit_reader.scan_cards(frame)
        if not cards:
            eng._fixed_harvest_point = None
            return False, True

        rows = self.group_cards_by_row(cards)
        eligible = [c for c in cards if 0.0 < c.weight < max_kg and not c.is_clipped]

        if eligible:
            row2_cards = [c for c in rows[1] if 0.0 < c.weight < max_kg and not c.is_clipped] if len(rows) >= 2 else []
            row3_cards = [c for c in rows[2] if 0.0 < c.weight < max_kg and not c.is_clipped] if len(rows) >= 3 else []

            if row2_cards:
                target = random.choice(row2_cards)
            elif row3_cards:
                target = random.choice(row3_cards)
            else:
                row1_has_heavy = any(c.weight >= max_kg for c in rows[0]) if rows else False
                safe_other = [c for c in eligible if not (row1_has_heavy and abs(c.btn_y - rows[0][0].btn_y) < 25)]
                target = random.choice(safe_other) if safe_other else random.choice(eligible)

            cx, cy = target.get_click_point()
            eng._fixed_harvest_point = (cx, cy)
            if getattr(target, "kg_x", None) is not None and getattr(target, "kg_y", None) is not None:
                eng._fixed_card_kg_pos = (target.kg_x, target.kg_y)
            else:
                eng._fixed_card_kg_pos = None
            t_idx = getattr(target, "card_index", 1)
            eng._fixed_card_index = t_idx
            eng._log(f"🎯 [CỐ ĐỊNH NÚT AN TOÀN] Đã chọn ô #{t_idx} ({target.weight:.2f}kg, Y={cy}) tại ({cx}, {cy}) ở Hàng an toàn để thu hoạch liên tục...")
            eng.input_sim.click(cx, cy, hold_min_ms=20, hold_max_ms=40)
            eng.stats["harvested_count"] += 1

            f_settled = self.wait_for_card_shift((cx, cy), frame)
            eng._last_settled_frame = f_settled
            return True, False

        eng._fixed_harvest_point = None
        eng.stats["skipped_heavy_count"] += len(cards)
        can_scroll = eng.can_harvest_list_scroll(cards, frame)
        _, bottom_ratio, is_at_bottom = eng.get_scrollbar_info(frame)
        if not is_at_bottom and bottom_ratio < 0.88:
            can_scroll = True
        return False, can_scroll

    def execute_fast_harvest_round(self, frame: np.ndarray) -> Tuple[bool, bool]:
        eng = self._eng
        if eng.is_filter_empty(frame):
            eng._fixed_harvest_point = None
            return False, False

        cards = eng.digit_reader.scan_cards(frame)
        actionable_cards = [c for c in cards if not c.is_clipped]

        if eng._fixed_harvest_point is not None:
            cx, cy = eng._fixed_harvest_point
            under = [c for c in actionable_cards if c.btn_x <= cx <= c.btn_x + c.btn_w and c.btn_y <= cy <= c.btn_y + c.btn_h]
            if not under:
                eng._log("ℹ️ [ĐỔI VỊ TRÍ TỰ DO] Vị trí ô thu hoạch cũ đã trống (khoảng trắng). Đang chọn random nút khác...")
                eng._fixed_harvest_point = None
            else:
                target = under[0]
                eng._log(f"⚡ [THU HOẠCH TỰ DO] Thu ô #{target.card_index} tại ({cx}, {cy})...")
                eng.input_sim.click(cx, cy, hold_min_ms=25, hold_max_ms=45)
                eng.stats["harvested_count"] += 1
                f_settled = self.wait_for_card_shift((cx, cy), frame)
                eng._last_settled_frame = f_settled
                if not self.has_harvest_button_near(f_settled, (cx, cy)):
                    eng._fixed_harvest_point = None
                return True, False

        if actionable_cards:
            target = random.choice(actionable_cards)
            cx, cy = target.get_click_point()
            eng._fixed_harvest_point = (cx, cy)
            eng._log(f"🎯 [CỐ ĐỊNH NÚT TỰ DO] Đã random chọn ô #{target.card_index} tại ({cx}, {cy}) để thu hoạch liên tục...")
            eng.input_sim.click(cx, cy, hold_min_ms=25, hold_max_ms=45)
            eng.stats["harvested_count"] += 1
            f_settled = self.wait_for_card_shift((cx, cy), frame)
            eng._last_settled_frame = f_settled
            if not self.has_harvest_button_near(f_settled, (cx, cy)):
                eng._fixed_harvest_point = None
            return True, False

        tpl = eng._templates.get("btn_thu_hoach")
        if tpl is not None:
            fh = frame.shape[0]
            s = getattr(eng, "_detected_ui_scale", None) or (fh / 1080.0)
            tw = max(10, int(tpl.shape[1] * s))
            th = max(10, int(tpl.shape[0] * s))
            scaled_btn = cv2.resize(tpl, (tw, th), interpolation=cv2.INTER_LINEAR) if abs(s - 1.0) > 0.05 else tpl
            res = cv2.matchTemplate(frame, scaled_btn, cv2.TM_CCOEFF_NORMED)
            locs = np.where(res >= 0.75)
            hits = []
            for pt in zip(*locs[::-1]):
                if not any(abs(pt[0] - p[0]) < 15 and abs(pt[1] - p[1]) < 15 for p in hits):
                    hits.append(pt)
            if hits:
                target_pt = random.choice(hits)
                bx, by = target_pt[0], target_pt[1]
                rx = random.randint(bx + int(tw * 0.15), bx + int(tw * 0.85))
                ry = random.randint(by + int(th * 0.15), by + int(th * 0.85))
                eng._fixed_harvest_point = (rx, ry)
                eng.input_sim.click(rx, ry, hold_min_ms=25, hold_max_ms=45)
                eng.stats["harvested_count"] += 1
                eng._log(f"⚡ [THU HOẠCH TỰ DO] Cố định nút tại ({rx}, {ry})...")
                time.sleep(max(eng.cfg_mgr.shift_delay_s, 0.20))
                return True, False

        eng._fixed_harvest_point = None
        return False, True

    def harvest_single_fruit(self, fruit_name: str, max_kg: float, exclude_mutation: bool = True) -> None:
        eng = self._eng
        filter_done = False
        stuck_scrolls = 0
        total_scrolls = 0
        last_wait_log = 0.0
        step1_start_time = time.time()
        eng._fixed_harvest_point = None

        while not eng._stop_event:
            if eng._pause_event:
                time.sleep(0.2)
                continue

            try:
                frame, _ = eng.capturer.capture(None)

                if eng.dismiss_quit_game_dialog_if_present(frame):
                    time.sleep(0.4)
                    continue

                if eng.handle_space_prompt_if_present(frame):
                    time.sleep(0.4)
                    continue

                if eng.is_shop_open(frame):
                    coin_btn = eng.find_shop_coin_button(frame)
                    if coin_btn and getattr(eng, "_bag_is_full", False):
                        eng._log("💰 [ƯU TIÊN MÀN HÌNH] Cửa hàng đang mở và còn nông sản cần bán! Bán tiếp...")
                        eng.step_sell_cycle()
                    else:
                        eng._log("🚪 [ƯU TIÊN MÀN HÌNH] Cửa hàng vẫn đang mở nhưng đã bán xong/cần thu hoạch! Đóng cửa hàng...")
                        close_btn = eng.find_close_button(frame)
                        if close_btn:
                            eng.click_rect(close_btn)
                        else:
                            eng.input_sim.press_key("esc")
                        time.sleep(0.6)
                    continue

                btn_crops_opt = eng.find_oliver_sell_option(frame)
                if btn_crops_opt is not None:
                    if getattr(eng, "_bag_is_full", False):
                        eng._log("💰 [ƯU TIÊN MÀN HÌNH] Thấy bảng lựa chọn của Oliver và túi đầy! Bấm 'Bán nông sản'...")
                        eng.click_rect(btn_crops_opt)
                        time.sleep(1.0)
                    else:
                        eng._log("🚪 [ƯU TIÊN MÀN HÌNH] Thấy menu đối thoại của Oliver nhưng đang cần thu hoạch! Bấm ESC đóng thoại...")
                        eng.input_sim.press_key("esc")
                        time.sleep(0.6)
                    continue

                if eng.is_bag_full(frame) or getattr(eng, "_bag_is_full", False):
                    eng._bag_is_full = True
                    eng._set_state(FarmState.SELLING)
                    eng._log("🛑 [ĐẦY TÚI] Túi đồ đang đầy! Chuyển sang quy trình bán tại NPC Oliver...")

                    garden_has_more = True
                    if eng.is_harvest_window_open(frame):
                        if eng.is_filter_empty(frame):
                            garden_has_more = False
                        else:
                            cards = eng.digit_reader.scan_cards(frame)
                            visible_eligible = [
                                c
                                for c in cards
                                if 0.0 < getattr(c, "weight", 0.0) < max_kg and not getattr(c, "is_clipped", False)
                            ]
                            _, bottom_ratio, is_at_bottom = eng.get_scrollbar_info(frame)
                            if not visible_eligible and (is_at_bottom or bottom_ratio >= 0.95):
                                garden_has_more = False
                        eng.close_harvest_window()

                    sold = eng.step_sell_cycle()
                    if sold:
                        eng._bag_is_full = False
                        if not garden_has_more:
                            eng._log(f"🏁 [ĐÃ HẾT QUẢ THU] Trước khi xả túi, vườn đã hết sạch quả < {max_kg:.2f}kg! Hoàn tất.")
                            break
                        eng._log("🔄 [QUAY LẠI VƯỜN] Đã xả trống túi đồ và vườn vẫn còn quả! Mở lại bảng thu hoạch để tiếp tục thu...")
                        filter_done = False
                        stuck_scrolls = 0
                        total_scrolls = 0
                        eng._fixed_harvest_point = None
                        step1_start_time = None
                    time.sleep(1.0)
                    continue

                if eng.is_filter_modal_open(frame):
                    eng._set_state(FarmState.APPLYING_FILTER)
                    if eng.step_setup_filter(frame, fruit_name, exclude_mutation=exclude_mutation):
                        filter_done = True
                    time.sleep(0.5)
                    continue

                if eng.is_harvest_window_open(frame):
                    if not filter_done:
                        eng._set_state(FarmState.APPLYING_FILTER)
                        btn_loc = eng.find_filter_button(frame)
                        if btn_loc:
                            eng._log(f"🔍 [BẢNG VƯỜN] Đang mở bảng thu hoạch! Bấm nút 'Lọc' để cấu hình quả '{fruit_name}'...")
                            eng.click_rect(btn_loc)
                            time.sleep(0.8)
                        else:
                            now = time.time()
                            if now - last_wait_log > 3.0:
                                last_wait_log = now
                                eng._log("⏳ [BẢNG VƯỜN] Đang tìm nút 'Lọc' trên bảng nông trại...")
                        continue

                    eng._set_state(FarmState.HARVESTING)
                    if eng.is_filter_empty(frame):
                        eng._log(f"🏁 [HẾT QUẢ] Đã thu hết toàn bộ trái phù hợp cho quả '{fruit_name}'!")
                        break

                    rapid_active = True
                    while rapid_active and not eng._stop_event:
                        if eng.dismiss_quit_game_dialog_if_present(frame):
                            eng._fixed_harvest_point = None
                            eng._fixed_card_kg_pos = None
                            break

                        if eng.handle_space_prompt_if_present(frame):
                            eng._fixed_harvest_point = None
                            eng._fixed_card_kg_pos = None
                            time.sleep(0.3)
                            frame, _ = eng.capturer.capture(None)
                            continue

                        if not eng.is_harvest_window_open(frame):
                            eng._fixed_harvest_point = None
                            eng._fixed_card_kg_pos = None
                            break

                        if eng.is_bag_full(frame):
                            eng._bag_is_full = True
                            eng._log("🛑 [ĐẦY TÚI] Phát hiện thông báo đầy túi trong lúc thu hoạch!")
                            break

                        if eng.is_filter_empty(frame):
                            eng._log(f"🏁 [HẾT QUẢ] Đã thu hết toàn bộ trái phù hợp cho quả '{fruit_name}'!")
                            break

                        harvested, should_scroll = eng.execute_harvest_round(frame, max_kg)
                        if harvested:
                            stuck_scrolls = 0
                            total_scrolls = 0
                            if getattr(eng, "_last_settled_frame", None) is not None:
                                frame = eng._last_settled_frame
                                eng._last_settled_frame = None
                            else:
                                frame, _ = eng.capturer.capture(None)
                            continue
                        if eng._fixed_harvest_point is not None:
                            time.sleep(0.08)
                            frame, _ = eng.capturer.capture(None)
                            continue
                        rapid_active = False

                    if eng._bag_is_full or eng.is_filter_empty(frame):
                        continue

                    if not eng.is_harvest_window_open(frame):
                        eng._log(
                            f"🔄 [TỰ ĐỘNG KHÔI PHỤC] Đang thu dở quả '{fruit_name}' nhưng bảng thu hoạch bị đóng ngoài ý muốn! Mở lại bảng để tiếp tục..."
                        )
                        filter_done = False
                        eng._fixed_harvest_point = None
                        eng._fixed_card_kg_pos = None
                        continue

                    _, bottom_ratio, is_at_bottom = eng.get_scrollbar_info(frame)
                    if not should_scroll:
                        if getattr(eng, "_did_scroll_boundary", False):
                            eng._did_scroll_boundary = False
                            eng._log("🔍 [VÉT QUẢ ĐỈNH DANH SÁCH] Kiểm tra lại phần trên danh sách để thu nốt quả nhỏ còn sót...")
                            eng.scroll_harvest_list_up(frame)
                            time.sleep(0.35)
                            f_top, _ = eng.capturer.capture(None)
                            cards_top = eng.digit_reader.scan_cards(f_top)
                            remaining_top = [c for c in cards_top if 0.0 < c.weight < max_kg and not c.is_clipped]
                            if remaining_top:
                                eng._log(f"🌾 [CÒN SÓT {len(remaining_top)} QUẢ] Phát hiện {len(remaining_top)} quả hợp lệ ở phần trên! Tiếp tục thu hoạch...")
                                frame = f_top
                                continue

                        eng._log(f"🏁 [HẾT QUẢ THU] Tất cả quả hiển thị đều >= {max_kg:.2f}kg và danh sách không thể cuộn thêm. Dừng ngay, 0 lần kéo chuột thừa!")
                        break

                    cards = eng.digit_reader.scan_cards(frame)
                    if not eng.can_harvest_list_scroll(cards, frame):
                        eng._log(f"🏁 [HẾT QUẢ THU] Bảng không đủ quả để cuộn (chỉ có {len(cards)} thẻ). Kết thúc quả '{fruit_name}'!")
                        break

                    total_scrolls += 1
                    if total_scrolls > 40:
                        eng._log(f"🏁 [XONG QUẢ] Đã đạt giới hạn quét tối đa (40 lần cuộn)! Kết thúc quả '{fruit_name}'.")
                        break

                    eng._log(f"📜 [CUỘN TRANG] Đang cuộn nhẹ xuống tìm quả nhỏ hơn... (Thanh cuộn: {bottom_ratio * 100:.0f}%, Lần {total_scrolls})")
                    scrolled = eng.scroll_harvest_list_down(frame)
                    eng._fixed_harvest_point = None
                    eng._fixed_card_kg_pos = None
                    if not scrolled or is_at_bottom:
                        stuck_scrolls += 1
                        if stuck_scrolls >= 2:
                            time.sleep(0.4)
                            f_last, _ = eng.capturer.capture(None)
                            last_cards = eng.digit_reader.scan_cards(f_last)
                            fh_last = f_last.shape[0]
                            remaining = [
                                c
                                for c in last_cards
                                if 0.0 < c.weight < max_kg and (c.btn_y + 40 <= int(fh_last * 0.785))
                            ]
                            if remaining:
                                eng._log(f"🌾 [ĐÁY BẢNG NHƯNG CÒN QUẢ] Còn {len(remaining)} quả hợp lệ (< {max_kg:.2f}kg) ở đáy danh sách! Thu hoạch nốt trước khi kết thúc...")
                                stuck_scrolls = 0
                                continue
                            eng._log(f"🏁 [ĐÁY DANH SÁCH] Đã cuộn đến đáy bảng nông sản (thanh cuộn chạm đáy)! Tất cả các quả còn lại đều >= {max_kg:.2f}kg.")
                            break
                    else:
                        stuck_scrolls = 0
                    continue

                now = time.time()
                if step1_start_time is None:
                    step1_start_time = now
                elif now - step1_start_time > getattr(eng, "step1_timeout_s", 25.0):
                    if getattr(eng, "audit_logger", None) is not None:
                        eng.audit_logger.capture_snapshot("farm", frame, reason="step1_hud_timeout", extra={"fruit": fruit_name})
                    eng._log("❌ [QUÁ THỜI GIAN] Sau 20s không tìm thấy nút 'Bán' hoặc ông Oliver trên màn hình!")
                    eng._log("💡 [HƯỚNG DẪN KHẮC PHỤC] Hãy kiểm tra: 1) Game có đang mở ở màn hình chính hay không. 2) Đảm bảo độ phân giải 1080p và không bị che khuất. 3) Đảm bảo ngôn ngữ game là Tiếng Việt.")
                    eng.stop()
                    break

                opened = eng.step_open_harvest_window(frame)
                if opened:
                    step1_start_time = None
                else:
                    time.sleep(0.3)
                continue

            except Exception as e:
                if getattr(eng, "audit_logger", None) is not None:
                    eng.audit_logger.log_exception("farm", f"Unhandled exception harvesting '{fruit_name}'", e)
                eng._log(f"⚠️ [LỖI NGOẠI LỆ] {e}")
                time.sleep(1.0)

    def harvest_multi_fruits_fast(self, fruit_names: List[str], exclude_mutation: bool = True) -> None:
        eng = self._eng
        filter_done = False
        stuck_scrolls = 0
        total_scrolls = 0
        last_wait_log = 0.0
        eng._fixed_harvest_point = None
        step1_start_time = time.time()

        while not eng._stop_event:
            if eng._pause_event:
                time.sleep(0.2)
                continue

            try:
                frame, _ = eng.capturer.capture(None)

                if eng.handle_space_prompt_if_present(frame):
                    time.sleep(0.5)
                    continue

                if eng.is_shop_open(frame):
                    coin_btn = eng.find_shop_coin_button(frame)
                    if coin_btn and getattr(eng, "_bag_is_full", False):
                        eng._log("💰 [ƯU TIÊN MÀN HÌNH] Cửa hàng đang mở và còn nông sản cần bán! Bán tiếp...")
                        eng.step_sell_cycle()
                    else:
                        eng._log("🚪 [ƯU TIÊN MÀN HÌNH] Cửa hàng vẫn đang mở nhưng đã bán xong/cần thu hoạch! Đóng cửa hàng...")
                        close_btn = eng.find_close_button(frame)
                        if close_btn:
                            eng.click_rect(close_btn)
                        else:
                            eng.input_sim.press_key("esc")
                        time.sleep(0.6)
                    continue

                btn_crops_opt = eng.find_oliver_sell_option(frame)
                if btn_crops_opt is not None:
                    if getattr(eng, "_bag_is_full", False):
                        eng._log("💰 [ƯU TIÊN MÀN HÌNH] Thấy bảng lựa chọn của Oliver và túi đầy! Bấm 'Bán nông sản'...")
                        eng.click_rect(btn_crops_opt)
                        time.sleep(1.0)
                    else:
                        eng._log("🚪 [ƯU TIÊN MÀN HÌNH] Thấy menu đối thoại của Oliver nhưng đang cần thu hoạch! Bấm ESC đóng thoại...")
                        eng.input_sim.press_key("esc")
                        time.sleep(0.6)
                    continue

                if eng.is_bag_full(frame) or getattr(eng, "_bag_is_full", False):
                    eng._bag_is_full = True
                    eng._set_state(FarmState.SELLING)
                    eng._log("🛑 [ĐẦY TÚI] Túi đồ đang đầy! Chuyển sang quy trình bán tại NPC Oliver...")

                    garden_has_more = True
                    if eng.is_harvest_window_open(frame):
                        if eng.is_filter_empty(frame):
                            garden_has_more = False
                        else:
                            cards = eng.digit_reader.scan_cards(frame)
                            visible_eligible = [c for c in cards if not getattr(c, "is_clipped", False)]
                            _, bottom_ratio, is_at_bottom = eng.get_scrollbar_info(frame)
                            if not visible_eligible and (is_at_bottom or bottom_ratio >= 0.95):
                                garden_has_more = False
                        eng.close_harvest_window()

                    sold = eng.step_sell_cycle()
                    if sold:
                        eng._bag_is_full = False
                        if not garden_has_more:
                            eng._log(f"🏁 [ĐÃ HẾT QUẢ THU] Trước khi xả túi, vườn đã hết sạch nhóm quả '{', '.join(fruit_names)}'! Hoàn tất.")
                            break
                        eng._log("🔄 [QUAY LẠI VƯỜN] Đã xả trống túi đồ và vườn vẫn còn quả! Mở lại bảng thu hoạch để tiếp tục thu...")
                        filter_done = False
                        stuck_scrolls = 0
                        total_scrolls = 0
                        eng._fixed_harvest_point = None
                        step1_start_time = None
                    time.sleep(1.0)
                    continue

                if eng.is_filter_modal_open(frame):
                    eng._set_state(FarmState.APPLYING_FILTER)
                    if eng.step_setup_multi_filter(frame, fruit_names, exclude_mutation=exclude_mutation):
                        filter_done = True
                    time.sleep(0.5)
                    continue

                if eng.is_harvest_window_open(frame):
                    if not filter_done:
                        eng._set_state(FarmState.APPLYING_FILTER)
                        btn_loc = eng.find_filter_button(frame)
                        if btn_loc:
                            eng._log(f"🔍 [BẢNG VƯỜN] Đang mở bảng thu hoạch! Bấm nút 'Lọc' để cấu hình {len(fruit_names)} loại quả...")
                            eng.click_rect(btn_loc)
                            time.sleep(0.8)
                        else:
                            now = time.time()
                            if now - last_wait_log > 3.0:
                                last_wait_log = now
                                eng._log("⏳ [BẢNG VƯỜN] Đang tìm nút 'Lọc'...")
                        continue

                    eng._set_state(FarmState.HARVESTING)
                    if eng.is_filter_empty(frame):
                        eng._log("🏁 [XONG NHÓM 2] Phát hiện thông báo: 'Không có trái nào phù hợp với bộ lọc đã chọn.'!")
                        break

                    rapid_multi = True
                    while rapid_multi and not eng._stop_event:
                        if eng.dismiss_quit_game_dialog_if_present(frame):
                            eng._fixed_harvest_point = None
                            break

                        if eng.handle_space_prompt_if_present(frame):
                            eng._fixed_harvest_point = None
                            time.sleep(0.3)
                            frame, _ = eng.capturer.capture(None)
                            continue

                        if not eng.is_harvest_window_open(frame):
                            eng._fixed_harvest_point = None
                            break

                        if eng.is_bag_full(frame):
                            eng._bag_is_full = True
                            break
                        if eng.is_filter_empty(frame):
                            break
                        harvested, should_scroll = eng.execute_fast_harvest_round(frame)
                        if harvested:
                            stuck_scrolls = 0
                            total_scrolls = 0
                            if getattr(eng, "_last_settled_frame", None) is not None:
                                frame = eng._last_settled_frame
                                eng._last_settled_frame = None
                            else:
                                frame, _ = eng.capturer.capture(None)
                            continue
                        if eng._fixed_harvest_point is not None:
                            time.sleep(0.08)
                            frame, _ = eng.capturer.capture(None)
                            continue
                        rapid_multi = False

                    if eng._bag_is_full or eng.is_filter_empty(frame):
                        continue

                    if not eng.is_harvest_window_open(frame):
                        eng._log("🔄 [TỰ ĐỘNG KHÔI PHỤC] Đang thu dở nhóm quả tự do nhưng bảng thu hoạch bị đóng ngoài ý muốn! Mở lại bảng để tiếp tục...")
                        filter_done = False
                        eng._fixed_harvest_point = None
                        continue

                    _, bottom_ratio, is_at_bottom = eng.get_scrollbar_info(frame)
                    if not should_scroll:
                        eng._log("🏁 [XONG NHÓM 2] Danh sách không thể cuộn thêm! Hoàn tất nhóm thu tự do.")
                        break

                    cards = eng.digit_reader.scan_cards(frame)
                    if not eng.can_harvest_list_scroll(cards, frame):
                        eng._log(f"🏁 [XONG NHÓM 2] Bảng không đủ quả để cuộn (chỉ có {len(cards)} thẻ). Dừng lại!")
                        break
                    total_scrolls += 1
                    if total_scrolls > 40:
                        eng._log("🏁 [XONG NHÓM 2] Đã đạt giới hạn quét tối đa (40 lần cuộn)!")
                        break

                    eng._log(f"📜 [CUỘN TRANG] Đang cuộn xuống tiếp tục thu hoạch... (Thanh cuộn: {bottom_ratio * 100:.0f}%, Lần {total_scrolls})")
                    scrolled = eng.scroll_harvest_list_down(frame)
                    eng._fixed_harvest_point = None
                    if not scrolled or is_at_bottom:
                        stuck_scrolls += 1
                        if stuck_scrolls >= 2:
                            time.sleep(0.4)
                            f_last, _ = eng.capturer.capture(None)
                            last_cards = eng.digit_reader.scan_cards(f_last)
                            fh_last = f_last.shape[0]
                            remaining = [c for c in last_cards if c.btn_y + 40 <= int(fh_last * 0.785)]
                            if remaining:
                                eng._log(f"🌾 [ĐÁY BẢNG NHƯNG CÒN QUẢ] Còn {len(remaining)} quả ở đáy danh sách! Thu hoạch nốt trước khi kết thúc...")
                                stuck_scrolls = 0
                                continue
                            eng._log("🏁 [ĐÁY DANH SÁCH] Đã cuộn hết toàn bộ danh sách và thu hoạch xong!")
                            break
                    else:
                        stuck_scrolls = 0
                    continue

                now = time.time()
                if step1_start_time is None:
                    step1_start_time = now
                elif now - step1_start_time > getattr(eng, "step1_timeout_s", 25.0):
                    if getattr(eng, "audit_logger", None) is not None:
                        eng.audit_logger.capture_snapshot("farm", frame, reason="step1_multi_hud_timeout", extra={"fruits": fruit_names})
                    eng._log("❌ [QUÁ THỜI GIAN] Sau 20s không tìm thấy nút 'Bán' hoặc ông Oliver trên màn hình!")
                    eng._log("💡 [HƯỚNG DẪN KHẮC PHỤC] Hãy kiểm tra: 1) Game có đang mở ở màn hình chính hay không. 2) Đảm bảo độ phân giải 1080p và không bị che khuất. 3) Đảm bảo ngôn ngữ game là Tiếng Việt.")
                    eng.stop()
                    break

                opened = eng.step_open_harvest_window(frame)
                if opened:
                    step1_start_time = None
                else:
                    time.sleep(0.3)
                continue

            except Exception as e:
                if getattr(eng, "audit_logger", None) is not None:
                    eng.audit_logger.log_exception("farm", "Unhandled exception in multi-fruit harvest", e)
                eng._log(f"⚠️ [LỖI NGOẠI LỆ] {e}")
                time.sleep(1.0)