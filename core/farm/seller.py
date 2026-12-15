"""Multi-batch auto-sell workflow at NPC Oliver."""
from __future__ import annotations

import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from core.farm.engine import FarmEngine


class BagSellerService:
    """Executes the closed-loop multi-batch selling sequence at Oliver's crop shop."""

    def __init__(self, engine: "FarmEngine") -> None:
        self._eng = engine

    def execute_sell_cycle(self) -> bool:
        eng = self._eng
        eng._fixed_harvest_point = None
        eng._log("💰 [BÁN NÔNG SẢN] Bắt đầu quy trình tự động bán nông sản tại NPC Oliver...")

        harvest_closed = False
        for attempt in range(4):
            f_cur, _ = eng.capturer.capture(None)
            is_harvest_open = (
                eng.find_template(f_cur, "btn_loc", threshold=0.68) is not None
                or eng.find_template(f_cur, "btn_thu_hoach", threshold=0.68) is not None
                or eng.is_filter_empty(f_cur)
            )
            if not is_harvest_open:
                harvest_closed = True
                break
            close_btn = eng.find_close_button(f_cur)
            if close_btn:
                eng._log(f" -> Đang đóng bảng thu hoạch (bấm dấu [X], lần {attempt + 1}/4)...")
                eng.click_rect(close_btn)
                time.sleep(0.4)
                if attempt > 0:
                    eng.input_sim.press_key("esc")
                time.sleep(0.6)
            else:
                eng.input_sim.press_key("esc")
                time.sleep(0.8)

        if not harvest_closed:
            f_check, _ = eng.capturer.capture(None)
            if (
                eng.find_template(f_check, "btn_loc", threshold=0.68) is not None
                or eng.find_template(f_check, "btn_thu_hoach", threshold=0.68) is not None
            ):
                eng._log("⚠️ [CHƯA ĐÓNG ĐƯỢC BẢNG] Bảng thu hoạch vẫn đang mở! Bấm ESC giải phóng...")
                eng.input_sim.press_key("esc")
                time.sleep(0.8)
                f_check2, _ = eng.capturer.capture(None)
                if not (
                    eng.find_template(f_check2, "btn_loc", threshold=0.68) is not None
                    or eng.find_template(f_check2, "btn_thu_hoach", threshold=0.68) is not None
                ):
                    harvest_closed = True
                else:
                    return False

        f_shop, _ = eng.capturer.capture(None)
        in_shop = eng.is_shop_open(f_shop)
        if not in_shop:
            btn_crops = eng.find_oliver_sell_option(f_shop)
            if btn_crops:
                eng._log(" -> Thấy nút 'Bán nông sản'! Bấm mở cửa hàng Oliver...")
                eng.click_rect(btn_crops)
                for _ in range(10):
                    time.sleep(0.3)
                    f_chk, _ = eng.capturer.capture(None)
                    if eng.is_shop_open(f_chk):
                        in_shop = True
                        break
            else:
                oliver_basket = eng.find_template(f_shop, "oliver_basket", threshold=0.65)
                if oliver_basket:
                    eng._log(" -> Bấm icon giỏ hàng trên đầu ông Oliver để vào bán...")
                    eng.click_rect(oliver_basket)
                    btn_crops = None
                    for _ in range(8):
                        time.sleep(0.3)
                        f_dlg, _ = eng.capturer.capture(None)
                        if eng.is_shop_open(f_dlg):
                            in_shop = True
                            break
                        btn_crops = eng.find_oliver_sell_option(f_dlg)
                        if btn_crops:
                            break

                    if btn_crops:
                        eng._log(" -> Thấy nút 'Bán nông sản'! Bấm mở cửa hàng Oliver...")
                        eng.click_rect(btn_crops)
                        for _ in range(8):
                            time.sleep(0.3)
                            f_chk, _ = eng.capturer.capture(None)
                            if eng.is_shop_open(f_chk):
                                in_shop = True
                                break
                    elif not in_shop:
                        eng._log(" -> Chưa thấy menu thoại, thử bấm lại icon giỏ hàng lần 2...")
                        f_retry, _ = eng.capturer.capture(None)
                        basket_retry = eng.find_template(f_retry, "oliver_basket", threshold=0.65)
                        if basket_retry:
                            eng.click_rect(basket_retry)
                            for _ in range(8):
                                time.sleep(0.3)
                                f_dlg2, _ = eng.capturer.capture(None)
                                if eng.is_shop_open(f_dlg2):
                                    in_shop = True
                                    break
                                btn_crops2 = eng.find_oliver_sell_option(f_dlg2)
                                if btn_crops2:
                                    eng._log(" -> Thấy nút 'Bán nông sản' (lần 2)! Bấm mở cửa hàng Oliver...")
                                    eng.click_rect(btn_crops2)
                                    time.sleep(1.0)
                                    break
                else:
                    hit_b1 = eng.find_hud_sell_button(f_shop)
                    if hit_b1:
                        eng._log(" -> Bấm nút 'Bán' trên HUD để mở lại cửa hàng Oliver...")
                        eng.click_hud_sell_button(hit_b1)
                        time.sleep(1.5)

        total_batches_sold = 0
        for batch_idx in range(1, 6):
            f_cur, _ = eng.capturer.capture(None)
            if not eng.is_shop_open(f_cur):
                break

            coin_btn = eng.find_shop_coin_button(f_cur)
            if not coin_btn:
                auto_btn = eng.find_shop_auto_select_button(f_cur)
                if not auto_btn:
                    break

                sellable_count = eng.count_sellable_crops_in_shop(f_cur)
                if sellable_count > 0:
                    eng._log(f" -> Đợt {batch_idx}: Thấy {sellable_count} ô nông sản có thể bán! Bấm '(0/100) Chọn tự động'...")
                else:
                    eng._log(f" -> Đợt {batch_idx}: Bấm '(0/100) Chọn tự động' để chọn nông sản...")
                eng.click_rect(auto_btn)
                time.sleep(0.6)

                f_coin, _ = eng.capturer.capture(None)
                coin_btn = eng.find_shop_coin_button(f_coin)

            if not coin_btn:
                if total_batches_sold > 0:
                    eng._log("✨ [BÁN XONG] Lưới cửa hàng đã sạch! Túi đồ đã bán hết.")
                else:
                    eng._log("ℹ️ [CỬA HÀNG] Không có nông sản nào được chọn để bán (hoặc nông sản đã bị khóa)! Đóng cửa hàng...")
                break

            eng._log(f" -> Đợt {batch_idx}: Bấm nút 'Bán'...")
            eng.click_rect(coin_btn)
            time.sleep(0.8)

            for _ in range(5):
                f_conf, _ = eng.capturer.capture(None)
                conf_btn = eng.find_sell_confirm_button(f_conf)
                if conf_btn:
                    eng._log(f" -> Đợt {batch_idx}: [B5] Bấm xác nhận bán hàng...")
                    eng.click_rect(conf_btn)
                    time.sleep(0.8)
                    break
                time.sleep(0.3)

            for _ in range(6):
                f_ht, _ = eng.capturer.capture(None)
                high_tier_btn = eng.find_high_tier_confirm_button(f_ht)
                if high_tier_btn:
                    eng._log(f" -> Đợt {batch_idx}: [B6] Phát hiện cảnh báo 'Vật phẩm cấp cao'! Bấm 'Xác nhận'...")
                    eng.click_rect(high_tier_btn)
                    time.sleep(0.8)
                    break
                if (
                    eng.find_template(f_ht, "sell_ok_btn", threshold=0.62)
                    or eng.find_template(f_ht, "prompt_space_cyan", threshold=0.75)
                    or eng.is_shop_open(f_ht)
                ):
                    break
                time.sleep(0.3)

            for _ in range(8):
                time.sleep(0.3)
                f_ok, _ = eng.capturer.capture(None)
                if (
                    eng.find_template(f_ok, "sell_ok_btn", threshold=0.62) is not None
                    or eng.find_template(f_ok, "prompt_space_cyan", threshold=0.78) is not None
                ):
                    eng._log(f" -> Đợt {batch_idx}: [B7] Thấy ký hiệu [␣] trên nút OK, bấm phím Space hoàn tất bán hàng...")
                    eng.input_sim.press_key("space")
                    time.sleep(0.8)
                    break
                if eng.is_shop_open(f_ok):
                    break

            total_batches_sold += 1

        for close_attempt in range(4):
            f_after, _ = eng.capturer.capture(None)
            if not eng.is_shop_open(f_after):
                break
            close_shop = eng.find_close_button(f_after)
            if close_shop:
                eng._log(f" -> Đóng cửa hàng Oliver (bấm [X], lần {close_attempt + 1}/4)...")
                eng.click_rect(close_shop)
                time.sleep(0.6)
                if close_attempt > 0:
                    eng.input_sim.press_key("esc")
                    time.sleep(0.4)
            else:
                eng.input_sim.press_key("esc")
                time.sleep(0.6)

        for _ in range(4):
            f_dlg, _ = eng.capturer.capture(None)
            if eng.find_hud_harvest_button(f_dlg) is not None or eng.find_oliver_basket(f_dlg) is not None:
                break
            if eng.handle_space_prompt_if_present(f_dlg):
                time.sleep(0.5)
                continue
            if eng.find_oliver_sell_option(f_dlg) is not None:
                eng._log(" -> Đóng menu lựa chọn của Oliver (bấm ESC)...")
                eng.input_sim.press_key("esc")
            else:
                eng._log(" -> Đóng lời thoại ông Oliver (bấm ESC)...")
                eng.input_sim.press_key("esc")
            time.sleep(0.6)

        if total_batches_sold > 0:
            eng.stats["sell_cycles"] += total_batches_sold
            eng._bag_is_full = False
            eng._log(f"✨ [BÁN THÀNH CÔNG] Đã bán {total_batches_sold} đợt nông sản! Túi đồ đã trống, quay lại vườn thu hoạch tiếp...")
            return True

        eng._log("⚠️ [CHƯA BÁN ĐƯỢC] Không chọn được món nào để bán! Vẫn giữ trạng thái túi đầy...")
        return False