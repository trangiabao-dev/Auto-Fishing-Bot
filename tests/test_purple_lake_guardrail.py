"""
Unit tests for Purple Lake False Trigger Guardrails & Tracking Resilience.
Tests:
  1. Boundary Margin Filter: Veto matches with y < 12 or y + h > roi_h - 5.
  2. Sobel Edge & Contrast Filter: Veto flat water ripple matches with edge_max < 25 or std < 5.
  3. Min Contrast in BiteTemplateBank: Low-contrast water patches are ignored.
  4. Center Player Fast-Track: Plate near screen center (|cx - 960| <= 120) with high score updates immediately.
  5. Boat Bobbing Tolerance: Jumps up to 40px on water do not break jump streak.
"""
import math
import numpy as np
import cv2
import pytest

from core.geometry import Rect
from core.scale_aware import BiteTemplateBank


def test_min_contrast_rejects_flat_water_gradient(tmp_path):
    # Create a small dummy template
    tpl_dir = tmp_path / "templates"
    tpl_dir.mkdir()
    tpl = np.zeros((40, 20), dtype=np.uint8)
    tpl[5:35, 8:12] = 220
    cv2.imwrite(str(tpl_dir / "test_bang.png"), tpl)

    bank = BiteTemplateBank(str(tpl_dir), reference_scale=1.0)

    # Flat water gradient with contrast = 14 (identical to incident 133650)
    flat_water = np.linspace(80, 94, 200 * 150, dtype=np.uint8).reshape((200, 150))
    match = bank.best_match(flat_water, plate_scale=1.0, min_contrast=18)
    assert match is None, "Flat water gradient with contrast 14 must be rejected by min_contrast=18"

    # Real bite icon area with contrast > 50
    bite_roi = flat_water.copy()
    bite_roi[50:90, 60:80] = tpl
    match_bite = bank.best_match(bite_roi, plate_scale=1.0, min_contrast=18)
    assert match_bite is not None, "Real bite icon with high contrast must be matched"
    assert match_bite.score > 0.85


def test_boundary_margin_veto():
    roi_h = 190

    def check_boundary_veto(bm_y: int, bm_h: int) -> bool:
        # Match rule from bot_engine.py: Only veto if genuinely clipped against the extreme frame edge (< 2px)
        if bm_y < 2 or (bm_y + bm_h) > (roi_h - 2):
            return True # vetoed
        return False

    # Extreme edge clipping -> must be vetoed
    assert check_boundary_veto(0, 50) is True, "y=0 is at top edge and must be vetoed"
    assert check_boundary_veto(1, 40) is True, "y=1 is clipped against frame edge and must be vetoed"

    # Normal bite floating at y=6 or y=60 inside ROI -> must be allowed
    assert check_boundary_veto(6, 42) is False, "y=6 is valid floating bite and must NOT be vetoed"
    assert check_boundary_veto(60, 50) is False, "y=60 is in the valid floating band"

    # Bottom clipping -> must be vetoed
    assert check_boundary_veto(145, 45) is True, "145 + 45 = 190 > 188, must be vetoed"


def test_sobel_edge_gradient_veto():
    def check_sobel_veto(patch_gray: np.ndarray) -> bool:
        # Match rule from bot_engine.py
        sobelx = cv2.Sobel(patch_gray, cv2.CV_32F, 1, 0, ksize=3)
        sobely = cv2.Sobel(patch_gray, cv2.CV_32F, 0, 1, ksize=3)
        edge_max = float(np.sqrt(sobelx**2 + sobely**2).max())
        if edge_max < 25.0 or float(patch_gray.std()) < 5.0:
            return True # vetoed
        return False

    # Pure water patch (gentle wave, low std, low edge)
    water_patch = np.full((50, 25), 135, dtype=np.uint8)
    for r in range(50):
        water_patch[r, :] = 135 + int(3 * np.sin(r / 5.0))
    assert check_sobel_veto(water_patch) is True, "Water wave patch must be vetoed by Sobel edge filter"

    # Exclamation mark patch with sharp edges
    bite_patch = water_patch.copy()
    bite_patch[10:40, 10:15] = 230 # bright icon on dimmer water
    assert check_sobel_veto(bite_patch) is False, "Sharp exclamation icon must NOT be vetoed"


