import os
import cv2
import numpy as np
import pytest

from core.plate_locator import PlateLocator, hue_mask
from core.region_scan import RegionScanner, ScanTarget, ScanHit
from core.cast_button_guard import CastButtonGuard
from bot_engine import BotEngine


def _render_plate(text="MinhPro99", scale=1.0, green=(0, 255, 0), bg=(40, 60, 90)):
    font = cv2.FONT_HERSHEY_SIMPLEX
    thick = max(1, int(round(2 * scale)))
    (tw, th), _ = cv2.getTextSize(text, font, 0.58 * scale, thick)
    pad_x, pad_y = int(round(20 * scale)), int(round(12 * scale))
    img = np.full((th + 2 * pad_y, tw + 2 * pad_x, 3), bg, np.uint8)
    cv2.putText(img, text, (pad_x, pad_y + th), font, 0.58 * scale, green, thick, cv2.LINE_AA)
    return img


def test_oversized_templates_plastique_and_teffiny_detect_at_1x_scale():
    """Oversized templates like plastique.png (text_h=58) and teffiny.png (text_h=29) must normalize to canonical 1x scale."""
    archive_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "B2_DangCau", "vat_neo_ten", "archive")
    for fname, raw_th in (("plastique.png", 58.0), ("teffiny.png", 29.0)):
        tpl_path = os.path.join(archive_dir, fname)
        if not os.path.exists(tpl_path):
            pytest.skip(f"{fname} not present")
        im = cv2.imread(tpl_path)
        s = 14.0 / raw_th
        im_1x = cv2.resize(im, (int(round(im.shape[1] * s)), int(round(im.shape[0] * s))), interpolation=cv2.INTER_AREA)

        frame = np.full((1080, 1920, 3), 40, dtype=np.uint8)
        frame[500:500 + im_1x.shape[0], 900:900 + im_1x.shape[1]] = im_1x

        loc = PlateLocator(tpl_path, min_score=0.55)
        cands = loc.candidates(frame)
        assert len(cands) == 1, f"{fname} failed to match at 1x screen size"
        assert cands[0].score >= 0.65
        assert 0.75 <= cands[0].scale <= 1.25, f"{fname} returned distorted scale {cands[0].scale}"


def test_auto_any_player_mode_locates_unknown_green_name_and_estimates_scale():
    """AUTO mode detects any green name without pre-saved template and ignores bottom-left CHAT_ZONE."""
    loc = PlateLocator("AUTO", min_score=0.55)
    for zoom in (1.0, 1.5):
        frame = np.full((768, 1366, 3), 50, dtype=np.uint8)
        decoy = _render_plate("ChatFriend", scale=zoom)
        frame[580:580 + decoy.shape[0], 30:30 + decoy.shape[1]] = decoy

        player = _render_plate("MinhPro99", scale=zoom)
        px = 683 - player.shape[1] // 2
        py = 380
        frame[py:py + player.shape[0], px:px + player.shape[1]] = player

        cands = loc.candidates(frame)
        assert len(cands) == 1
        assert cands[0].name == "auto_player"
        assert cands[0].scale == pytest.approx(zoom, rel=0.30)


def test_capture_player_plate_crops_and_normalizes_to_canonical_height(tmp_path):
    """capture_player_plate picks center green plate, normalizes height to ~14px, and saves PNG."""
    from core.plate_locator import capture_player_plate

    frame = np.full((768, 1366, 3), 45, dtype=np.uint8)
    stranger = _render_plate("SideGuy", scale=1.5)
    frame[380:380 + stranger.shape[0], 80:80 + stranger.shape[1]] = stranger

    hero = _render_plate("HeroFisher", scale=2.0)
    hx = 683 - hero.shape[1] // 2
    frame[360:360 + hero.shape[0], hx:hx + hero.shape[1]] = hero

    out_path = str(tmp_path / "hero_fisher.png")
    hit = capture_player_plate(frame, out_path)
    assert hit is not None
    assert os.path.isfile(out_path)

    saved = cv2.imread(out_path)
    assert saved is not None
    ys, _ = np.where(hue_mask(saved) > 0)
    assert len(ys) > 0
    saved_th = int(ys.max() - ys.min()) + 1
    assert 11 <= saved_th <= 17, f"Expected normalized text_h ~14px, got {saved_th}"


