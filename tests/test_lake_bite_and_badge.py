import os
import json
import cv2
import pytest
from core.scale_aware import BiteTemplateBank, scaled_head_roi
from core.geometry import Rect


def test_config_bite_threshold():
    cfg_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.json")
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    thresh = cfg.get("thresholds", {}).get("b2_cham_than", 0.8)
    assert 0.68 <= thresh <= 0.75, f"b2_cham_than threshold ({thresh}) should be balanced (0.68 - 0.75)!"


def test_head_roi_headroom_for_title_badge():
    plate = Rect(580, 537, 136, 39)
    scale = 0.86
    roi = scaled_head_roi(plate, scale, above=180, pad_x=16)
    # The Casanova title badge + exclamation mark can sit up to 130px above the plate
    # roi height must exceed 140px and extend at least 140px above plate.y
    assert (plate.y - roi.y) >= 140, f"Headroom above plate is only {plate.y - roi.y}px, title badge + '!' will be clipped!"
    assert roi.h >= 150, f"ROI height {roi.h} is too small"


def test_user_missed_catch_debug_frames_trigger_bite():
    bank_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "B2_DangCau", "dau_cham_than")
    bank = BiteTemplateBank(bank_dir, reference_scale=1.0)

    debug_anh_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "debug_hut_ca", "anh")
    test_cases = [
        ("hut_ca_20261111_111122_vung_dau.png", 0.68),
        ("hut_ca_20261111_111147_vung_dau.png", 0.65),
        ("hut_ca_20261111_111209_vung_dau.png", 0.70),
    ]

    for filename, min_expected_score in test_cases:
        p = os.path.join(debug_anh_dir, filename)
        if not os.path.exists(p):
            continue
        vung_dau = cv2.imread(p)
        assert vung_dau is not None, f"Failed to read {p}"
        gray = cv2.cvtColor(vung_dau, cv2.COLOR_BGR2GRAY)
        bm = bank.best_match(gray, plate_scale=0.86, min_contrast=5)
        assert bm is not None, f"No match found in {filename}"
        assert bm.score >= min_expected_score, f"{filename} match score {bm.score:.3f} < {min_expected_score}"


def test_thought_bubble_horse_is_vetoed():
    from core.shape_veto import is_cloud_like
    debug_anh_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "debug_hut_ca", "anh")
    cases = [
        ("hut_ca_20261111_121215_vung_dau.png", Rect(7, 75, 49, 40)),
        ("hut_ca_20261111_121227_vung_dau.png", Rect(8, 100, 64, 58)),
    ]
    for filename, box in cases:
        p = os.path.join(debug_anh_dir, filename)
        if not os.path.exists(p):
            continue
        vd = cv2.imread(p)
        assert vd is not None
        res = is_cloud_like(vd, box)
        assert res.cloud_like is True, f"{filename} with rocking horse bubble must be vetoed by CloudVeto!"


def test_character_white_hair_not_cloud_vetoed():
    from core.shape_veto import is_cloud_like
    debug_anh_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "debug_hut_ca", "anh")
    vd_path = os.path.join(debug_anh_dir, "hut_ca_20261111_165014_vung_dau.png")
    if os.path.exists(vd_path):
        vd = cv2.imread(vd_path)
        assert vd is not None
        # White hair hit at (72, 103, 23, 49)
        res = is_cloud_like(vd, Rect(72, 103, 23, 49))
        assert res.cloud_like is False, "Player white hair must NOT be classified as thought bubble!"


def test_cloud_veto_hair_exclusion_at_zoomed_out_scales():
    """
    Incident: At camera zoom scales 0.69 - 0.75, head ROI height h < 140px (e.g. h=134px).
    The old hardcoded `h >= 140` bypassed the hair exclusion branch in is_cloud_like,
    causing character white hair to be falsely classified as a thought bubble (CloudVeto).
    Verify that across zoomed-out scales (h=134, h=128), hair exclusion works via relative ratios
    and does NOT trigger CloudVeto.
    """
    from core.shape_veto import is_cloud_like
    debug_anh_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "debug_hut_ca", "anh")
    vd_path = os.path.join(debug_anh_dir, "hut_ca_20261111_165014_vung_dau.png")
    if os.path.exists(vd_path):
        vd = cv2.imread(vd_path)
        assert vd is not None

        # Test at h = 128, 134, 138px (scales where height < 140px)
        for target_h in [128, 134, 138]:
            sf = target_h / float(vd.shape[0])
            vd_scaled = cv2.resize(vd, (int(round(vd.shape[1] * sf)), target_h))
            box_scaled = Rect(
                int(round(72 * sf)),
                int(round(103 * sf)),
                max(4, int(round(23 * sf))),
                max(4, int(round(49 * sf)))
            )
            res = is_cloud_like(vd_scaled, box_scaled)
            assert res.cloud_like is False, (
                f"Hair at zoomed-out ROI h={target_h}px (< 140px) must NOT trigger CloudVeto: {res}"
            )



