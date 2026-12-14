import os
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest

from bot_engine import BotEngine, BotState
from core.geometry import Rect
from core.plate_locator import PlateLocator, PlateTracker
from core.region_scan import ScanHit
from core.scale_aware import BiteTemplateBank


def test_occluded_reel_button_at_hud_anchor_prevents_stage1_stuck(monkeypatch):
    """Occluded reel at exact HUD anchor (>= 0.56) is recognized when cast is absent, across resolutions."""
    eng = BotEngine({"fishing": {"control_mode": "pc_keyboard"}})
    frame_1080 = np.zeros((1080, 1920, 3), dtype=np.uint8)
    frame_720 = np.zeros((720, 1280, 3), dtype=np.uint8)

    # 1. Partially occluded reel at HUD anchor (1699, 862) on 1920x1080 -> True
    reel_1080 = ScanHit(False, 0.628, 1699, 862, 90, 91, "inner_giat_can.png")
    cast_none = ScanHit(False, 0.52, 1762, 653, 58, 62, "inner_phao_cau.png")
    assert eng._is_genuine_reel_visible(reel_1080, cast_none, frame_1080, (0, 0)) is True

    # 2. Proportional HUD anchor on 1280x720 -> True
    reel_720 = ScanHit(
        False,
        0.61,
        int(round(1699 * 1280 / 1920)),
        int(round(862 * 720 / 1080)),
        int(round(90 * 1280 / 1920)),
        int(round(91 * 720 / 1080)),
        "inner_giat_can.png",
    )
    assert eng._is_genuine_reel_visible(reel_720, cast_none, frame_720, (0, 0)) is True

    # 3. Off-anchor reel at (1323, 686) on 1920x1080 -> False
    reel_off = ScanHit(False, 0.586, 1323, 686, 90, 91, "inner_giat_can.png")
    assert eng._is_genuine_reel_visible(reel_off, cast_none, frame_1080, (0, 0)) is False

    # 4. Low-score reel at HUD anchor (0.517 < 0.56) -> False
    reel_low = ScanHit(False, 0.517, 1716, 865, 90, 91, "inner_giat_can.png")
    assert eng._is_genuine_reel_visible(reel_low, cast_none, frame_1080, (0, 0)) is False

    # 5. Valid cast present at (1587, 725) -> False
    cast_valid = ScanHit(True, 0.81, 1587, 725, 58, 62, "inner_phao_cau.png")
    reel_occluded = ScanHit(False, 0.62, 1699, 862, 90, 91, "inner_giat_can.png")
    assert eng._is_genuine_reel_visible(reel_occluded, cast_valid, frame_1080, (0, 0)) is False

    # 6. Emulator mode on 1600x900 with origin=(10, 77)
    eng_emu = BotEngine({"fishing": {"control_mode": "emulator_click"}})
    frame_emu = np.zeros((900, 1600, 3), dtype=np.uint8)
    reel_emu = ScanHit(False, 0.61, 10 + 1359, 77 + 665, 101, 102, "inner_giat_can.png")
    assert eng_emu._is_genuine_reel_visible(reel_emu, cast_none, frame_emu, (10, 77)) is True

    # 7. _auto_detect_state sees occluded reel (0.628) -> STAGE_2
    monkeypatch.setattr(eng.capturer, "capture", lambda region=None: (frame_1080, (0, 0)))
    empty_hit = ScanHit(False, 0.0)
    monkeypatch.setattr(
        eng.scanner,
        "scan",
        lambda frame, origin=(0, 0), names=None: {
            "repair_title": empty_hit,
            "done_title": empty_hit,
            "ok": empty_hit,
            "keep": empty_hit,
            "card_open": empty_hit,
            "card_prompt": empty_hit,
            "card_title": empty_hit,
            "card_ok": empty_hit,
            "bag_toast": empty_hit,
            "bag_speech": empty_hit,
            "reel": reel_1080,
            "cast": cast_none,
        },
    )
    assert eng._auto_detect_state() == BotState.STAGE_2