def test_region_scanner_supports_non_1080p_and_emulator_scales(tmp_path):
    """RegionScanner scales 1080p templates for 1366x768 PC and 1280x720 LDPlayer emulator frames."""
    tpl = cv2.GaussianBlur(np.random.default_rng(77).integers(0, 255, (70, 70), dtype=np.uint8), (0, 0), 1.5)
    d = tmp_path / "cast"
    d.mkdir()
    cv2.imwrite(str(d / "cast.png"), tpl)

    # 1. 1366x768 PC non-1080p
    scanner_pc = RegionScanner([ScanTarget("cast", str(d), (0.75, 0.60, 0.95, 0.80), 0.70)], emulator_mode=False)
    s_768 = 768.0 / 1080.0
    tpl_768 = cv2.resize(tpl, (int(round(70 * s_768)), int(round(70 * s_768))), interpolation=cv2.INTER_AREA)
    f_768 = cv2.GaussianBlur(np.random.default_rng(1).integers(0, 255, (768, 1366), dtype=np.uint8), (0, 0), 2.0)
    cx, cy = int(1366 * 0.84), int(768 * 0.68)
    f_768[cy:cy + tpl_768.shape[0], cx:cx + tpl_768.shape[1]] = tpl_768
    hit_768 = scanner_pc.scan(f_768)["cast"]
    assert hit_768.found and hit_768.score >= 0.85
    assert abs(hit_768.x - cx) <= 2 and abs(hit_768.y - cy) <= 2

    # 2. 1280x720 LDPlayer emulator (0.9x Android UI scale + shifted cast button y=0.54*H)
    scanner_emu = RegionScanner([ScanTarget("cast", str(d), (0.75, 0.60, 0.95, 0.80), 0.70)], emulator_mode=True)
    s_emu = (720.0 / 1080.0) * 0.90
    tpl_emu = cv2.resize(tpl, (int(round(70 * s_emu)), int(round(70 * s_emu))), interpolation=cv2.INTER_AREA)
    f_emu = cv2.GaussianBlur(np.random.default_rng(2).integers(0, 255, (720, 1280), dtype=np.uint8), (0, 0), 2.0)
    ex, ey = int(1280 * 0.86), int(720 * 0.54)
    f_emu[ey:ey + tpl_emu.shape[0], ex:ex + tpl_emu.shape[1]] = tpl_emu
    hit_emu = scanner_emu.scan(f_emu)["cast"]
    assert hit_emu.found and hit_emu.score >= 0.85
    assert abs(hit_emu.x - ex) <= 2 and abs(hit_emu.y - ey) <= 2


def test_cast_button_guard_scales_default_anchor_for_non_1080p():
    """Un-calibrated CastButtonGuard must scale (1622, 747) proportionally on 1366x768."""
    guard = CastButtonGuard()
    res = guard.verify_candidate((1154, 531), 0.78, frame_wh=(1366, 768))
    assert res.valid is True, f"Scaled 768p cast anchor vetoed: {res}"


def test_bag_full_guard_rejects_flat_white_or_dark_false_positive():
    """Low-contrast dark emulator bars or flat white panels must be rejected as bag-full false positives."""
    engine = BotEngine({
        "templates": {
            "b5_tui_day_toast": "assets/B5_TuiDay/toast_tui_day.png",
            "b5_tui_day_speech": "assets/B5_TuiDay/speech_tui_day.png",
        },
        "thresholds": {"b5_tui_day": 0.72},
    })

    # Flat dark frame -> false toast hit rejected
    dark_frame = np.full((720, 1280, 3), 45, dtype=np.uint8)
    fake_toast = ScanHit(True, 0.76, 300, 150, 400, 100, "toast_tui_day.png")
    fake_none = ScanHit(False, 0.0)
    ok_dark, _ = engine._is_genuine_bag_full(dark_frame, (0, 0), fake_toast, fake_none)
    assert ok_dark is False

    # Flat white dialog frame -> false speech hit rejected
    white_frame = np.full((720, 1280, 3), 245, dtype=np.uint8)
    fake_speech = ScanHit(True, 0.78, 500, 200, 180, 65, "speech_tui_day.png")
    ok_white, _ = engine._is_genuine_bag_full(white_frame, (0, 0), fake_none, fake_speech)
    assert ok_white is False

    # Genuine sample still accepted
    sample_img = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "bag_full", "luc nhan vat ngu ma tui day 9.jpg")
    if os.path.exists(sample_img):
        real_f = cv2.imread(sample_img)
        hits = engine.scanner.scan(real_f)
        ok_real, hit_real = engine._is_genuine_bag_full(real_f, (0, 0), hits["bag_toast"], hits["bag_speech"])
        assert ok_real is True and hit_real is not None


def test_emulator_click_mode_vs_pc_keyboard_mode():
    """BotEngine honors fishing.control_mode and updates RegionScanner emulator flag."""
    eng_pc = BotEngine({"fishing": {"control_mode": "pc_keyboard"}})
    assert eng_pc.control_mode == "pc_keyboard"
    assert eng_pc.emulator_mode is False
    assert eng_pc.scanner._emulator_mode is False

    eng_emu = BotEngine({"fishing": {"control_mode": "emulator_click"}})
    assert eng_emu.control_mode == "emulator_click"
    assert eng_emu.emulator_mode is True
    assert eng_emu.scanner._emulator_mode is True

    eng_pc.set_control_mode("emulator_click")
    assert eng_pc.control_mode == "emulator_click"
    assert eng_pc.emulator_mode is True
    assert eng_pc.scanner._emulator_mode is True