def test_purple_lake_bite_color_score():
    bank_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "B2_DangCau", "dau_cham_than")
    bank = BiteTemplateBank(bank_dir, reference_scale=1.0)

    debug_anh_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "debug_hut_ca", "anh")
    vd_path = os.path.join(debug_anh_dir, "hut_ca_20261111_165014_vung_dau.png")
    if os.path.exists(vd_path):
        vd = cv2.imread(vd_path)
        # Empty water patch
        patch_water = vd[102:102+55, 122:122+21]
        c_water = bank.color_score(patch_water, "chamthan_ho_tim.png")
        assert c_water < 0.70, f"Empty water color score ({c_water:.2f}) must be < 0.70!"

        # White hair patch with mautim_oaihuong
        patch_hair = vd[103:103+49, 72:72+23]
        c_hair = bank.color_score(patch_hair, "mautim_oaihuong.png")
        assert c_hair < 0.70, f"White hair color score ({c_hair:.2f}) must be < 0.70!"


def test_tight_template_no_false_match_on_empty_water():
    bank_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "B2_DangCau", "dau_cham_than")
    bank = BiteTemplateBank(bank_dir, reference_scale=1.0)

    debug_anh_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "debug_hut_ca", "anh")
    vd_path = os.path.join(debug_anh_dir, "hut_ca_20261111_165014_vung_dau.png")
    if os.path.exists(vd_path):
        vd = cv2.imread(vd_path)
        gray = cv2.cvtColor(vd, cv2.COLOR_BGR2GRAY)
        t = bank._scaled("chamthan_ho_tim.png", bank._base[0][1], 0.97)
        # Match chamthan_ho_tim across empty water
        tpl_gray = cv2.imread(os.path.join(bank_dir, "chamthan_ho_tim.png"), cv2.IMREAD_GRAYSCALE)
        res = cv2.matchTemplate(gray, tpl_gray, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, _ = cv2.minMaxLoc(res)
        assert max_val < 0.72, f"chamthan_ho_tim score on empty water ({max_val:.2f}) must be < 0.72!"


def test_synthetic_environment_templates_spec():
    """Verify all 5 synthetic environment-shifted templates comply with geometry and guardrails."""
    bank_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "B2_DangCau", "dau_cham_than")
    bank = BiteTemplateBank(bank_dir, reference_scale=1.0)

    target_templates = [
        "chamthan_ho_tim.png",
        "chamthan_blend_cyan.png",
        "chamthan_vang_nang.png",
        "chamthan_hoanghon.png",
        "chamthan_dem.png"
    ]

    for name in target_templates:
        p = os.path.join(bank_dir, name)
        assert os.path.exists(p), f"Synthetic template {name} missing from {bank_dir}"
        img = cv2.imread(p)
        assert img is not None, f"Failed to load image {p}"
        h, w = img.shape[:2]
        ar = h / w

        # Geometry: tightly-cropped, aspect ratio 2.0 to 3.5
        assert 2.0 <= ar <= 3.5, f"{name} AR={ar:.2f} out of range [2.0, 3.5]"

        # Guardrail B: Luminescence V >= 135
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        max_v = int(hsv[:, :, 2].max())
        assert max_v >= 135, f"{name} max_v={max_v} < 135 (fails Guardrail B)"

        # Edge gradient Sobel >= 25.0
        max_edge = 0.0
        for c in range(3):
            ch = img[:, :, c]
            sx = cv2.Sobel(ch, cv2.CV_32F, 1, 0, ksize=3)
            sy = cv2.Sobel(ch, cv2.CV_32F, 0, 1, ksize=3)
            m = float(cv2.magnitude(sx, sy).max())
            max_edge = max(max_edge, m)
        assert max_edge >= 25.0, f"{name} Sobel edge max={max_edge:.1f} < 25.0"

        # Matching: Bank identifies the template with high confidence
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        bm = bank.best_match(gray, plate_scale=1.0)
        assert bm is not None, f"{name} failed best_match"
        assert bm.score >= 0.90, f"{name} match score {bm.score:.3f} < 0.90"


