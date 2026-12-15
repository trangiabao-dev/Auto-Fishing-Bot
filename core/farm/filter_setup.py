"""Harvest window opening/closing and crop filter modal configuration service."""
from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING, List, Tuple

import numpy as np

from core.farm.models import FarmState

if TYPE_CHECKING:
    from core.farm.engine import FarmEngine


class FarmFilterService:
    """Handles teleporting to Oliver, opening/closing harvest modal, and applying fruit filters."""

    def __init__(self, engine: "FarmEngine") -> None:
        self._eng = engine

    def open_harvest_window(self, frame: np.ndarray) -> bool:
        eng = self._eng
        if eng.dismiss_quit_game_dialog_if_present(frame):
            time.sleep(0.4)
            f_clean, _ = eng.capturer.capture(None)
            frame = f_clean if f_clean is not None else frame

        if eng.handle_space_prompt_if_present(frame):
            time.sleep(0.4)
            f_clean, _ = eng.capturer.capture(None)
            frame = f_clean if f_clean is not None else frame

        if eng.is_filter_modal_open(frame):
            eng._log("🔍 [TỰ ĐỘNG NHẬN DIỆN] Bảng Cài Đặt Bộ Lọc đã mở sẵn trên màn hình!")
            return True

        if eng.is_harvest_window_open(frame):
            eng._log("🌾 [TỰ ĐỘNG NHẬN DIỆN] Bảng Thu Hoạch đã mở sẵn trên màn hình!")
            return True

        if eng.is_shop_open(frame):
            eng._log("🚪 [ƯU TIÊN MÀN HÌNH] Cửa hàng Oliver đang mở! Đóng để quay lại màn hình chính...")
            close_btn = eng.find_close_button(frame)
            if close_btn:
                eng.click_rect(close_btn)
            else:
                eng.input_sim.press_key("esc")
            time.sleep(0.6)
            return False

        if eng.find_oliver_sell_option(frame) is not None:
            eng._log("🚪 [ƯU TIÊN MÀN HÌNH] Đang mở menu đối thoại của Oliver! Bấm ESC để đóng...")
            eng.input_sim.press_key("esc")
            time.sleep(0.6)
            return False

        at_oliver = eng.find_oliver_basket(frame, threshold=0.70) is not None
        if at_oliver:
            eng._log("ℹ️ [ĐÃ Ở TRƯỚC CỬA HÀNG] Đã đứng trước ông Oliver (thấy icon giỏ hàng Hình 2)! Bỏ qua nút 'Bán', chuyển thẳng tới nút 'Thu hoạch'...")
            eng._teleported_to_oliver = True
            hit_b2 = eng.find_hud_harvest_button(frame)
            if hit_b2:
                eng._set_state(FarmState.OPENING_HARVEST)
                eng._log("🌾 [BƯỚC 2] Thấy nút 'Thu hoạch' trên HUD! Bấm mở bảng nông sản...")
                eng.click_hud_harvest_button(hit_b2, frame_width=frame.shape[1])
                time.sleep(1.0)
                f_check, _ = eng.capturer.capture(None)
                if (
                    eng.find_template(f_check, "btn_loc", threshold=0.68)
                    or eng.find_template(f_check, "btn_thu_hoach", threshold=0.68)
                    or eng.is_filter_empty(f_check)
                ):
                    eng._log("🌾 [B8] Đã mở thành công Bảng Thu Hoạch!")
                    return True
                return True
            return False

        hit_b1 = eng.find_hud_sell_button(frame)
        if hit_b1:
            eng._set_state(FarmState.TELEPORTING)
            eng._log("🚀 [BƯỚC 1] Chưa ở trước Oliver: Thấy nút 'Bán' (Hình 1) trên HUD! Bấm để dịch chuyển nhân vật tới trước mặt ông bán quả...")
            eng.click_hud_sell_button(hit_b1, frame_width=frame.shape[1])
            time.sleep(2.2)

            f_after, _ = eng.capturer.capture(None)
            close_btn = eng.find_close_button(f_after)
            if close_btn and eng.find_template(f_after, "sell_chon_tu_dong", threshold=0.75):
                eng.click_rect(close_btn)
                time.sleep(0.8)

            f_check, _ = eng.capturer.capture(None)
            hit_b2 = eng.find_hud_harvest_button(f_check)
            if hit_b2:
                eng._set_state(FarmState.OPENING_HARVEST)
                eng._log("🌾 [BƯỚC 2] Đã dịch chuyển tới ông bán quả! Bấm nút 'Thu hoạch' mở bảng nông sản...")
                eng.click_hud_harvest_button(hit_b2, frame_width=f_check.shape[1])
                eng._teleported_to_oliver = True
                time.sleep(1.0)
                f_final, _ = eng.capturer.capture(None)
                if (
                    eng.find_template(f_final, "btn_loc", threshold=0.68)
                    or eng.find_template(f_final, "btn_thu_hoach", threshold=0.68)
                    or eng.is_filter_empty(f_final)
                ):
                    eng._log("🌾 [B8] Đã mở thành công Bảng Thu Hoạch!")
                    return True
                return True
            eng._teleported_to_oliver = True
            return False

        eng._log("⏳ [BƯỚC 1] Đang tìm nút 'Bán' (Hình 1) trên màn hình để dịch chuyển tới ông Oliver...")
        fails = getattr(eng, "_consecutive_open_failures", 0) + 1
        eng._consecutive_open_failures = fails
        if fails >= 4:
            eng._log("🛡️ [TỰ PHỤC HỒI] Nghi ngờ giao diện bị kẹt khung chat hoặc bàn phím ảo! Bấm ESC để đóng...")
            eng.input_sim.press_key("esc")
            eng._consecutive_open_failures = 0
            time.sleep(0.5)
        else:
            time.sleep(0.4)
        return False

    def close_harvest_window(self) -> bool:
        eng = self._eng
        eng._fixed_harvest_point = None
        eng._fixed_card_kg_pos = None
        for _ in range(4):
            f_cur, _ = eng.capturer.capture(None)
            is_harvest_open = eng.is_harvest_window_open(f_cur)
            is_shop_open = eng.is_shop_open(f_cur)
            if not is_harvest_open and not is_shop_open:
                if eng.find_hud_harvest_button(f_cur) is not None or eng.find_oliver_basket(f_cur) is not None:
                    return True

            close_btn = eng.find_close_button(f_cur)
            if close_btn:
                eng.click_rect(close_btn)
                time.sleep(0.5)
            elif is_harvest_open:
                eng.input_sim.press_key("esc")
                time.sleep(0.6)
            else:
                return True
        return True

    def sync_dot_bien_checkbox(self, frame: np.ndarray, exclude_mutation: bool) -> Tuple[bool, bool]:
        eng = self._eng
        chk = eng.find_dot_bien(frame)
        if not chk:
            return False, False
        fx, fy, fw, fh = chk
        box_w = min(fw, max(20, int(fh * 1.1)))
        roi_chk = frame[fy : fy + fh, fx : fx + box_w]
        is_checked = eng.has_blue_checkbox(roi_chk)

        if exclude_mutation:
            if is_checked:
                eng._log("🛡️ [BỘ LỌC B4] 'Ngoại trừ trái đột biến' đã được tích sẵn [✓]! Giữ nguyên, không bấm hủy.")
                return True, False
            eng._log("🛡️ [BỘ LỌC B4] Đã chọn 'Ngoại trừ trái đột biến' [✓] để bảo vệ quả đặc biệt!")
            eng.click_rect((fx, fy, box_w, fh))
            time.sleep(0.3)
            return True, True

        if is_checked:
            eng._log("⚡ [BỘ LỌC B4] Hủy tích 'Ngoại trừ trái đột biến' [ ] để thu luôn cả trái đột biến!")
            eng.click_rect((fx, fy, box_w, fh))
            time.sleep(0.3)
            return True, True

        eng._log("⚡ [BỘ LỌC B4] 'Ngoại trừ trái đột biến' đang tắt [ ] -> Thu cả trái đột biến!")
        return True, False

    def deselect_other_fruits(self, f_cur: np.ndarray, keep_names: List[str]) -> np.ndarray:
        eng = self._eng
        if isinstance(eng.cfg_mgr.rules, dict):
            configured_fruits = list(eng.cfg_mgr.rules.keys())
        elif isinstance(eng.cfg_mgr.rules, list):
            configured_fruits = [r.name for r in eng.cfg_mgr.rules]
        else:
            configured_fruits = []

        keep_set = set(keep_names)
        for other_name in configured_fruits:
            if other_name in keep_set:
                continue
            other_key = eng._get_fruit_template_key(other_name)
            if not other_key:
                continue
            other_item = eng.find_template(f_cur, other_key, threshold=0.55)
            if not other_item:
                continue
            ofx, ofy, ofw, ofh = other_item
            card_w = max(int(ofh * 3.5), int(ofw * 1.4))
            x_chk_start = int(card_w * 0.70)
            roi_other_chk = f_cur[ofy : ofy + ofh, ofx + x_chk_start : ofx + card_w]
            if eng.has_blue_checkbox(roi_other_chk):
                eng._log(f"🌾 [BỘ LỌC] Hủy tích quả cũ '{other_name}' để chỉ giữ {', '.join(keep_names)}...")
                ocx = random.randint(ofx + int(card_w * 0.20), ofx + int(card_w * 0.75))
                ocy = random.randint(ofy + int(ofh * 0.20), ofy + int(ofh * 0.80))
                eng.input_sim.click(ocx, ocy)
                time.sleep(0.3)
                f_cur, _ = eng.capturer.capture(None)
        return f_cur

    def setup_single_filter(self, frame: np.ndarray, fruit_name: str, exclude_mutation: bool = True) -> bool:
        eng = self._eng
        in_modal = eng.is_filter_modal_open(frame)
        if not in_modal:
            loc_btn = eng.find_filter_button(frame)
            if not loc_btn:
                return False
            eng._log(f"🔍 [BỘ LỌC] Bấm 'Lọc' để cấu hình riêng quả: '{fruit_name}'...")
            eng.click_rect(loc_btn)
            time.sleep(0.25)
            f_cur, _ = eng.capturer.capture(None)
        else:
            f_cur = frame

        found_chk, _ = self.sync_dot_bien_checkbox(f_cur, exclude_mutation)
        if found_chk:
            f_cur, _ = eng.capturer.capture(None)

        tab_ns = eng.find_tab_nong_san(f_cur)
        if tab_ns:
            eng._log("🌾 [BỘ LỌC B5] Bấm chọn mục 'Nông sản' để hiển thị danh sách cây trái...")
            eng.click_rect(tab_ns)
            time.sleep(0.20)
            f_cur, _ = eng.capturer.capture(None)

        if not found_chk:
            found_retry, _ = self.sync_dot_bien_checkbox(f_cur, exclude_mutation)
            if found_retry:
                f_cur, _ = eng.capturer.capture(None)

        f_cur = self.deselect_other_fruits(f_cur, [fruit_name])

        fruit_key = eng._get_fruit_template_key(fruit_name)
        if fruit_key:
            fruit_item = eng.find_template(f_cur, fruit_key, threshold=0.55)
            if fruit_item:
                fx, fy, fw, fh = fruit_item
                card_w = max(int(fh * 3.5), int(fw * 1.4))
                x_chk_start = int(card_w * 0.70)
                roi_card_chk = f_cur[fy : fy + fh, fx + x_chk_start : fx + card_w]
                if eng.has_blue_checkbox(roi_card_chk):
                    eng._log(f"🌾 [BỘ LỌC] Quả '{fruit_name}' đã được tích sẵn [✓]! Giữ nguyên, không bấm hủy.")
                else:
                    eng._log(f"🌾 [BỘ LỌC B6] Đã chọn loại quả: '{fruit_name}'!")
                    cx = random.randint(fx + int(card_w * 0.20), fx + int(card_w * 0.75))
                    cy = random.randint(fy + int(fh * 0.20), fy + int(fh * 0.80))
                    eng.input_sim.click(cx, cy)
                    time.sleep(0.3)
            else:
                eng._log(f"⚠️ [BỘ LỌC B6] Không tìm thấy icon/tên '{fruit_name}' trên trang lọc!")
        else:
            eng._log(f"⚠️ [BỘ LỌC B6] Chưa có template icon cho quả '{fruit_name}'!")

        f_final, _ = eng.capturer.capture(None)
        _, clicked_after = self.sync_dot_bien_checkbox(f_final, exclude_mutation)
        if clicked_after:
            f_final, _ = eng.capturer.capture(None)

        fh_fin, fw_fin = f_final.shape[:2]
        roi_apply = (int(fw_fin * 0.25), int(fh_fin * 0.60), int(fw_fin * 0.50), int(fh_fin * 0.38))
        btn_apply = eng.find_template(f_final, "btn_cai_dat_loc", threshold=0.52, roi=roi_apply)
        if not btn_apply:
            btn_apply = eng.find_template(f_final, "btn_cai_dat_loc", threshold=0.52)
        if not btn_apply:
            s = getattr(eng, "_detected_ui_scale", None) or (fh_fin / 1080.0)
            btn_apply = (int(fw_fin * 0.50 - 130 * s), int(fh_fin * 0.88 - 35 * s), int(260 * s), int(70 * s))

        eng._log("✅ [BỘ LỌC] Áp dụng bộ lọc thành công!")
        eng.click_rect(btn_apply)
        time.sleep(0.30)
        return True

    def setup_multi_filter(
        self, frame: np.ndarray, fruit_names: List[str], exclude_mutation: bool = True
    ) -> bool:
        eng = self._eng
        in_modal = eng.is_filter_modal_open(frame)
        if not in_modal:
            loc_btn = eng.find_filter_button(frame)
            if not loc_btn:
                return False
            eng._log(f"🔍 [BỘ LỌC ĐA QUẢ] Bấm 'Lọc' cấu hình {len(fruit_names)} loại quả thu tự do...")
            eng.click_rect(loc_btn)
            time.sleep(0.25)
            f_cur, _ = eng.capturer.capture(None)
        else:
            f_cur = frame

        found_chk, _ = self.sync_dot_bien_checkbox(f_cur, exclude_mutation)
        if found_chk:
            f_cur, _ = eng.capturer.capture(None)

        tab_ns = eng.find_tab_nong_san(f_cur)
        if tab_ns:
            eng._log("🌾 [BỘ LỌC B5] Bấm chọn mục 'Nông sản' để hiển thị danh sách cây trái...")
            eng.click_rect(tab_ns)
            time.sleep(0.20)
            f_cur, _ = eng.capturer.capture(None)

        if not found_chk:
            found_retry, _ = self.sync_dot_bien_checkbox(f_cur, exclude_mutation)
            if found_retry:
                f_cur, _ = eng.capturer.capture(None)

        f_cur = self.deselect_other_fruits(f_cur, fruit_names)

        for name in fruit_names:
            fruit_key = eng._get_fruit_template_key(name)
            if fruit_key:
                fruit_item = eng.find_template(f_cur, fruit_key, threshold=0.55)
                if fruit_item:
                    fx, fy, fw, fh = fruit_item
                    card_w = max(int(fh * 3.5), int(fw * 1.4))
                    x_chk_start = int(card_w * 0.70)
                    roi_card_chk = f_cur[fy : fy + fh, fx + x_chk_start : fx + card_w]
                    if eng.has_blue_checkbox(roi_card_chk):
                        eng._log(f"🌾 [BỘ LỌC] Quả '{name}' đã được tích sẵn [✓]! Giữ nguyên.")
                    else:
                        eng._log(f" -> Tích chọn quả: '{name}'")
                        cx = random.randint(fx + int(card_w * 0.20), fx + int(card_w * 0.75))
                        cy = random.randint(fy + int(fh * 0.20), fy + int(fh * 0.80))
                        eng.input_sim.click(cx, cy)
                        time.sleep(0.3)
                        f_cur, _ = eng.capturer.capture(None)
                else:
                    eng._log(f"⚠️ [BỘ LỌC B6] Chưa thấy icon/tên '{name}' trên trang lọc!")
            else:
                eng._log(f"⚠️ [BỘ LỌC B6] Chưa có template icon cho quả '{name}'!")

        f_apply, _ = eng.capturer.capture(None)
        _, clicked_after = self.sync_dot_bien_checkbox(f_apply, exclude_mutation)
        if clicked_after:
            f_apply, _ = eng.capturer.capture(None)

        fh_fin, fw_fin = f_apply.shape[:2]
        roi_apply = (int(fw_fin * 0.30), int(fh_fin * 0.65), int(fw_fin * 0.40), int(fh_fin * 0.32))
        btn_apply = eng.find_template(f_apply, "btn_cai_dat_loc", threshold=0.52, roi=roi_apply)
        if not btn_apply:
            s = getattr(eng, "_detected_ui_scale", None) or (fh_fin / 1080.0)
            btn_apply = (int(fw_fin * 0.50 - 130 * s), int(fh_fin * 0.88 - 35 * s), int(260 * s), int(70 * s))

        eng._log("✅ [BỘ LỌC] Áp dụng bộ lọc đa quả thành công!")
        eng.click_rect(btn_apply)
        time.sleep(0.30)
        return True