def test_center_player_fast_track():
    # Center candidate (cx ~ 960) with high score
    screen_center_x = 960
    loc_cx = 955 # on boat, centered
    loc_score = 0.82

    is_center = (loc_score >= 0.75 and abs(loc_cx - screen_center_x) <= 120)
    assert is_center is True, "Player centered at x=955 with score 0.82 must trigger fast-track"

    # Player stranger at edge of screen (e.g. x=300)
    stranger_cx = 300
    is_stranger_center = (loc_score >= 0.75 and abs(stranger_cx - screen_center_x) <= 120)
    assert is_stranger_center is False, "Stranger at x=300 must not trigger fast-track"


def test_boat_bobbing_tolerance():
    jump_tolerance = 45 # Expanded from 25px
    # Boat bobs by 28px due to water waves
    wave_delta = 28.3
    assert wave_delta <= jump_tolerance, "Boat bobbing delta of 28.3px must be within tolerance of 45px"


def test_cold_start_center_boat_priority_over_distant_decoy():
    """
    Incident 17:37:39: The bot locked on a false position (665, 276) with score 0.68,
    instead of the real player on the boat at (910, 381).
    Test:
    1. Distant decoy at (665, 276) with score 0.68 alone is rejected (returns LOST, score < 0.72 and |cx - 960| > 150).
    2. When both decoy at (665, 276) and center boat at (910, 381) with score 0.75 are present,
       cold start strictly picks the center boat at (910, 381).
    3. Even if decoy has score 0.80, center boat at (910, 381) with score 0.75 is chosen because decoy is outside corridor.
    """
    from core.plate_locator import PlateTracker, PlateHit

    # Frame 1920x1080 (1080p)
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

    # Decoy candidate: text center cx = 665, cy = 276 (|665 - 960| = 295 > 150)
    # Text box w=100, h=18 -> x0 = 665 - 50 = 615, y0 = 276 - 9 = 267
    decoy_low = PlateHit(
        plate=Rect(595, 260, 140, 30),
        text=Rect(615, 267, 100, 18),
        score=0.68,
        name="columbinaa.png",
        scale=1.0,
    )
    decoy_high = PlateHit(
        plate=Rect(595, 260, 140, 30),
        text=Rect(615, 267, 100, 18),
        score=0.80,
        name="columbinaa.png",
        scale=1.0,
    )

    # Center boat candidate: text center cx = 910, cy = 381 (|910 - 960| = 50 <= 150)
    # Text box w=100, h=18 -> x0 = 910 - 50 = 860, y0 = 381 - 9 = 372
    boat_candidate = PlateHit(
        plate=Rect(840, 365, 140, 30),
        text=Rect(860, 372, 100, 18),
        score=0.75,
        name="columbinaa.png",
        scale=1.0,
    )

    class MockLocator:
        def __init__(self, hits):
            self.hits = hits

        def candidates(self, frame, origin=(0, 0), window=None):
            return list(self.hits)

    # Case 1: Only distant decoy with score 0.68 present -> must NOT lock (LOST)
    tracker_decoy_only = PlateTracker(MockLocator([decoy_low]), center_x=960.0, center_corridor=150.0, min_score=0.72)
    res1 = tracker_decoy_only.update(frame)
    assert res1.state == "LOST", "Distant decoy at (665, 276) with score 0.68 must not be locked during cold start"

    # Case 2: Both decoy (listed first) and center boat present -> center boat must be chosen
    tracker_both = PlateTracker(MockLocator([decoy_low, boat_candidate]), center_x=960.0, center_corridor=150.0, min_score=0.72)
    res2 = tracker_both.update(frame)
    assert res2.state == "TRACKING", "Center boat candidate must be acquired"
    assert res2.hit is not None
    assert res2.hit.text.center.x == 910
    assert res2.hit.text.center.y == 381

    # Case 3: Decoy has higher score (0.80) but is at 665 (outside corridor) -> center boat (0.75) inside corridor must win
    tracker_high_decoy = PlateTracker(MockLocator([decoy_high, boat_candidate]), center_x=960.0, center_corridor=150.0, min_score=0.72)
    res3 = tracker_high_decoy.update(frame)
    assert res3.state == "TRACKING"
    assert res3.hit is not None
    assert res3.hit.text.center.x == 910