def test_template_bank_corridor_blocks_neighbor_props_without_shadowing_real_bite():
    """Corridor filtering blocks off-axis/high neighbor props while detecting real centered bite."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tpl_dir = os.path.join(root, "assets", "B2_DangCau", "dau_cham_than")
    bank = BiteTemplateBank(tpl_dir, reference_scale=1.0)

    scale = 1.49
    roi_w, roi_h = 284, 380
    center_x = 142.0
    max_dx = 54.0 * scale
    min_y = int(343 - 162.0 * scale)  # 101

    roi = np.full((roi_h, roi_w, 3), (95, 65, 50), dtype=np.uint8)

    def _paste_scaled(tpl_name: str, x: int, y: int, alpha: float = 1.0) -> None:
        tpl = cv2.imread(os.path.join(tpl_dir, tpl_name))
        assert tpl is not None
        tw = int(round(tpl.shape[1] * scale))
        th = int(round(tpl.shape[0] * scale))
        resized = cv2.resize(tpl, (tw, th), interpolation=cv2.INTER_LINEAR)
        if alpha < 1.0:
            bg = roi[y:y + th, x:x + tw].astype(np.float32)
            fg = resized.astype(np.float32)
            roi[y:y + th, x:x + tw] = np.clip(bg * (1.0 - alpha) + fg * alpha, 0, 255).astype(np.uint8)
        else:
            roi[y:y + th, x:x + tw] = resized

    # Left-edge neighbor prop (mimicking 101603) + high-above neighbor prop (mimicking 101524)
    _paste_scaled("mautim_oaihuong.png", 18, 88, alpha=1.0)
    _paste_scaled("mautim_oaihuong.png", 124, 30, alpha=1.0)

    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    bm_decoy = bank.best_match(
        gray,
        scale,
        roi_bgr=roi,
        center_x=center_x,
        max_dx=max_dx,
        min_y=min_y,
    )
    assert bm_decoy is None or bm_decoy.score < 0.65

    # Now add a slightly blended (0.85 alpha) centered bite while keeping full-strength off-axis decoy
    _paste_scaled("mautim_oaihuong.png", 18, 150, alpha=1.0)
    _paste_scaled("mautrang.png", 126, 225, alpha=0.85)
    gray2 = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    bm_real = bank.best_match(
        gray2,
        scale,
        roi_bgr=roi,
        center_x=center_x,
        max_dx=max_dx,
        min_y=min_y,
    )
    assert bm_real is not None
    assert bm_real.score >= 0.80
    assert abs((bm_real.x + bm_real.w / 2.0) - center_x) <= 30.0
    assert bm_real.y >= 200


def test_emergency_chat_unfocus_clicks_safe_empty_zone_then_presses_f_only_when_reel_occluded():
    """Clicks safe empty area to unfocus chat before pressing F ONLY when reel and cast are hidden."""
    eng = BotEngine({"fishing": {"control_mode": "pc_keyboard"}})
    eng.input_sim = MagicMock()
    eng.capturer = MagicMock()
    eng.scanner = MagicMock()

    rng = np.random.default_rng(42)
    game_frame = np.clip(
        np.full((1080, 1920, 3), 80, dtype=np.int16) + rng.integers(-25, 26, size=(1080, 1920, 3)),
        0,
        255,
    ).astype(np.uint8)
    eng.capturer.capture.return_value = (game_frame, (0, 0))

    # Case A: reel is visible -> no click, direct F press
    eng.scanner.scan.return_value = {
        "reel": ScanHit(True, 0.95, 1699, 862, 90, 91, "inner_giat_can.png"),
        "cast": ScanHit(False, 0.25),
    }
    used_unfocus_a = eng._reel_with_chat_unfocus_if_needed(reel_ever_seen=True)
    assert used_unfocus_a is False
    eng.input_sim.click.assert_not_called()
    eng.input_sim.press_key.assert_called_once()
    assert eng.input_sim.press_key.call_args.args[0] == "f"

    # Case B: chat is open -> reel & cast hidden, bot overlay overlaps default unfocus point
    eng.input_sim.reset_mock()
    eng.capturer.get_bot_window_rect = MagicMock(return_value=(0, 0, 950, 600))
    eng.scanner.scan.return_value = {
        "reel": ScanHit(False, 0.31),
        "cast": ScanHit(False, 0.28),
    }
    used_unfocus_b = eng._reel_with_chat_unfocus_if_needed(reel_ever_seen=True)
    assert used_unfocus_b is True
    eng.input_sim.click.assert_called_once()
    click_args, click_kwargs = eng.input_sim.click.call_args
    assert click_kwargs.get("human_curve") is False
    assert click_args[0] >= 960
    assert 150 <= click_args[1] <= 260
    eng.input_sim.press_key.assert_called_once()
    assert eng.input_sim.press_key.call_args.args[0] == "f"


def test_stage2_fast_hud_scan_helper_skips_heavy_modals_when_reel_visible():
    """Fast HUD scan skips heavy modal targets when reel is visible (normal or occluded-at-anchor)."""
    eng = BotEngine({"fishing": {"control_mode": "pc_keyboard"}})
    frame_1080 = np.zeros((1080, 1920, 3), dtype=np.uint8)
    scan_calls = []

    def _run_case(reel_hit: ScanHit, cast_hit: ScanHit):
        scan_calls.clear()

        def _fake_scan(frame, origin=(0, 0), names=None):
            name_list = list(names) if names is not None else []
            scan_calls.append(name_list)
            out = {n: ScanHit(False, 0.15) for n in name_list}
            if "reel" in out:
                out["reel"] = reel_hit
            if "cast" in out:
                out["cast"] = cast_hit
            return out

        eng.scanner.scan = _fake_scan
        return eng._scan_stage2_anomalies(frame_1080, (0, 0))

    # Normal reel visible (0.96) -> 1 fast HUD call, no heavy modals
    sc_norm, vis_norm = _run_case(
        ScanHit(True, 0.96, 1699, 862, 90, 91, "inner_giat_can.png"),
        ScanHit(False, 0.20),
    )
    assert vis_norm is True
    assert scan_calls == [["reel", "keep", "cast"]]

    # Occluded reel at HUD anchor (0.63) -> still 1 fast HUD call
    sc_occ, vis_occ = _run_case(
        ScanHit(False, 0.63, 1699, 862, 90, 91, "inner_giat_can.png"),
        ScanHit(False, 0.20),
    )
    assert vis_occ is True
    assert scan_calls == [["reel", "keep", "cast"]]

    # Both reel (0.30) and cast (0.30) hidden -> triggers modal scan (without repair_btn)
    sc_hidden, vis_hidden = _run_case(
        ScanHit(False, 0.30, 1699, 862, 90, 91, "inner_giat_can.png"),
        ScanHit(False, 0.30, 1587, 725, 58, 62, "inner_phao_cau.png"),
    )
    assert vis_hidden is False
    assert scan_calls == [
        ["reel", "keep", "cast"],
        ["bag_toast", "bag_speech", "repair_title", "done_title", "ok"],
    ]


def _hsv_to_bgr(h: int, s: int, v: int):
    px = np.uint8([[[h, s, v]]])
    bgr = cv2.cvtColor(px, cv2.COLOR_HSV2BGR)[0, 0]
    return tuple(int(c) for c in bgr)


def test_partial_occluded_nameplate_does_not_collapse_scale_to_020():
    """Half-occluded green fragment (e.g. hat covering 2/3 of name) must NOT shrink-match at scale=0.20."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    tpl_path = os.path.join(root, "assets", "B2_DangCau", "vat_neo_ten", "archive", "columbinaa.png")
    loc = PlateLocator(tpl_path, min_score=0.65)
    tpl_img = cv2.imread(tpl_path, cv2.IMREAD_COLOR)
    assert tpl_img is not None

    frame = np.full((1080, 1920, 3), (95, 70, 50), dtype=np.uint8)
    # Paste 1.4x scaled nameplate, then cover right 65% with a dark red/black hat (mimicking Hình 9 Plastique hat)
    scaled = cv2.resize(tpl_img, (int(round(tpl_img.shape[1] * 1.4)), int(round(tpl_img.shape[0] * 1.4))), interpolation=cv2.INTER_LINEAR)
    px, py = 960, 520
    frame[py:py + scaled.shape[0], px:px + scaled.shape[1]] = scaled
    frame[py:py + scaled.shape[0], px + int(scaled.shape[1] * 0.45):px + scaled.shape[1]] = (30, 30, 140)

    hit_stub = loc.locate(frame)
    assert hit_stub is None, f"Truncated fragment must not false-match at tiny scale: {hit_stub}"


