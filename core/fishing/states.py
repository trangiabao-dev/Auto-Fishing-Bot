"""Concrete FSM State Handlers extracted from `BotEngine._run_loop`."""
from __future__ import annotations

import math
import os
import random
import time
from datetime import datetime
from typing import TYPE_CHECKING, Dict, Optional, Protocol, Tuple

import cv2
import numpy as np

from core.desktop_pet_avoid import is_pet_overlapping_head_roi
from core.detector import MatchResult
from core.fishing.models import BotState, LoopTimingConfig
from core.geometry import Rect
from core.scale_aware import clamp_scale, scaled_head_roi
from core.shape_veto import is_cloud_like

if TYPE_CHECKING:
    from core.fishing.engine import BotEngine


class IFishingStateHandler(Protocol):
    """Contract for an isolated Fishing FSM stage."""

    def execute(self, engine: "BotEngine", timing: LoopTimingConfig) -> Optional[BotState]: ...


def _beep_alert(freq: Optional[int] = None, duration_ms: int = 600) -> None:
    try:
        import winsound

        if freq is None:
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        else:
            winsound.Beep(freq, duration_ms)
    except Exception:
        pass


class CastStateHandler:
    """STAGE_1: Scans for the Cast button, executes cast, and verifies closed-loop water entry."""

    def execute(self, engine: "BotEngine", timing: LoopTimingConfig) -> Optional[BotState]:
        engine._log(f"[{engine.state.value}] Đang quét tìm nút Quăng Cần...")
        stage1_start = time.time()
        cast_attempt = 0

        while not engine._stop_event.is_set() and not engine._pause_event.is_set():
            frame_full, off_full = engine.capturer.capture(None)
            now = time.time()
            elapsed_st1 = now - stage1_start

            sc1 = engine.scanner.scan(frame_full, origin=off_full)
            if engine.emulator_mode and not sc1["keep"].found:
                bk1 = engine._detect_emulator_fish_card_keep(frame_full, origin=off_full)
                if bk1 is not None:
                    sc1["keep"] = bk1

            is_bag_full, _ = engine._is_genuine_bag_full(frame_full, off_full, sc1["bag_toast"], sc1["bag_speech"])
            if is_bag_full:
                engine._log("🛑 [TÚI ĐỒ ĐÃ ĐẦY] Game báo túi đã đầy! Dừng bot an toàn để bạn đi bán cá.")
                _beep_alert()
                engine.stop()
                return BotState.STOPPED

            if sc1["repair_title"].found or sc1["done_title"].found or sc1["ok"].found:
                engine._log("⚠️ [TỰ SỬA TRẠNG THÁI] Bảng sửa cần đang mở! -> Vào thẳng BƯỚC SỬA CẦN...")
                return BotState.STAGE_REPAIR

            if (
                sc1["keep"].found
                or sc1["card_open"].found
                or sc1["card_prompt"].found
                or sc1["card_ok"].found
                or sc1["card_title"].found
            ):
                engine._log("🔄 [TỰ SỬA TRẠNG THÁI] Phát hiện Popup nhận cá / Gói Thẻ đang mở! -> Vào thẳng BƯỚC 3...")
                return BotState.STAGE_3

            if engine._is_genuine_reel_visible(sc1.get("reel"), sc1.get("cast"), frame_full, off_full):
                reel_h1 = sc1["reel"]
                engine._last_img1_match = MatchResult(
                    found=True,
                    confidence=reel_h1.score,
                    x=reel_h1.x,
                    y=reel_h1.y,
                    w=reel_h1.w,
                    h=reel_h1.h,
                    template_name=reel_h1.template,
                )
                engine._log(
                    f"🔄 [TỰ SỬA TRẠNG THÁI] Nút Giật Cần đang hiện ({reel_h1.score:.2f})! Màn hình báo đang câu cá -> Vào thẳng BƯỚC 2..."
                )
                return BotState.STAGE_2

            if sc1["cast"].found:
                cast_hit = sc1["cast"]
                cand_center = (cast_hit.x + cast_hit.w // 2, cast_hit.y + cast_hit.h // 2)
                verify_res = engine.cast_guard.verify_candidate(
                    cand_center,
                    cast_hit.score,
                    origin=off_full,
                    frame_wh=(frame_full.shape[1], frame_full.shape[0]),
                )
                if not verify_res.valid:
                    engine._log(f"⚠️ [CHẶN CLICK NHẦM] Từ chối vị trí quăng cần tại {cand_center} ({verify_res.veto_reason})")
                    time.sleep(0.04)
                    continue

                engine.watchdog.note_progress("cast")
                match1 = MatchResult(
                    found=True,
                    confidence=cast_hit.score,
                    x=cast_hit.x,
                    y=cast_hit.y,
                    w=cast_hit.w,
                    h=cast_hit.h,
                    template_name=cast_hit.template,
                )
                engine._last_img1_match = match1

                cast_attempt += 1
                engine.input_sim.focus_game_window()

                if engine.control_mode == "emulator_click":
                    safe_x, safe_y = engine.cast_guard.get_safe_click_point(cand_center)
                    engine._log(
                        f" -> [GIẢ LẬP] Đã thấy nút Quăng Cần ({match1.template_name}, {match1.confidence:.2f}). Click an toàn tại ({safe_x}, {safe_y})..."
                    )
                    engine.input_sim.click(safe_x, safe_y, hold_min_ms=timing.hold_min_ms, hold_max_ms=timing.hold_max_ms)
                elif cast_attempt == 1:
                    engine._log(
                        f" -> Đã thấy nút Quăng Cần ({match1.template_name}, độ khớp {match1.confidence:.2f}). Bấm phím F để quăng cần (DirectInput, né chuột 100%)..."
                    )
                    engine.input_sim.press_key("f", hold_min_ms=60, hold_max_ms=100)
                else:
                    engine._log(
                        f"⚠️ [THỬ LẠI QUĂNG CẦN - LẦN {cast_attempt}] Giữ phím F lâu hơn (150ms) để chắc chắn quăng cần (DirectInput, né chuột 100%)..."
                    )
                    engine.input_sim.press_key("f", hold_min_ms=120, hold_max_ms=180)

                next_state = self._verify_post_cast(engine)
                if next_state is not None:
                    engine._f_miss_count = 0
                    if next_state != BotState.STOPPED:
                        time.sleep(random.uniform(0.15, 0.25))
                    return next_state

                engine._f_miss_count = getattr(engine, "_f_miss_count", 0) + 1
                if engine._f_miss_count >= 3:
                    engine._log(
                        "⚠️ [CHƯA CẦM CẦN CÂU?] Bấm F liên tiếp nhưng không có phản hồi! Hãy chắc chắn nhân vật ĐANG CẦM CẦN CÂU TRÊN TAY [chọn cần câu trên thanh hotbar]!"
                    )
                else:
                    engine._log(
                        "⚠️ [HỤT LỆNH / LAG] Bấm F nhưng nút Quăng Cần vẫn còn nguyên và không có phản hồi! Giữ BƯỚC 1 thử lại..."
                    )
                time.sleep(random.uniform(0.3, 0.5))

            if engine.watchdog.warn_due(30):
                stuck_dir = os.path.join("corpus", "stuck")
                os.makedirs(stuck_dir, exist_ok=True)
                ts = datetime.now().strftime("%H%M%S")
                stuck_path = os.path.join(stuck_dir, f"{ts}.jpg")
                cv2.imwrite(stuck_path, frame_full)
                if getattr(engine, "audit_logger", None) is not None:
                    engine.audit_logger.capture_snapshot(
                        "fishing",
                        frame_full,
                        reason="stage1_stuck_30s",
                        extra={"cast_score": round(float(sc1["cast"].score), 3)},
                    )
                engine._log(
                    f"⚠️ [KẸT >30s] Bot chưa có tiến triển trong 30s (Quăng={sc1['cast'].score:.2f})! Đã lưu ảnh hiện tại vào {stuck_path}"
                )

            if engine.watchdog.stalled():
                engine._log("🚨 [KẸT >90s] Không có tiến triển trong 90s! Tự động dừng bot để bảo vệ an toàn.")
                _beep_alert(1000, 600)
                engine.stop()
                return BotState.STOPPED

            if elapsed_st1 > 3.5:
                stage1_start = time.time()

            time.sleep(0.04)
        return None

    def _verify_post_cast(self, engine: "BotEngine") -> Optional[BotState]:
        post_cast_start = time.time()
        cast_disappear_count = 0
        while (time.time() - post_cast_start) < 1.8:
            if engine._stop_event.is_set() or engine._pause_event.is_set():
                break
            time.sleep(0.06)
            f_post, o_post = engine.capturer.capture(None)
            sc_post = engine.scanner.scan(f_post, origin=o_post)
            if engine.emulator_mode and not sc_post["keep"].found:
                bkp = engine._detect_emulator_fish_card_keep(f_post, origin=o_post)
                if bkp is not None:
                    sc_post["keep"] = bkp

            is_post_full, _ = engine._is_genuine_bag_full(f_post, o_post, sc_post["bag_toast"], sc_post["bag_speech"])
            if is_post_full:
                engine._log(
                    "🛑 [TÚI ĐỒ ĐÃ ĐẦY SAU KHI THẢ CẦN] Game báo 'Không thể bắt cá vì túi đã đầy'! Dừng bot an toàn để bạn đi bán cá."
                )
                _beep_alert()
                engine.stop()
                return BotState.STOPPED

            if sc_post["repair_title"].found or sc_post["done_title"].found or sc_post["ok"].found:
                engine._log("⚠️ [PHẢN HỒI SAU KHI BẤM F] Game hiện bảng Sửa Cần! Vào thẳng bước sửa cần, KHÔNG quăng tiếp...")
                return BotState.STAGE_REPAIR

            if sc_post["keep"].found:
                engine._log("🔄 [PHẢN HỒI SAU KHI BẤM F] Popup 'Bảo quản' xuất hiện! Vào thẳng BƯỚC 3...")
                return BotState.STAGE_3

            if engine._is_genuine_reel_visible(sc_post.get("reel"), sc_post.get("cast"), f_post, o_post):
                engine._log(
                    f"🎣 [XÁC NHẬN VÀO NƯỚC] Đã thấy nút Giật Cần ({sc_post['reel'].score:.2f}) -> Cần đã ở dưới nước, vào BƯỚC 2!"
                )
                return BotState.STAGE_2

            if not sc_post["cast"].found:
                cast_disappear_count += 1
                if cast_disappear_count >= 3:
                    engine._log("🎣 [XÁC NHẬN VÀO NƯỚC] Nút Quăng Cần đã biến mất -> Chuyển sang BƯỚC 2!")
                    return BotState.STAGE_2
            else:
                cast_disappear_count = 0
        return None


class WaitBiteStateHandler:
    """STAGE_2: Tracks player head ROI at ~33 FPS, detects exclamation mark '!', and reels."""

    def execute(self, engine: "BotEngine", timing: LoopTimingConfig) -> Optional[BotState]:
        templates = engine.config.get("templates", {})
        thresholds = engine.config.get("thresholds", {})
        delays = engine.config.get("delays", {})

        thresh2 = thresholds.get("b2_cham_than") or thresholds.get("img2", 0.72)
        timeout_sec = delays.get("stage2_wait_timeout_sec", 120)
        relocate_interval = 1.5

        start_wait_time = time.time()
        found_img2 = False

        effective_region = engine._last_good_head_roi
        is_first_locate = True
        last_locate_time = 0.0
        top_bite_score = 0.0
        top_bite_template = "None"
        top_matches_dict: Dict[str, float] = {}
        last_head_frame: Optional[np.ndarray] = None
        last_warn_time = 0.0
        last_roi_move_time = start_wait_time
        roi_jump_streak = 0
        pending_jump_roi = None

        btn_path = templates.get("b2_giat_can") or templates.get("img2_btn") or templates.get("img1")
        reel_floor = thresholds.get("b2_giat_can_locate", 0.40)
        reel_match: Optional[MatchResult] = None
        reel_ever_seen: bool = bool(
            engine._last_img1_match is not None
            and engine._last_img1_match.found
            and "giat_can" in (engine._last_img1_match.template_name or "").lower()
        )

        engine.static_veto.reset()
        engine.bite_detector.reset()
        engine.bite_policy.reset()
        last_det_hit = None
        active_cloud_box: Optional[Rect] = None
        active_cloud_time: float = -1e9
        lost_start_time: Optional[float] = None
        center_fallback_logged: bool = False
        engine.recorder.begin_cast(effective_region, {"thresh2": thresh2})
        engine._log(f"[{engine.state.value}] Đang canh chừng Dấu Chấm Than (tần số cao, tối đa {timeout_sec}s)...")

        fast_scan_interval = 0.03
        scan_count = 0
        last_scan_t = None
        max_scan_gap = 0.0
        last_anomaly_check_time = start_wait_time

        best_candidate_head: Optional[np.ndarray] = None
        best_candidate_score: float = 0.0
        best_candidate_time: float = 0.0
        best_candidate_reason: str = ""
        full_frame: Optional[np.ndarray] = None
        full_offset: Tuple[int, int] = (0, 0)
        track_res = None
        loc = None

        while not engine._stop_event.is_set() and not engine._pause_event.is_set():
            if (time.time() - start_wait_time) > timeout_sec:
                engine._log(f"[HẾT GIỜ] Đã đợi {timeout_sec}s mà không thấy Dấu Chấm Than! Tự động kiểm tra lại màn hình...")
                engine.recorder.dump("timeout")
                try:
                    timeout_full = engine.capturer.capture(None)[0]
                except Exception:
                    timeout_full = None
                p_info = {
                    "state": track_res.state if track_res is not None else "UNKNOWN",
                    "name": loc.name if loc is not None else "N/A",
                    "score": loc.score if loc is not None else 0.0,
                    "plate": loc.plate.to_tuple() if loc is not None else None,
                    "scale": loc.scale if loc is not None else 1.0,
                }
                b_info = {
                    "threshold": thresh2,
                    "top_score": top_bite_score,
                    "top_template": top_bite_template,
                    "matches": top_matches_dict,
                    "peak_time_s": best_candidate_time,
                    "peak_reason": best_candidate_reason
                    or (
                        "Không có tín hiệu giống dấu '!'"
                        if top_bite_score < 0.50
                        else f"Điểm cao nhất {top_bite_score:.2f} < Ngưỡng yêu cầu {thresh2:.2f}"
                    ),
                }
                case_id = engine.missed_logger.log_incident(
                    full_frame=timeout_full,
                    head_roi_frame=best_candidate_head if best_candidate_head is not None else last_head_frame,
                    head_roi_coords=effective_region,
                    reason=f"Hết thời gian chờ {timeout_sec}s mà không thấy dấu '!'",
                    plate_info=p_info,
                    bite_analysis=b_info,
                    duration_s=time.time() - start_wait_time,
                    scan_count=scan_count,
                )
                engine._log(f"📸 [GHI NHẬN HỤT CÁ] Đã chụp ảnh và lưu bộ debug vào 'debug_hut_ca' (Mã: {case_id})")
                init_state = engine._auto_detect_state()
                if init_state == BotState.STOPPED:
                    engine.stop()
                return init_state

            now = time.time()
            if now - last_locate_time >= relocate_interval:
                last_locate_time = now
                full_frame, full_offset = engine.capturer.capture(None)

                bot_exclude_rects = engine._get_bot_exclude_rects()
                if bot_exclude_rects:
                    track_res = engine.plate_tracker.update(full_frame, full_offset, exclude_rects=bot_exclude_rects)
                else:
                    track_res = engine.plate_tracker.update(full_frame, full_offset)
                if track_res.state == "LOST":
                    if lost_start_time is None:
                        lost_start_time = now
                    elif (now - lost_start_time) > 1.5:
                        engine.static_veto.reset()
                else:
                    lost_start_time = None
                if track_res.ambiguous:
                    engine._log(" -> [CẢNH BÁO] Phát hiện nhiều người chơi có tên màu xanh tương tự. Giữ nguyên mục tiêu hiện tại.")
                loc = track_res.hit
                if (track_res.state == "TRACKING" or effective_region is None or is_first_locate) and loc is not None:
                    s_roi = scaled_head_roi(loc.plate, loc.scale, above=230, below=24, pad_x=45)
                    cx = loc.plate.x + loc.plate.w // 2
                    max_w = int(round(190 * loc.scale))
                    if s_roi.w > max_w:
                        s_roi = Rect(cx - max_w // 2, s_roi.y, max_w, s_roi.h)
                    new_roi = engine._clamp_region(s_roi.to_tuple(), full_frame, full_offset)
                    new_roi = engine._trim_bot_window_from_roi(new_roi, bot_exclude_rects)
                    if effective_region is None or is_first_locate:
                        is_first_locate = False
                        effective_region = engine._last_good_head_roi = new_roi
                        engine._log(f" -> Định vị nhân vật '{loc.name}' (độ khớp {loc.score:.2f}, scale {loc.scale:.2f}): vùng đầu = {new_roi}")
                        last_roi_move_time = now
                        engine.bite_detector.reset()
                        roi_jump_streak = 0
                        pending_jump_roi = None
                    else:
                        dist = math.hypot(new_roi[0] - effective_region[0], new_roi[1] - effective_region[1])
                        frame_cx = full_offset[0] + full_frame.shape[1] / 2.0
                        is_center_player = loc.score >= 0.75 and abs(cx - frame_cx) <= 0.08 * full_frame.shape[1]
                        if dist <= 35 or is_center_player:
                            if is_center_player and dist > 35:
                                engine._log(f" -> [ĐỊNH VỊ NHANH] Cập nhật ngay vị trí nhân vật chính chủ trên thuyền: vùng đầu = {new_roi}")
                                last_roi_move_time = now
                                engine.bite_detector.reset()
                            effective_region = engine._last_good_head_roi = new_roi
                            roi_jump_streak = 0
                            pending_jump_roi = None
                        else:
                            if (
                                pending_jump_roi is not None
                                and math.hypot(new_roi[0] - pending_jump_roi[0], new_roi[1] - pending_jump_roi[1]) <= 45
                            ):
                                roi_jump_streak += 1
                            else:
                                roi_jump_streak = 1
                                pending_jump_roi = new_roi

                            if roi_jump_streak >= 2:
                                engine._log(f" -> [XOAY CAMERA] Xác nhận vị trí mới của '{loc.name}': vùng đầu = {new_roi}")
                                effective_region = engine._last_good_head_roi = new_roi
                                last_roi_move_time = now
                                engine.bite_detector.reset()
                                roi_jump_streak = 0
                                pending_jump_roi = None

                if reel_match is None:
                    cand = engine._locate_reel_button(full_frame, full_offset, btn_path, reel_floor)
                    if cand.found:
                        engine._log(
                            f" -> Đã định vị nút Giật Cần tại ({cand.x}, {cand.y}) {cand.w}x{cand.h} (độ khớp {cand.confidence:.2f})"
                        )
                        reel_match = cand
                        reel_ever_seen = True

                if (now - start_wait_time) > 1.5 and (now - last_anomaly_check_time) >= 1.2:
                    last_anomaly_check_time = now
                    sc2, reel_vis = engine._scan_stage2_anomalies(full_frame, full_offset)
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
                    is_bag2, _ = engine._is_genuine_bag_full(full_frame, full_offset, sc2["bag_toast"], sc2["bag_speech"])
                    if is_bag2:
                        engine._log("🛑 [TÚI ĐỒ ĐÃ ĐẦY] Game báo túi đã đầy! Dừng bot an toàn để bạn đi bán cá.")
                        _beep_alert()
                        engine.stop()
                        return BotState.STOPPED

                    if sc2["repair_title"].found or sc2["done_title"].found or sc2["ok"].found:
                        engine._log("⚠️ Cần câu bị hỏng (phát hiện bảng sửa cần)! Vào bước sửa cần...")
                        return BotState.STAGE_REPAIR

                    if sc2["keep"].found:
                        engine._log(
                            f"🔄 [TỰ SỬA TRẠNG THÁI] Popup 'Bảo quản' ({sc2['keep'].score:.2f}) đã mở sẵn! Vào thẳng BƯỚC 3..."
                        )
                        return BotState.STAGE_3

                    if engine._is_genuine_rod_retracted(sc2, full_frame, full_offset):
                        wait_duration = time.time() - start_wait_time
                        if wait_duration < 6.0:
                            engine._log(
                                f"⚠️ [HỤT LỆNH QUĂNG CẦN] Cần chưa vào nước sau {wait_duration:.1f}s (Nút Quăng Cần vẫn còn, khớp {sc2['cast'].score:.2f})! Quay về BƯỚC 1 quăng lại..."
                            )
                            return BotState.STAGE_1

                        engine.stats["lost_before_bite"] += 1
                        p_info = {
                            "state": track_res.state if track_res is not None else "UNKNOWN",
                            "name": loc.name if loc is not None else "N/A",
                            "score": loc.score if loc is not None else 0.0,
                            "plate": loc.plate.to_tuple() if loc is not None else None,
                            "scale": loc.scale if loc is not None else 1.0,
                        }
                        b_info = {
                            "threshold": thresh2,
                            "top_score": top_bite_score,
                            "top_template": top_bite_template,
                            "matches": top_matches_dict,
                            "peak_time_s": best_candidate_time,
                            "peak_reason": best_candidate_reason
                            or (
                                "Không có tín hiệu giống dấu '!'"
                                if top_bite_score < 0.50
                                else f"Điểm cao nhất {top_bite_score:.2f} < Ngưỡng yêu cầu {thresh2:.2f}"
                            ),
                        }
                        case_id = engine.missed_logger.log_incident(
                            full_frame=full_frame,
                            head_roi_frame=best_candidate_head if best_candidate_head is not None else last_head_frame,
                            head_roi_coords=effective_region,
                            reason="Cần câu bị giật lên lại sau khi ngâm mồi (Cá thoát / Chưa phát hiện dấu '!')",
                            plate_info=p_info,
                            bite_analysis=b_info,
                            duration_s=wait_duration,
                            scan_count=scan_count,
                        )
                        engine._log(
                            f"⚠️ Cần câu bị giật lên lại / cá thoát (Nút Quăng Cần hiện lại sau {wait_duration:.1f}s, khớp {sc2['cast'].score:.2f})!"
                        )
                        engine._log(f"📸 [GHI NHẬN HỤT CÁ] Đã chụp ảnh và lưu bộ debug vào 'debug_hut_ca' (Mã: {case_id})")
                        engine._log_stats()
                        return BotState.STAGE_1

            if effective_region is None:
                if engine._last_good_head_roi is not None:
                    effective_region = engine._last_good_head_roi
                elif (now - start_wait_time) >= 2.0 and full_frame is not None:
                    effective_region = engine._compute_cold_start_center_roi(
                        full_frame,
                        full_offset,
                        engine._get_bot_exclude_rects(),
                    )
                    if effective_region is not None and not center_fallback_logged:
                        center_fallback_logged = True
                        engine._log(
                            f" -> [TỰ ĐỘNG TÂM MÀN HÌNH] Tên nhân vật đang ẩn/bị che -> Quét vùng đầu giữa màn hình {effective_region}"
                        )
                else:
                    if now - last_warn_time > 5.0:
                        engine._log(" -> [CẢNH BÁO] Chưa định vị được nhân vật (tên bị che hoặc ngoài màn hình). Đang thử lại...")
                        last_warn_time = now
                    time.sleep(fast_scan_interval)
                    continue

            if effective_region is not None:
                engine.current_head_roi = effective_region

            frame, offset = engine.capturer.capture(effective_region)
            last_head_frame = frame

            engine.static_veto.observe(frame, offset)

            t_det = time.time()
            det_raw = engine.bite_detector.update(frame, t_det, scale=(loc.scale if loc is not None else None))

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
                bm = engine.bite_bank.best_match(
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

                    if bm.score > best_candidate_score:
                        best_candidate_score = bm.score
                        best_candidate_head = frame.copy()
                        best_candidate_time = round(now - start_wait_time, 2)
                        if bm.score < thresh2:
                            best_candidate_reason = f"Điểm số ({bm.score:.2f}) thấp hơn ngưỡng kích hoạt ({thresh2:.2f})"

                if bm is not None and bm.score >= thresh2:
                    vetoed_reason = None
                    if bm.y < 2 or (bm.y + bm.h) > (frame.shape[0] - 2):
                        vetoed_reason = f"Bị loại do dính biên ROI (y={bm.y}, h={bm.h} trên ROI cao {frame.shape[0]})"
                        bm = None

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

                    if bm is not None:
                        patch_bgr = frame[bm.y:bm.y + bm.h, bm.x:bm.x + bm.w]
                        if patch_bgr.size > 0:
                            hsv_p = cv2.cvtColor(patch_bgr, cv2.COLOR_BGR2HSV)
                            max_v = int(hsv_p[:, :, 2].max())
                            if max_v < 135:
                                vetoed_reason = (
                                    f"Bị loại bởi bộ lọc phát quang (Độ sáng V={max_v} < 135, nghi bóng râm/bùn tối)"
                                )
                                bm = None

                    if (
                        bm is not None
                        and not getattr(bm, "inverted", False)
                        and hasattr(engine, "bite_bank")
                        and hasattr(engine.bite_bank, "color_score")
                        and bm.score < 0.85
                    ):
                        patch_bgr = frame[bm.y:bm.y + bm.h, bm.x:bm.x + bm.w]
                        c_score = engine.bite_bank.color_score(patch_bgr, bm.name)
                        if c_score < 0.65:
                            vetoed_reason = f"Bị loại do sai màu sắc BGR (color_score={c_score:.2f} < 0.65, nghi nước phẳng/tóc)"
                            bm = None

                    if bm is not None:
                        gx, gy = offset[0] + bm.x, offset[1] + bm.y
                        veto_res = engine.static_veto.is_static(Rect(gx, gy, bm.w, bm.h), bm.score, bm.template)
                        if veto_res.static:
                            engine.stats["static_vetoed"] = engine.stats.get("static_vetoed", 0) + 1
                            engine._log(
                                f" -> [CHẶN VẬT TĨNH] Bỏ qua '{bm.name}' (khớp {bm.score:.2f}) tại ({gx}, {gy}) vì đã tồn tại từ {veto_res.ref_age:.1f}s trước (điểm cũ {veto_res.ref_score:.2f})"
                            )
                            vetoed_reason = f"Bị chặn bởi StaticVeto (Vật thể tĩnh tồn tại từ {veto_res.ref_age:.1f}s trước)"
                        else:
                            cloud_res = is_cloud_like(frame, Rect(bm.x, bm.y, bm.w, bm.h))
                            hit_rect = Rect(bm.x, bm.y, bm.w, bm.h)
                            in_active_cloud = (
                                active_cloud_box is not None
                                and (now - active_cloud_time) < 2.0
                                and active_cloud_box.contains(hit_rect.center)
                            )

                            if cloud_res.cloud_like or in_active_cloud:
                                engine.stats["shape_vetoed"] = engine.stats.get("shape_vetoed", 0) + 1
                                if cloud_res.cloud_like and cloud_res.blob is not None:
                                    active_cloud_box = cloud_res.blob
                                    active_cloud_time = now
                                    engine._log(
                                        f" -> [CHẶN BONG BÓNG] Bỏ qua bong bóng mong muốn/nhiệm vụ (đám mây {cloud_res.blob.w}x{cloud_res.blob.h}, aspect {cloud_res.aspect:.2f})"
                                    )
                                    vetoed_reason = (
                                        f"Bị chặn bởi CloudVeto (Bong bóng dạng mây {cloud_res.blob.w}x{cloud_res.blob.h})"
                                    )
                                else:
                                    active_cloud_time = now
                                    engine._log(
                                        f" -> [CHẶN BONG BÓNG] Bỏ qua điểm chạm nằm trong vùng bong bóng đang duy trì ({bm.name} tại {bm.x}, {bm.y})"
                                    )
                                    vetoed_reason = "Bị chặn bởi CloudVeto (Trùng vùng bong bóng nhiệm vụ đang duy trì)"
                            else:
                                match2 = MatchResult(
                                    found=True,
                                    confidence=bm.score,
                                    x=gx,
                                    y=gy,
                                    w=bm.w,
                                    h=bm.h,
                                    template_name=bm.name,
                                )
                                if hasattr(engine, "outcome_recorder") and engine.outcome_recorder is not None:
                                    engine.outcome_recorder.note_hit(
                                        x=gx, y=gy, w=bm.w, h=bm.h, score=round(bm.score, 3), template=bm.name
                                    )
                    if vetoed_reason and bm is not None and bm.score >= best_candidate_score:
                        best_candidate_reason = vetoed_reason

            det_hit = det_raw
            armed = (now - start_wait_time) >= 1.5 and (now - last_roi_move_time) >= 0.6
            if det_hit is not None and (
                not armed or is_cloud_like(frame, Rect(det_hit.x, det_hit.y, det_hit.w, det_hit.h)).cloud_like
            ):
                det_hit = None
            if det_hit is not None:
                last_det_hit = det_hit
            t_now = time.time()
            engine.bite_policy.note_detector(t_now, det_hit is not None)
            engine.bite_policy.note_template(t_now, match2.found)
            if det_hit is not None and not match2.found:
                engine._log(
                    f" -> [SHADOW:{engine.bite_policy.mode}] Detector thấy '!' mà template không thấy: "
                    f"tương phản {det_hit.contrast:.0f}, {det_hit.w}x{det_hit.h}, fill {det_hit.fill:.2f}"
                )
            if engine.bite_policy.should_reel(t_now):
                if not match2.found and last_det_hit is not None:
                    d = last_det_hit
                    match2 = MatchResult(
                        found=True,
                        confidence=1.0,
                        x=offset[0] + d.x,
                        y=offset[1] + d.y,
                        w=d.w,
                        h=d.h,
                        template_name="bite_detector",
                    )
            else:
                if not (match2.found and match2.confidence >= 0.82):
                    match2 = MatchResult(found=False)

            scan_t = time.time()
            if last_scan_t is not None:
                max_scan_gap = max(max_scan_gap, scan_t - last_scan_t)
            last_scan_t = scan_t

            engine.recorder.record(frame, match2.confidence, match2.template_name)
            scan_count += 1
            if scan_count % 8 == 0:
                engine.recorder.record_full(engine.capturer.capture(None)[0])
            mark = engine.recorder.consume_manual_request()
            if mark is not None:
                folder = engine.recorder.dump("manual_f3", mark_time=mark)
                engine._log(f" -> [F3] Đã lưu bằng chứng vào: {folder}")

            if match2.found:
                pet_box = engine.pet_rect_provider() if callable(engine.pet_rect_provider) else None
                if pet_box is not None and is_pet_overlapping_head_roi(pet_box, effective_region):
                    engine._log(
                        " -> [BẢO VỆ PET] Pet đang nằm trong vùng đầu và tự chạy ra -> Bỏ qua nhịp giật để không giật nhầm!"
                    )
                    time.sleep(fast_scan_interval)
                    continue
                engine._reel_det_agreed = engine.bite_policy.detector_recent(time.time())
                engine._last_head_frame_at_bite = frame.copy() if frame is not None else None
                engine._last_bite_score = match2.confidence
                engine._last_bite_tpl = match2.template_name
                engine.stats["bite_seen"] += 1
                engine._log(
                    f" -> PHÁT HIỆN DẤU CHẤM THAN TRÊN ĐẦU! (Độ khớp: {match2.confidence:.2f} [{match2.template_name}] tại {match2.x}, {match2.y})"
                )
                found_img2 = True
                break

            time.sleep(fast_scan_interval)

        if max_scan_gap > 0.25:
            engine._log(
                f" -> [HIỆU NĂNG] Vòng quét '!' từng đứng {max_scan_gap * 1000:.0f}ms (phải < 250ms, dấu '!' chỉ hiện 400-600ms)"
            )

        if found_img2 and not engine._stop_event.is_set():
            target_match = reel_match
            if target_match is None and (btn_path or engine.emulator_mode):
                ff_loc, fo_loc = engine.capturer.capture(None)
                target_match = engine._locate_reel_button(ff_loc, fo_loc, btn_path, reel_floor)

            engine.watchdog.note_progress("reel")
            if engine.control_mode == "emulator_click":
                if target_match is None or not target_match.found:
                    ff_r, fo_r = engine.capturer.capture(None)
                    sr = engine.scanner.scan(ff_r, origin=fo_r, names=["reel"])["reel"]
                    if sr.found:
                        target_match = MatchResult(
                            found=True,
                            confidence=sr.score,
                            x=sr.x,
                            y=sr.y,
                            w=sr.w,
                            h=sr.h,
                            template_name=sr.template,
                        )
                if target_match is not None and target_match.found:
                    rx, ry = engine._emulator_box_click_point(
                        target_match.x, target_match.y, target_match.w, target_match.h, margin=12
                    )
                    engine._log(f" -> [GIẢ LẬP] KÍCH HOẠT: Click nút Giật Cần tại ({rx}, {ry})!")
                    engine.input_sim.click(rx, ry, hold_min_ms=30, hold_max_ms=60)
                else:
                    engine._log(" -> [GIẢ LẬP] Chưa định vị được nút Giật Cần, dự phòng bấm phím F...")
                    engine.input_sim.press_key("f", hold_min_ms=30, hold_max_ms=60)
            else:
                engine._reel_with_chat_unfocus_if_needed(reel_ever_seen=reel_ever_seen)

            return BotState.STAGE_3
        return None


class ReelKeepStateHandler:
    """STAGE_3: Handles fish keep popup, card packs, missed catches, and closed-loop recovery."""

    def execute(self, engine: "BotEngine", timing: LoopTimingConfig) -> Optional[BotState]:
        delays = engine.config.get("delays", {})
        thresholds = engine.config.get("thresholds", {})

        wait_sec = delays.get("stage3_wait_delay_sec", 0.0)
        if wait_sec > 0:
            engine._log(f"[{engine.state.value}] Nghỉ {wait_sec}s trước khi quét kết quả...")
            if not engine._sleep_with_check(wait_sec):
                return None

        engine._log(f"[{engine.state.value}] Đang quét tìm nút Bảo Quản hoặc trạng thái phục hồi...")
        timeout_stage3 = 10
        start_stage3 = time.time()

        while not engine._stop_event.is_set() and not engine._pause_event.is_set():
            now = time.time()
            elapsed_st3 = now - start_stage3
            if elapsed_st3 > timeout_stage3:
                engine._log("[HẾT GIỜ] Không tìm thấy nút Bảo Quản sau 10s! Tự động kiểm tra lại màn hình...")
                init_state = engine._auto_detect_state()
                if init_state == BotState.STOPPED:
                    engine.stop()
                return init_state

            frame3, offset3 = engine.capturer.capture(None)
            sc3 = engine.scanner.scan(frame3, origin=offset3)
            if engine.emulator_mode and not sc3["keep"].found:
                bk3 = engine._detect_emulator_fish_card_keep(frame3, origin=offset3)
                if bk3 is not None:
                    sc3["keep"] = bk3

            if sc3["keep"].found:
                engine.watchdog.note_progress("keep")
                engine._log(f" -> Đã thấy popup Bảo Quản ({sc3['keep'].template}, độ khớp {sc3['keep'].score:.2f}).")
                if engine.control_mode == "emulator_click":
                    kh = sc3["keep"]
                    kx, ky = engine._emulator_keep_click_point(kh)
                    engine._log(
                        f" -> [GIẢ LẬP] Click ngẫu nhiên trong lõi an toàn nút Bảo Quản tại ({kx}, {ky}) (né Khoe/Bán)..."
                    )
                    engine.input_sim.click(kx, ky, hold_min_ms=timing.hold_min_ms, hold_max_ms=timing.hold_max_ms)
                else:
                    engine._log(
                        " -> [AN TOÀN TUYỆT ĐỐI] Gửi phím SPACE để nhận cá (triệt tiêu 100% rủi ro click nhầm Khoe hoặc Bán)..."
                    )
                    engine.input_sim.press_key("space")
                engine.stats["caught"] += 1
                engine.stats["caught_det_agreed" if engine._reel_det_agreed else "caught_det_missed"] += 1
                engine._log_stats()
                if engine.on_fish_caught:
                    try:
                        engine.on_fish_caught()
                    except Exception:
                        pass
                time.sleep(random.uniform(0.20, 0.35))
                engine._log("🔄 HOÀN THÀNH 1 VÒNG CÂU! Tự chuyển vòng mới...")
                return BotState.STAGE_1

            if sc3["card_open"].found:
                engine.watchdog.note_progress("card_open")
                engine._log(
                    f"🎁 [GÓI THẺ CÂU ĐƯỢC] Phát hiện túi thẻ ({sc3['card_open'].template}, khớp {sc3['card_open'].score:.2f})!"
                )
                engine._log(" -> Click nút 'MỞ' để bắt đầu mở các thẻ...")
                mo_x, mo_y = engine._emulator_box_click_point(
                    sc3["card_open"].x, sc3["card_open"].y, sc3["card_open"].w, sc3["card_open"].h, margin=6
                )
                engine.input_sim.click(mo_x, mo_y)
                time.sleep(0.5)
                self._open_card_pack_loop(engine)
                engine.stats["caught"] = engine.stats.get("caught", 0) + 1
                engine._log("🔄 MỞ TÚI THẺ THÀNH CÔNG! Quay lại BƯỚC 1 để tiếp tục quăng cần...")
                return BotState.STAGE_1

            if sc3["card_prompt"].found:
                engine._log("🃏 [GÓI THẺ ĐANG MỞ] Đang ở màn hình lật thẻ -> Lật thẻ...")
                if engine.control_mode == "emulator_click":
                    cx, cy = engine._emulator_box_click_point(
                        offset3[0] + int(frame3.shape[1] * 0.40),
                        offset3[1] + int(frame3.shape[0] * 0.46),
                        int(frame3.shape[1] * 0.20),
                        int(frame3.shape[0] * 0.16),
                        margin=6,
                    )
                    engine.input_sim.click(cx, cy)
                else:
                    engine.input_sim.press_key("space")
                time.sleep(0.4)

            if sc3["card_ok"].found or sc3["card_title"].found:
                engine._log("✨ [KẾT QUẢ GÓI THẺ] Màn hình KẾT QUẢ đang mở -> Quay lại câu cá...")
                if engine.control_mode == "emulator_click":
                    if sc3["card_ok"].found:
                        cok3 = sc3["card_ok"]
                        cx, cy = engine._emulator_box_click_point(cok3.x, cok3.y, cok3.w, cok3.h, margin=6)
                    else:
                        cx, cy = engine._emulator_box_click_point(
                            offset3[0] + int(frame3.shape[1] * 0.40),
                            offset3[1] + int(frame3.shape[0] * 0.46),
                            int(frame3.shape[1] * 0.20),
                            int(frame3.shape[0] * 0.16),
                            margin=6,
                        )
                    engine.input_sim.click(cx, cy)
                else:
                    engine.input_sim.press_key("space")
                time.sleep(0.6)
                return BotState.STAGE_1

            is_bag3, _ = engine._is_genuine_bag_full(frame3, offset3, sc3["bag_toast"], sc3["bag_speech"])
            if is_bag3:
                engine._log("🛑 [TÚI ĐỒ ĐÃ ĐẦY] Game báo túi đã đầy! Dừng bot an toàn để bạn đi bán cá.")
                _beep_alert()
                engine.stop()
                return BotState.STOPPED

            if sc3["repair_title"].found or sc3["done_title"].found or sc3["ok"].found:
                engine._log("⚠️ Cần câu bị hỏng (phát hiện bảng sửa cần)! Vào bước sửa cần...")
                return BotState.STAGE_REPAIR

            if sc3["cast"].found:
                engine.stats["missed_after_click"] += 1
                engine.stats["miss_det_agreed" if engine._reel_det_agreed else "miss_det_rejected"] += 1
                last_pl = engine.plate_tracker._last if hasattr(engine, "plate_tracker") else None
                case_id = engine.missed_logger.log_incident(
                    full_frame=frame3,
                    head_roi_frame=engine._last_head_frame_at_bite,
                    head_roi_coords=engine._last_good_head_roi,
                    reason="Giật cần nhưng hụt cá / đứt dây (Thấy '!' nhưng không hiện popup Bảo Quản)",
                    plate_info={
                        "name": last_pl.name if last_pl else "N/A",
                        "state": "REELED_MISSED",
                        "score": last_pl.score if last_pl else 0.0,
                        "plate": last_pl.plate.to_tuple() if last_pl else None,
                        "scale": last_pl.scale if last_pl else 1.0,
                    },
                    bite_analysis={
                        "threshold": thresholds.get("b2_cham_than", 0.72),
                        "top_score": engine._last_bite_score,
                        "top_template": engine._last_bite_tpl,
                    },
                    duration_s=elapsed_st3,
                    scan_count=0,
                )
                engine._log(f"⚠️ [ĐỨT DÂY / HỤT CÁ] Nút Quăng Cần ({sc3['cast'].template}, {sc3['cast'].score:.2f}) đã mở lại!")
                engine._log(f"📸 [GHI NHẬN HỤT CÁ] Đã chụp ảnh và lưu bộ debug vào 'debug_hut_ca' (Mã: {case_id})")
                engine._log_stats()
                return BotState.STAGE_1

            if elapsed_st3 > 0.8 and engine._is_genuine_reel_visible(sc3.get("reel"), sc3.get("cast"), frame3, offset3):
                engine._log(
                    f"🔄 [TỰ SỬA TRẠNG THÁI] Nút Giật Cần vẫn còn ({sc3['reel'].score:.2f})! Màn hình chứng minh vẫn đang câu cá -> Quay lại BƯỚC 2 canh cá tiếp..."
                )
                return BotState.STAGE_2

            time.sleep(0.04)
        return None

    def _open_card_pack_loop(self, engine: "BotEngine") -> None:
        card_open_start = time.time()
        last_space_press = 0.0
        while not engine._stop_event.is_set() and not engine._pause_event.is_set():
            if (time.time() - card_open_start) > 25.0:
                engine._log("⚠️ [HẾT GIỜ] Mở gói thẻ quá 25s! Thoát ra kiểm tra lại...")
                break

            f_card, o_card = engine.capturer.capture(None)
            sc_card = engine.scanner.scan(f_card, origin=o_card, names=["card_prompt", "card_ok", "card_title", "cast"])

            if sc_card["cast"].found:
                engine._log("🎣 Màn hình đã quay lại chế độ câu cá.")
                break

            if sc_card["card_ok"].found or sc_card["card_title"].found:
                engine._log("✨ [HOÀN TẤT MỞ THẺ] Đã mở hết thẻ! Màn hình KẾT QUẢ xuất hiện -> Đóng kết quả...")
                if engine.control_mode == "emulator_click":
                    if sc_card["card_ok"].found:
                        cok = sc_card["card_ok"]
                        cx, cy = engine._emulator_box_click_point(cok.x, cok.y, cok.w, cok.h, margin=6)
                    else:
                        cx, cy = engine._emulator_box_click_point(
                            o_card[0] + int(f_card.shape[1] * 0.40),
                            o_card[1] + int(f_card.shape[0] * 0.46),
                            int(f_card.shape[1] * 0.20),
                            int(f_card.shape[0] * 0.16),
                            margin=6,
                        )
                    engine.input_sim.click(cx, cy)
                else:
                    engine.input_sim.press_key("space")
                time.sleep(0.6)
                break

            if sc_card["card_prompt"].found:
                now_card = time.time()
                if now_card - last_space_press >= 0.4:
                    engine._log("🃏 Phát hiện prompt mở thẻ -> Mở thẻ tiếp theo...")
                    if engine.control_mode == "emulator_click":
                        cx, cy = engine._emulator_box_click_point(
                            o_card[0] + int(f_card.shape[1] * 0.40),
                            o_card[1] + int(f_card.shape[0] * 0.46),
                            int(f_card.shape[1] * 0.20),
                            int(f_card.shape[0] * 0.16),
                            margin=6,
                        )
                        engine.input_sim.click(cx, cy)
                    else:
                        engine.input_sim.press_key("space")
                    last_space_press = now_card
                    time.sleep(0.35)
                    continue

            time.sleep(0.06)


class RepairStateHandler:
    """STAGE_REPAIR: Executes 2-phase rod repair (click repair fee -> confirm OK/Space)."""

    def execute(self, engine: "BotEngine", timing: LoopTimingConfig) -> Optional[BotState]:
        engine._log("🔧 [BƯỚC PHỤ: Sửa Cần] Đang xử lý sửa cần câu tự động...")

        frame_init, off_init = engine.capturer.capture(None)
        sc_init = engine.scanner.scan(frame_init, origin=off_init, names=["done_title", "ok"])
        already_in_modal2 = sc_init["done_title"].found or sc_init["ok"].found

        repair_cash_clicked = already_in_modal2
        if already_in_modal2:
            engine._log(" -> Phát hiện bảng 'Sửa chữa hoàn thành' đã mở sẵn! Vào thẳng bước ấn SPACE.")

        if not repair_cash_clicked:
            start_repair = time.time()
            while not engine._stop_event.is_set() and not engine._pause_event.is_set():
                if (time.time() - start_repair) > 8.0:
                    engine._log("[HẾT GIỜ] Không tìm thấy nút sửa cần trong 8s. Tự động kiểm tra lại màn hình...")
                    init_state = engine._auto_detect_state()
                    if init_state == BotState.STOPPED:
                        engine.stop()
                    return init_state

                frame_r, off_r = engine.capturer.capture(None)
                sc_hits = engine.scanner.scan(
                    frame_r, origin=off_r, names=["done_title", "ok", "repair_title", "repair_btn"]
                )
                if sc_hits["done_title"].found or sc_hits["ok"].found:
                    engine._log(" -> Đã phát hiện bảng 'Sửa chữa hoàn thành'. Chuyển ngay sang bước ấn OK...")
                    repair_cash_clicked = True
                    break

                m_title = MatchResult(
                    found=sc_hits["repair_title"].found,
                    confidence=sc_hits["repair_title"].score,
                    x=sc_hits["repair_title"].x - off_r[0],
                    y=sc_hits["repair_title"].y - off_r[1],
                    w=sc_hits["repair_title"].w,
                    h=sc_hits["repair_title"].h,
                    template_name=sc_hits["repair_title"].template,
                )
                m_cash = MatchResult(
                    found=sc_hits["repair_btn"].found,
                    confidence=sc_hits["repair_btn"].score,
                    x=sc_hits["repair_btn"].x - off_r[0],
                    y=sc_hits["repair_btn"].y - off_r[1],
                    w=sc_hits["repair_btn"].w,
                    h=sc_hits["repair_btn"].h,
                    template_name=sc_hits["repair_btn"].template,
                )

                full_btn = engine._find_repair_button(frame_r, title_match=m_title, cash_match=m_cash)
                if full_btn is not None and full_btn.found:
                    full_btn.x += off_r[0]
                    full_btn.y += off_r[1]
                    cx, cy = engine.matcher.get_random_click_point(full_btn, margin=8)
                    engine._log(f" -> Đã định vị nút Sửa Cần ({full_btn.w}x{full_btn.h}). Click ngẫu nhiên khắp nút tại ({cx}, {cy})")
                    engine.input_sim.focus_game_window()
                    engine.input_sim.click(cx, cy, hold_min_ms=timing.hold_min_ms, hold_max_ms=timing.hold_max_ms)
                    repair_cash_clicked = True
                    time.sleep(random.uniform(0.6, 0.9))
                    break

                time.sleep(timing.scan_interval)

        if repair_cash_clicked and not engine._stop_event.is_set() and not engine._pause_event.is_set():
            engine._log(" -> Đang chờ bảng 'Sửa chữa hoàn thành' để bấm phím SPACE...")
            start_ok = time.time()
            ok_clicked = False

            while not engine._stop_event.is_set() and not engine._pause_event.is_set():
                if (time.time() - start_ok) > 8.0:
                    engine._log("[HẾT GIỜ] Không tìm thấy bảng hoàn thành trong 8s. Tự động kiểm tra lại màn hình...")
                    init_state = engine._auto_detect_state()
                    if init_state == BotState.STOPPED:
                        engine.stop()
                    return init_state

                frame_ok, off_ok = engine.capturer.capture(None)
                sc_ok_hits = engine.scanner.scan(frame_ok, origin=off_ok, names=["done_title", "ok"])

                btn_ok_match = None
                modal2_present = sc_ok_hits["done_title"].found or sc_ok_hits["ok"].found
                if not modal2_present or engine.control_mode == "emulator_click":
                    m_title_ht = MatchResult(
                        found=sc_ok_hits["done_title"].found,
                        confidence=sc_ok_hits["done_title"].score,
                        x=sc_ok_hits["done_title"].x - off_ok[0],
                        y=sc_ok_hits["done_title"].y - off_ok[1],
                        w=sc_ok_hits["done_title"].w,
                        h=sc_ok_hits["done_title"].h,
                        template_name=sc_ok_hits["done_title"].template,
                    )
                    btn_ok_match = engine._find_ok_button(frame_ok, title_match=m_title_ht, screen_offset=off_ok)
                    if btn_ok_match is not None and btn_ok_match.found:
                        modal2_present = True

                if modal2_present:
                    engine.input_sim.focus_game_window()
                    if engine.control_mode == "emulator_click":
                        if sc_ok_hits["ok"].found:
                            okx, oky = engine._emulator_box_click_point(
                                sc_ok_hits["ok"].x, sc_ok_hits["ok"].y, sc_ok_hits["ok"].w, sc_ok_hits["ok"].h, margin=6
                            )
                        elif btn_ok_match is not None and btn_ok_match.found:
                            okx, oky = engine._emulator_box_click_point(
                                btn_ok_match.x, btn_ok_match.y, btn_ok_match.w, btn_ok_match.h, margin=6
                            )
                        else:
                            okx, oky = None, None
                        if okx is not None:
                            engine._log(f" -> [GIẢ LẬP] Click nút OK sửa cần tại ({okx}, {oky})...")
                            engine.input_sim.click(okx, oky, hold_min_ms=timing.hold_min_ms, hold_max_ms=timing.hold_max_ms)
                        else:
                            engine.input_sim.press_key("space", hold_min_ms=50, hold_max_ms=90)
                    else:
                        engine._log(
                            " -> Đã phát hiện bảng 'Sửa chữa hoàn thành'. Bấm phím SPACE để xác nhận OK (DirectInput, né chuột 100%)..."
                        )
                        engine.input_sim.press_key("space", hold_min_ms=50, hold_max_ms=90)
                    ok_clicked = True
                    engine.watchdog.note_progress("repair-ok")
                    break

                time.sleep(timing.scan_interval)

            if ok_clicked:
                time.sleep(random.uniform(0.8, 1.2))
                engine._log("✅ SỬA CẦN HOÀN THÀNH VÀ ĐÃ BẤM SPACE! Quay lại BƯỚC 1 để tiếp tục quăng cần...")
                return BotState.STAGE_1
        return None