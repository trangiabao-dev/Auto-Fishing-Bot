"""
Modular Farm Engine orchestrator delegating to cohesive SRP services in `core/farm/`.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from core.digit_reader import DigitReader, HarvestCard
from core.farm.filter_setup import FarmFilterService
from core.farm.harvester import CropHarvesterService
from core.farm.models import FarmState
from core.farm.seller import BagSellerService
from core.farm.vision import FarmVisionService
from core.farm_config_manager import FarmConfigManager
from core.input_sim import InputSimulator
from core.platform.path_utils import get_farm_assets_dir
from core.screen_capture import ScreenCapturer


class FarmEngine:
    """Orchestrates Phase 1 (Category A) and Phase 2 (Category B) Farm automation pipelines."""

    def __init__(
        self,
        config_manager: Optional[FarmConfigManager] = None,
        digit_reader: Optional[DigitReader] = None,
        capturer: Optional[ScreenCapturer] = None,
        input_sim: Optional[InputSimulator] = None,
        log_callback: Optional[Callable[[str], None]] = None,
        state_callback: Optional[Callable[[FarmState], None]] = None,
        assets_dir: Optional[str] = None,
    ):
        self.assets_dir = assets_dir or get_farm_assets_dir()
        self.cfg_mgr = config_manager or FarmConfigManager()
        self.digit_reader = digit_reader or DigitReader()
        self.capturer = capturer or ScreenCapturer()
        self.input_sim = input_sim or InputSimulator()
        self.log_callback = log_callback
        self.state_callback = state_callback

        self.state = FarmState.STOPPED
        self._stop_event = False
        self._pause_event = False
        self._thread: Optional[threading.Thread] = None

        self.stats: Dict[str, Any] = {
            "harvested_count": 0,
            "sell_cycles": 0,
            "skipped_heavy_count": 0,
            "current_fruit": "",
            "max_kg": 0.0,
        }

        self._templates: Dict[str, np.ndarray] = {}
        self._fixed_harvest_point: Optional[Tuple[int, int]] = None
        self._detected_ui_scale: Optional[float] = None
        self.audit_logger: Optional[Any] = None

        # Cohesive SRP domain services
        self.vision = FarmVisionService(self)
        self.filter_service = FarmFilterService(self)
        self.harvester = CropHarvesterService(self)
        self.seller = BagSellerService(self)

        self._templates_valid: bool = self.vision.load_templates()

    def _log(self, msg: str) -> None:
        if self.log_callback:
            self.log_callback(msg)
        else:
            print(f"[FarmEngine] {msg}")

    def _set_state(self, new_state: FarmState) -> None:
        prev_state = self.state
        self.state = new_state
        if getattr(self, "audit_logger", None) is not None:
            try:
                self.audit_logger.set_context(
                    "farm",
                    state=new_state.name,
                    round_num=self.stats.get("harvested_count", 0),
                )
                if prev_state != new_state:
                    self.audit_logger.log(
                        "farm",
                        f"State transition {prev_state.name} -> {new_state.name}",
                        level="INFO",
                        extra={"fruit": self.stats.get("current_fruit", "")},
                    )
            except Exception:
                pass
        if self.state_callback:
            self.state_callback(new_state)

    # --- Vision service delegation ---
    def _load_templates(self) -> None:
        self._templates_valid = self.vision.load_templates()

    def _get_fruit_template_key(self, fruit_name: str) -> Optional[str]:
        return self.vision.get_fruit_template_key(fruit_name)

    def _get_scale_candidates(self, fh: int, multiscale: bool = True) -> List[float]:
        return self.vision.get_scale_candidates(fh, multiscale=multiscale)

    def find_template(
        self,
        frame: np.ndarray,
        tpl_key: str,
        threshold: float = 0.80,
        roi: Optional[Tuple[int, int, int, int]] = None,
        multiscale: bool = True,
    ) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_template(frame, tpl_key, threshold=threshold, roi=roi, multiscale=multiscale)

    def click_rect(self, rect: Tuple[int, int, int, int], margin_ratio: float = 0.2) -> None:
        self.vision.click_rect(rect, margin_ratio=margin_ratio)

    def click_hud_harvest_button(self, hit: Tuple[int, int, int, int], frame_width: Optional[int] = None) -> None:
        self.vision.click_hud_harvest_button(hit, frame_width=frame_width)

    def click_hud_sell_button(self, hit: Tuple[int, int, int, int], frame_width: Optional[int] = None) -> None:
        self.vision.click_hud_sell_button(hit, frame_width=frame_width)

    @staticmethod
    def has_blue_checkbox(roi_bgr: Optional[np.ndarray]) -> bool:
        return FarmVisionService.has_blue_checkbox(roi_bgr)

    def is_harvest_window_showing_fruit(self, frame: np.ndarray, fruit_name: str) -> bool:
        return self.vision.is_harvest_window_showing_fruit(frame, fruit_name)

    def is_bag_full(self, frame: np.ndarray) -> bool:
        return self.vision.is_bag_full(frame)

    def find_quit_game_cancel_button(
        self, frame: np.ndarray, threshold: float = 0.70
    ) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_quit_game_cancel_button(frame, threshold=threshold)

    def dismiss_quit_game_dialog_if_present(self, frame: np.ndarray) -> bool:
        return self.vision.dismiss_quit_game_dialog_if_present(frame)

    def handle_space_prompt_if_present(self, frame: np.ndarray) -> bool:
        return self.vision.handle_space_prompt_if_present(frame)

    def is_filter_empty(self, frame: np.ndarray) -> bool:
        return self.vision.is_filter_empty(frame)

    def find_oliver_basket(self, frame: np.ndarray, threshold: float = 0.70) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_oliver_basket(frame, threshold=threshold)

    def find_hud_sell_button(self, frame: np.ndarray, threshold: float = 0.70) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_hud_sell_button(frame, threshold=threshold)

    def find_hud_harvest_button(self, frame: np.ndarray, threshold: float = 0.70) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_hud_harvest_button(frame, threshold=threshold)

    def find_filter_button(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_filter_button(frame)

    def find_tab_nong_san(self, frame: np.ndarray, threshold: float = 0.58) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_tab_nong_san(frame, threshold=threshold)

    def find_dot_bien(self, frame: np.ndarray, threshold: float = 0.55) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_dot_bien(frame, threshold=threshold)

    def is_filter_modal_open(self, frame: np.ndarray) -> bool:
        return self.vision.is_filter_modal_open(frame)

    def find_close_button(self, frame: np.ndarray, allow_fallback: bool = False) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_close_button(frame, allow_fallback=allow_fallback)

    def is_harvest_window_open(self, frame: np.ndarray) -> bool:
        return self.vision.is_harvest_window_open(frame)

    def find_shop_coin_button(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_shop_coin_button(frame)

    def _has_shop_coin_badge(self, frame: np.ndarray, coin_rect: Tuple[int, int, int, int]) -> bool:
        return self.vision.has_shop_coin_badge(frame, coin_rect)

    def find_shop_auto_select_button(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_shop_auto_select_button(frame)

    def find_oliver_sell_option(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_oliver_sell_option(frame)

    def is_shop_open(self, frame: np.ndarray) -> bool:
        return self.vision.is_shop_open(frame)

    def find_sell_confirm_button(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_sell_confirm_button(frame)

    def find_high_tier_confirm_button(self, frame: np.ndarray) -> Optional[Tuple[int, int, int, int]]:
        return self.vision.find_high_tier_confirm_button(frame)

    def get_scrollbar_info(self, frame: np.ndarray) -> Tuple[float, float, bool]:
        return self.vision.get_scrollbar_info(frame)

    def count_sellable_crops_in_shop(self, frame: np.ndarray) -> int:
        return self.vision.count_sellable_crops_in_shop(frame)

    # --- Filter & Window setup delegation ---
    def step_open_harvest_window(self, frame: np.ndarray) -> bool:
        return self.filter_service.open_harvest_window(frame)

    def close_harvest_window(self) -> bool:
        return self.filter_service.close_harvest_window()

    def _sync_dot_bien_checkbox(self, frame: np.ndarray, exclude_mutation: bool) -> Tuple[bool, bool]:
        return self.filter_service.sync_dot_bien_checkbox(frame, exclude_mutation)

    def _deselect_other_fruits(self, f_cur: np.ndarray, keep_names: List[str]) -> np.ndarray:
        return self.filter_service.deselect_other_fruits(f_cur, keep_names)

    def step_setup_filter(self, frame: np.ndarray, fruit_name: str, exclude_mutation: bool = True) -> bool:
        return self.filter_service.setup_single_filter(frame, fruit_name, exclude_mutation=exclude_mutation)

    def step_setup_multi_filter(
        self, frame: np.ndarray, fruit_names: List[str], exclude_mutation: bool = True
    ) -> bool:
        return self.filter_service.setup_multi_filter(frame, fruit_names, exclude_mutation=exclude_mutation)

    # --- Harvester & Seller delegation ---
    def _has_harvest_button_near(self, frame: np.ndarray, pt: Tuple[int, int]) -> bool:
        return self.harvester.has_harvest_button_near(frame, pt)

    def _wait_for_card_shift(self, pt: Tuple[int, int], pre_frame: np.ndarray) -> np.ndarray:
        return self.harvester.wait_for_card_shift(pt, pre_frame)

    def _group_cards_by_row(self, cards: List[HarvestCard]) -> List[List[HarvestCard]]:
        return self.harvester.group_cards_by_row(cards)

    def align_boundary_row_to_top(self, frame: np.ndarray, max_kg: float) -> Tuple[np.ndarray, bool]:
        return self.harvester.align_boundary_row_to_top(frame, max_kg)

    def can_harvest_list_scroll(self, cards: List[HarvestCard], frame: np.ndarray) -> bool:
        return self.harvester.can_harvest_list_scroll(cards, frame)

    def scroll_harvest_list_up(self, frame: np.ndarray, dy: Optional[int] = None) -> bool:
        return self.harvester.scroll_harvest_list_up(frame, dy=dy)

    def scroll_harvest_list_down(self, frame: np.ndarray, dy: Optional[int] = None) -> bool:
        return self.harvester.scroll_harvest_list_down(frame, dy=dy)

    def execute_harvest_round(self, frame: np.ndarray, max_kg: float) -> Tuple[bool, bool]:
        return self.harvester.execute_harvest_round(frame, max_kg)

    def execute_fast_harvest_round(self, frame: np.ndarray) -> Tuple[bool, bool]:
        return self.harvester.execute_fast_harvest_round(frame)

    def step_sell_cycle(self) -> bool:
        return self.seller.execute_sell_cycle()

    def _harvest_single_fruit(self, fruit_name: str, max_kg: float, exclude_mutation: bool = True) -> None:
        self.harvester.harvest_single_fruit(fruit_name, max_kg, exclude_mutation=exclude_mutation)

    def _harvest_multi_fruits_fast(self, fruit_names: List[str], exclude_mutation: bool = True) -> None:
        self.harvester.harvest_multi_fruits_fast(fruit_names, exclude_mutation=exclude_mutation)

    # --- Lifecycle & Main Orchestration Loop ---
    def start(self) -> None:
        if self.state not in (FarmState.STOPPED, FarmState.COMPLETED):
            return

        if not getattr(self, "_templates_valid", True) or len(self._templates) == 0:
            self._log(f"❌ [KHỞI ĐỘNG THẤT BẠI] Thư viện ảnh mẫu nông trại rỗng hoặc thiếu file cốt lõi tại: {self.assets_dir}")
            self._log("💡 [KHẮC PHỤC] Hãy đảm bảo thư mục 'assets/farm' tồn tại và đầy đủ ảnh mẫu cạnh file chạy.")
            self._set_state(FarmState.STOPPED)
            return

        enabled_rules = self.cfg_mgr.get_enabled_rules()
        if not enabled_rules:
            self._log("⚠️ [LỖI] Chưa có loại quả nào được tích chọn trong cấu hình Nông trại!")
            return

        self.stats["harvested_count"] = 0
        self.stats["sell_cycles"] = 0
        self.stats["skipped_heavy_count"] = 0
        self._teleported_to_oliver = False
        self._bag_is_full = False

        self._stop_event = False
        self._pause_event = False
        self._set_state(FarmState.TELEPORTING)

        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="FarmEngineThread")
        self._thread.start()
        self._log(f"🚀 [NÔNG TRẠI] Bắt đầu chu trình tự động thu hoạch cho {len(enabled_rules)} loại quả đã chọn...")

    @property
    def _stop_requested(self) -> bool:
        return self._stop_event

    def stop(self) -> None:
        self._stop_event = True
        self._teleported_to_oliver = False
        self._set_state(FarmState.STOPPED)
        self._log("⏹ [NÔNG TRẠI] Đã dừng bot Nông trại.")

    def pause(self) -> None:
        self._pause_event = True
        self._set_state(FarmState.PAUSED)
        self._log("⏸ [NÔNG TRẠI] Đã tạm dừng.")

    def resume(self) -> None:
        self._pause_event = False
        self._set_state(FarmState.HARVESTING)
        self._log("▶ [NÔNG TRẠI] Tiếp tục chạy.")

    def _run_loop(self) -> None:
        enabled_rules = self.cfg_mgr.get_enabled_rules()
        cat_a = [r for r in enabled_rules if r.max_kg > 0.0]
        cat_b_exclude = [r for r in enabled_rules if r.max_kg <= 0.0 and r.exclude_mutation]
        cat_b_include = [r for r in enabled_rules if r.max_kg <= 0.0 and not r.exclude_mutation]

        if getattr(self, "audit_logger", None) is not None:
            try:
                self.audit_logger.start_session(
                    "farm",
                    header_meta={
                        "auto_sell": self.cfg_mgr.auto_sell,
                        "rules": [
                            {"name": r.name, "max_kg": r.max_kg, "exclude_mutation": r.exclude_mutation}
                            for r in enabled_rules
                        ],
                    },
                )
            except Exception:
                pass

        try:
            self._log(
                f"📋 [KẾ HOẠCH] {len(cat_a)} quả lọc kg (Nhóm 1), "
                f"{len(cat_b_exclude)} quả thu hết [Trừ ĐB], "
                f"{len(cat_b_include)} quả thu hết [Thu cả ĐB]."
            )

            for idx, rule in enumerate(cat_a):
                if self._stop_event:
                    break
                self.stats["current_fruit"] = rule.name
                self.stats["max_kg"] = rule.max_kg
                mut_lbl = "🛡️ Trừ ĐB" if rule.exclude_mutation else "⚡ Thu cả ĐB"
                self._log(f"👉 [NHÓM 1 - {idx + 1}/{len(cat_a)}] Thu hoạch '{rule.name}' (< {rule.max_kg:.2f} kg | {mut_lbl})...")

                harvested_before = self.stats["harvested_count"]
                if rule.exclude_mutation:
                    self._harvest_single_fruit(rule.name, rule.max_kg)
                else:
                    self._harvest_single_fruit(rule.name, rule.max_kg, exclude_mutation=False)
                harvested_in_round = self.stats["harvested_count"] - harvested_before

                if self._stop_event:
                    break

                if self.cfg_mgr.auto_sell and harvested_in_round > 0:
                    self._log(f"💰 [BÁN TỰ ĐỘNG] Đã thu {harvested_in_round} quả '{rule.name}'. Tự động bán tại Oliver trước khi đổi quả...")
                    self.step_sell_cycle()
                else:
                    self._log("🚪 [HOÀN TẤT QUẢ] Đóng bảng thu hoạch để trở về màn hình chính trước Oliver...")
                    self.close_harvest_window()

                time.sleep(1.0)

            for sub_idx, (sub_rules, excl_mut) in enumerate(((cat_b_exclude, True), (cat_b_include, False))):
                if not sub_rules or self._stop_event:
                    continue
                sub_names = [r.name for r in sub_rules]
                mut_lbl = "🛡️ Trừ ĐB" if excl_mut else "⚡ Thu cả ĐB"
                self.stats["current_fruit"] = f"Nhóm Thu Tự Do ({mut_lbl})"
                self.stats["max_kg"] = 0.0
                self._log(f"👉 [NHÓM 2.{sub_idx + 1} · {mut_lbl}] Bắt đầu thu hoạch tự do: {', '.join(sub_names)}...")

                harvested_before = self.stats["harvested_count"]
                if excl_mut:
                    self._harvest_multi_fruits_fast(sub_names)
                else:
                    self._harvest_multi_fruits_fast(sub_names, exclude_mutation=False)
                harvested_in_round = self.stats["harvested_count"] - harvested_before

                if not self._stop_event:
                    if self.cfg_mgr.auto_sell and harvested_in_round > 0:
                        self.step_sell_cycle()
                    else:
                        self.close_harvest_window()

            if self.cfg_mgr.auto_sell and not self._stop_event and self.stats["harvested_count"] > 0:
                f_check, _ = self.capturer.capture(None)
                sellable_now = self.count_sellable_crops_in_shop(f_check)
                if sellable_now > 0:
                    self._log("💰 [BÁN CUỐI CÙNG] Thực hiện đợt bán cuối cùng để làm sạch túi đồ...")
                    self.step_sell_cycle()

            if not self._stop_event:
                self._set_state(FarmState.COMPLETED)
                self._log(f"🎉 [HOÀN TẤT TOÀN BỘ] Thu hoạch: {self.stats['harvested_count']} quả | Bán: {self.stats['sell_cycles']} đợt.")

            self._set_state(FarmState.STOPPED)
        finally:
            if self.state != FarmState.STOPPED:
                self._set_state(FarmState.STOPPED)
            if getattr(self, "audit_logger", None) is not None:
                try:
                    self.audit_logger.end_session("farm", summary_meta=dict(self.stats))
                except Exception:
                    pass