def test_auto_mode_supports_couple_pill_and_windowed_camera_pan():
    """AUTO mode detects couple purple-pill cyan names and keeps windowed lock when camera pans off-center."""
    t_now = [100.0]
    loc = PlateLocator("AUTO", min_score=0.55)
    tracker = PlateTracker(loc, center_corridor=150.0, lost_after_s=1.0, clock=lambda: t_now[0])

    pill_bgr = _hsv_to_bgr(145, 165, 195)
    cyan_bgr = _hsv_to_bgr(94, 195, 240)
    ocean_bgr = _hsv_to_bgr(96, 170, 195)

    def _draw_couple_plate(x: int, y: int):
        f = np.full((1080, 1920, 3), ocean_bgr, dtype=np.uint8)
        cv2.rectangle(f, (x, y), (x + 180, y + 48), pill_bgr, -1)
        cv2.putText(f, "Teffiny", (x + 24, y + 32), cv2.FONT_HERSHEY_SIMPLEX, 0.78, cyan_bgr, 2, cv2.LINE_AA)
        return f

    # 1. Cold start at center X=870..1050 (center=960)
    f1 = _draw_couple_plate(870, 480)
    r1 = tracker.update(f1)
    assert r1.state == "TRACKING" and r1.hit is not None

    # 2. Camera pans right so plate sits at X=1130..1310 (center=1220, outside 960±163px corridor)
    t_now[0] += 0.2
    f2 = _draw_couple_plate(1130, 480)
    r2 = tracker.update(f2)
    assert r2.state == "TRACKING" and r2.hit is not None
    assert abs(r2.hit.text.center.x - 1192) <= 25
    assert r2.motion == (260, 0)


def test_specific_character_cold_start_center_fallback_enabled():
    """Specific character mode also falls back to center-screen head ROI after 2.0s if name is occluded at F1."""
    eng = BotEngine({
        "templates": {"b2_ten_nhan_vat": "assets/B2_DangCau/vat_neo_ten/archive/columbinaa.png"},
        "fishing": {"selected_character": "columbinaa.png", "control_mode": "pc_keyboard"},
    })
    assert eng.plate_locator._auto_mode is False
    frame_1080 = np.zeros((1080, 1920, 3), dtype=np.uint8)
    roi = eng._compute_cold_start_center_roi(frame_1080, (0, 0), ())
    assert roi == (860, 259, 200, 280)