def test_multi_environment_bite_detection_in_head_roi():
    """
    Verify robust exclamation detection across 5 distinct game environments:
    - Amber on purple lake
    - Blended over cyan title badge (Casanova)
    - Golden yellow in daylight
    - Lavender dusk / evening
    - Neon bright night / dark water
    Checks:
    1. Exclamation mark is detected with score >= 0.85 when present in head ROI.
    2. Empty background water/badge patch in each environment is cleanly ignored (None).
    """
    import numpy as np
    bank_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "B2_DangCau", "dau_cham_than")
    bank = BiteTemplateBank(bank_dir, reference_scale=1.0)

    environments = [
        ("chamthan_ho_tim.png", (85, 45, 60)),     # Purple lake
        ("chamthan_blend_cyan.png", (180, 160, 40)), # Cyan badge
        ("chamthan_vang_nang.png", (130, 95, 60)),   # Daylight
        ("chamthan_hoanghon.png", (110, 70, 95)),    # Lavender dusk
        ("chamthan_dem.png", (40, 30, 25)),         # Dark night water
    ]

    for tpl_name, bg_color in environments:
        tpl_path = os.path.join(bank_dir, tpl_name)
        assert os.path.exists(tpl_path), f"Missing template {tpl_name}"
        tpl = cv2.imread(tpl_path)
        th, tw = tpl.shape[:2]

        # 1. Synthesize head ROI with exclamation mark embedded
        roi = np.full((160, 130, 3), bg_color, dtype=np.uint8)
        roi[45:45 + th, 55:55 + tw] = tpl
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)

        match = bank.best_match(gray, plate_scale=1.0, min_contrast=15)
        assert match is not None, f"Failed to detect {tpl_name} in simulated environment"
        assert match.score >= 0.85, f"Detection score {match.score:.3f} < 0.85 for {tpl_name}"
        assert abs(match.x - 55) <= 2 and abs(match.y - 45) <= 2, f"Incorrect hit location for {tpl_name}"

        # 2. Blank environment background without exclamation mark must be rejected
        blank_roi = np.full((160, 130, 3), bg_color, dtype=np.uint8)
        blank_gray = cv2.cvtColor(blank_roi, cv2.COLOR_BGR2GRAY)
        blank_match = bank.best_match(blank_gray, plate_scale=1.0, min_contrast=15)
        assert blank_match is None, f"False positive on blank background for environment {tpl_name}"


def test_morning_pink_lake_isoluminance_resolution():
    """
    Morning pink lake isoluminance test:
    - Water: Pastel Lavender Pink (BGR [177, 113, 142], Gray Y = 129).
    - Mark: Coral Red (BGR [141, 83, 225], Gray Y = 132).
    - Delta Y = 3.1px (pure grayscale matching fails or drops < 0.65).
    - Dual-mode / Color-Aware matching with roi_bgr succeeds with score >= 0.88.
    """
    import numpy as np
    bank_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "B2_DangCau", "dau_cham_than")
    bank = BiteTemplateBank(bank_dir, reference_scale=1.0)

    coral_tpl_path = os.path.join(bank_dir, "chamthan_do_sanho.png")
    assert os.path.exists(coral_tpl_path), f"Template {coral_tpl_path} missing!"
    coral_tpl = cv2.imread(coral_tpl_path)
    th, tw = coral_tpl.shape[:2]

    # Water background: BGR [177, 113, 142]
    water_color = (177, 113, 142)
    roi = np.full((180, 140, 3), water_color, dtype=np.uint8)
    roi[50:50 + th, 55:55 + tw] = coral_tpl
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)

    # 1. Pure grayscale matching without roi_bgr:
    # Because of isoluminance, grayscale matching produces low score or wrong location
    m_gray_only = bank.best_match(gray, plate_scale=1.0, roi_bgr=None, min_contrast=2)

    # 2. Dual-mode matching with roi_bgr:
    # 3-channel BGR correlation breaks the isoluminance camouflage
    m_color_aware = bank.best_match(gray, plate_scale=1.0, roi_bgr=roi, min_contrast=2)

    assert m_color_aware is not None, "Color-aware matching must detect the coral red mark in morning pink lake!"
    assert m_color_aware.score >= 0.88, f"Color-aware score {m_color_aware.score:.3f} must be >= 0.88!"
    assert abs(m_color_aware.x - 55) <= 2 and abs(m_color_aware.y - 50) <= 2, f"Hit location ({m_color_aware.x}, {m_color_aware.y}) must match (55, 50)"

    # 3. Empty morning pink water must NOT trigger false positive
    empty_roi = np.full((180, 140, 3), water_color, dtype=np.uint8)
    empty_gray = cv2.cvtColor(empty_roi, cv2.COLOR_BGR2GRAY)
    empty_match = bank.best_match(empty_gray, plate_scale=1.0, roi_bgr=empty_roi, min_contrast=2)
    assert empty_match is None or empty_match.score < 0.40, f"False trigger on empty morning pink water: {empty_match}"





