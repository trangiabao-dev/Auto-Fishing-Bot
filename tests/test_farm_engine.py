import os
from unittest.mock import MagicMock
import cv2
import numpy as np
import pytest

from core.farm_config_manager import FarmConfigManager, FruitRule
from core.farm_engine import FarmEngine, FarmState


@pytest.fixture
def farm_engine(tmp_path):
    cfg_file = str(tmp_path / "test_farm_cfg.json")
    mgr = FarmConfigManager(config_path=cfg_file)
    mgr.set_rule("Hạt dẻ", max_kg=3.0, enabled=True)
    mgr.shift_delay_s = 0.01  # Fast test delay

    input_sim = MagicMock()
    capturer = MagicMock()

    engine = FarmEngine(
        config_manager=mgr,
        capturer=capturer,
        input_sim=input_sim,
    )
    return engine


def test_farm_engine_detects_bag_full_toast(farm_engine):
    toast_screen = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'khung anh vi du cho thong bao day tui.jpg'))
    clean_screen = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))

    assert farm_engine.is_bag_full(toast_screen) is True
    assert farm_engine.is_bag_full(clean_screen) is False


def test_farm_engine_harvest_round_clicks_only_eligible_cards(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    farm_engine.capturer.capture.return_value = (b8, (0, 0))

    # In B8: weights are 5.08, 4.98, 4.86, 4.75, 4.46, 4.02, 1.06, 1.03...
    # Case 1: max_kg = 2.0 -> Cards with 1.06kg and 1.03kg are eligible
    harvested, should_scroll = farm_engine.execute_harvest_round(b8, max_kg=2.0)
    assert harvested is True
    assert should_scroll is False
    assert farm_engine.stats["harvested_count"] == 1
    assert farm_engine.input_sim.click.called

    # Reset mock
    farm_engine.input_sim.click.reset_mock()

    # Case 2: max_kg = 0.5 -> No cards in B8 are < 0.5kg (smallest is 1.03)
    harvested, should_scroll = farm_engine.execute_harvest_round(b8, max_kg=0.5)
    assert harvested is False
    assert should_scroll is True
    assert not farm_engine.input_sim.click.called


def test_farm_engine_sell_cycle_executes_all_steps(farm_engine):
    # Mock capture returning appropriate frames for each sell step
    f_shop = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'anh tong the man hinh luc ban.jpg'))
    f_b3 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'khung hinh anh ban.jpg'))
    f_b4 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'khung hinh anh ban B4.jpg'))
    f_b5 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'khung hinh anh ban B5.jpg'))
    f_b6 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'khung hinh anh ban B6.jpg'))

    # Sequence of frames captured during step_sell_cycle
    frames = [f_b3, f_shop, f_b3, f_b3, f_b4, f_b5, f_b6, f_b3]
    frame_iter = iter(frames)

    def mock_capture(region=None):
        try:
            return next(frame_iter), (0, 0)
        except StopIteration:
            return f_b3, (0, 0)

    farm_engine.capturer.capture.side_effect = mock_capture

    res = farm_engine.step_sell_cycle()
    assert res is True
    assert farm_engine.stats["sell_cycles"] == 1
    # Check that input simulator pressed space to exit Oliver dialog
    assert farm_engine.input_sim.click.called


def test_farm_engine_detects_empty_filter(farm_engine):
    empty_screen = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'man_hinh_het_trai.png'))
    empty_1080 = cv2.resize(empty_screen, (1920, 1080))
    clean_screen = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))

    assert farm_engine.is_filter_empty(empty_1080) is True
    assert farm_engine.is_filter_empty(clean_screen) is False


def test_farm_engine_fast_harvest_round_clicks_cards(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    harvested, should_scroll = farm_engine.execute_fast_harvest_round(b8)
    assert harvested is True
    assert should_scroll is False
    assert farm_engine.stats["harvested_count"] == 1
    assert farm_engine.input_sim.click.called


def test_farm_engine_step_open_harvest_window_detects_already_open(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    res = farm_engine.step_open_harvest_window(b8)
    assert res is True
    # Should not click anything because harvest window is already open
    assert not farm_engine.input_sim.click.called


def test_farm_engine_step_open_harvest_window_executes_b1_b2_sequence(farm_engine):
    b1_tpl = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B1.png'))
    b2_tpl = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B2.png'))
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))

    # Synthetic 1080p frame with B1 pasted in HUD interaction zone (X >= 0.40W)
    f_b1 = np.zeros((1080, 1920, 3), dtype=np.uint8)
    h1, w1 = b1_tpl.shape[:2]
    f_b1[100:100+h1, 1400:1400+w1] = b1_tpl

    # Synthetic frame with B2 pasted in HUD interaction zone (X >= 0.40W)
    f_b2 = np.zeros((1080, 1920, 3), dtype=np.uint8)
    h2, w2 = b2_tpl.shape[:2]
    f_b2[200:200+h2, 1200:1200+w2] = b2_tpl

    # Setup capturer sequence: f_b2 (after clicking B1), then b8 (after clicking B2)
    frames = [f_b2, f_b2, b8, b8]
    frame_iter = iter(frames)
    def mock_cap(region=None):
        try:
            return next(frame_iter), (0, 0)
        except StopIteration:
            return b8, (0, 0)
    farm_engine.capturer.capture.side_effect = mock_cap

    res = farm_engine.step_open_harvest_window(f_b1)
    assert res is True
    assert farm_engine.input_sim.click.call_count >= 2


def test_farm_engine_step_open_harvest_window_skips_b1_when_oliver_basket_visible(farm_engine):
    oliver_tpl = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'ban', 'B1.jpg'))
    b1_tpl = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B1.png'))
    b2_tpl = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B2.png'))
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))

    # Frame with Oliver basket (Hình 1), HUD Bán (Hình 2), and HUD Thu hoạch (Hình 3)
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    ho, wo = oliver_tpl.shape[:2]
    frame[50:50+ho, 50:50+wo] = oliver_tpl

    h1, w1 = b1_tpl.shape[:2]
    frame[150:150+h1, 1400:1400+w1] = b1_tpl

    h2, w2 = b2_tpl.shape[:2]
    frame[300:300+h2, 1200:1200+w2] = b2_tpl

    farm_engine.capturer.capture.side_effect = lambda region=None: (b8, (0, 0))
    farm_engine.input_sim.click.reset_mock()
    farm_engine._teleported_to_oliver = False

    res = farm_engine.step_open_harvest_window(frame)
    assert res is True
    # Should skip B1 completely and only click B2 once!
    assert farm_engine._teleported_to_oliver is True
    assert farm_engine.input_sim.click.call_count == 1


def test_farm_engine_step_setup_filter_wide_random_click(farm_engine):
    b3 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B3.jpg'))
    b4 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B4.jpg'))
    b5 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B5.jpg'))
    b6 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'item_hat_de.png'))
    b7 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B7.jpg'))

    f_b3 = np.zeros((1080, 1920, 3), dtype=np.uint8)
    f_b3[50:50+b3.shape[0], 50:50+b3.shape[1]] = b3

    f_b4 = np.zeros((1080, 1920, 3), dtype=np.uint8)
    f_b4[100:100+b4.shape[0], 100:100+b4.shape[1]] = b4

    f_b5 = np.zeros((1080, 1920, 3), dtype=np.uint8)
    f_b5[150:150+b5.shape[0], 150:150+b5.shape[1]] = b5

    f_b6 = np.zeros((1080, 1920, 3), dtype=np.uint8)
    f_b6[200:200+b6.shape[0], 200:200+b6.shape[1]] = b6

    f_b7 = np.zeros((1080, 1920, 3), dtype=np.uint8)
    f_b7[250:250+b7.shape[0], 250:250+b7.shape[1]] = b7

    frames = [f_b4, f_b5, f_b6, f_b7]
    frame_iter = iter(frames)
    farm_engine.capturer.capture.side_effect = lambda region=None: (next(frame_iter), (0, 0))

    clicks = []
    farm_engine.input_sim.click.side_effect = lambda x, y: clicks.append((x, y))

    res = farm_engine.step_setup_filter(f_b3, "Hạt dẻ")
    assert res is True
    # Verify B6 click was recorded and had wide x-span
    # clicks[0] = B3, clicks[1] = B4, clicks[2] = B5, clicks[3] = B6, clicks[4] = B7
    assert len(clicks) >= 4
    b6_click_x, b6_click_y = clicks[3]
    assert 200 <= b6_click_x <= 200 + 250
    assert 200 <= b6_click_y <= 200 + b6.shape[0]


def test_farm_engine_fixed_point_persists_across_rounds(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    farm_engine.capturer.capture.return_value = (b8, (0, 0))

    clicks = []
    farm_engine.input_sim.click.side_effect = lambda x, y, **kwargs: clicks.append((x, y))

    # Round 1: First harvest round selects a random eligible card and locks the coordinate
    h1, s1 = farm_engine.execute_harvest_round(b8, max_kg=2.0)
    assert h1 is True
    assert len(clicks) == 1
    pt1 = farm_engine._fixed_harvest_point
    assert pt1 is not None
    assert clicks[0] == pt1

    # Round 2: Next harvest round MUST keep clicking the EXACT same point
    h2, s2 = farm_engine.execute_harvest_round(b8, max_kg=2.0)
    assert h2 is True
    assert len(clicks) == 2
    assert clicks[1] == pt1, "Must maintain identical click point without jumping buttons!"
    assert farm_engine._fixed_harvest_point == pt1


def test_farm_engine_fixed_point_resets_on_white_space_and_re_randomizes(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    farm_engine.capturer.capture.return_value = (b8, (0, 0))

    clicks = []
    farm_engine.input_sim.click.side_effect = lambda x, y, **kwargs: clicks.append((x, y))

    # Round 1: Selects an eligible card
    farm_engine.execute_harvest_round(b8, max_kg=2.0)
    pt1 = farm_engine._fixed_harvest_point
    assert pt1 is not None

    # Simulate slot becoming white space (no card under pt1)
    # Set fixed point to coordinate outside any card (e.g. 50, 50)
    farm_engine._fixed_harvest_point = (50, 50)

    # Next round: Slot is empty -> Re-randomizes another eligible button
    h2, s2 = farm_engine.execute_harvest_round(b8, max_kg=2.0)
    assert h2 is True
    pt2 = farm_engine._fixed_harvest_point
    assert pt2 is not None
    assert pt2 != (50, 50), "Must re-randomize to a valid card button when hitting white space!"


def test_farm_engine_fixed_point_vetoes_and_resets_on_heavy_crop(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    cards = farm_engine.digit_reader.scan_cards(b8)
    heavy_card = [c for c in cards if c.weight >= 3.0][0]

    # Lock fixed point onto a heavy card's button
    cx, cy = heavy_card.get_click_point()
    farm_engine._fixed_harvest_point = (cx, cy)

    clicks = []
    farm_engine.input_sim.click.side_effect = lambda x, y, **kwargs: clicks.append((x, y))

    # Execute round with max_kg=2.0
    # Must VETO click on the heavy card and reset fixed point
    h, s = farm_engine.execute_harvest_round(b8, max_kg=2.0)
    assert h is True  # Re-randomized to another eligible card in the same round
    assert len(clicks) == 1
    assert clicks[0] != (cx, cy), "Click on heavy crop MUST be vetoed!"
    assert farm_engine._fixed_harvest_point != (cx, cy)


def test_farm_engine_row4_cards_are_not_clipped_at_bottom():
    img_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'bang_thu_hoach_day.png')
    frame = cv2.imread(img_path)
    frame_1080 = cv2.resize(frame, (1920, 1080), interpolation=cv2.INTER_CUBIC)

    from core.digit_reader import DigitReader
    dr = DigitReader()
    cards = dr.scan_cards(frame_1080)

    # Row 4 card (0.15kg at index 7) must NOT be marked clipped
    c7 = [c for c in cards if abs(c.weight - 0.15) < 0.05][0]
    assert c7.is_clipped is False, "Row 4 cards at bottom of modal must not be marked clipped!"
    # Ensure button bottom is above bottom bar (Y < 845)
    assert c7.btn_y + c7.btn_h <= 837


def test_farm_engine_get_scrollbar_info(farm_engine):
    img_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'bang_thu_hoach_day.png')
    im_bot = cv2.resize(cv2.imread(img_path), (1920, 1080))
    thumb_ratio, bottom_ratio, is_at_bottom = farm_engine.get_scrollbar_info(im_bot)
    assert bottom_ratio >= 0.90
    assert is_at_bottom is True


def test_count_sellable_crops_in_shop_detects_unlocked_and_ignores_empty_or_locked(farm_engine):
    # Construct a synthetic 1080p frame
    frame = np.full((1080, 1920, 3), 180, dtype=np.uint8)

    # Empty frame should have 0 sellable crops
    assert farm_engine.count_sellable_crops_in_shop(frame) == 0

    # Draw an unlocked card (white card > 240, size 180x230 at grid slot 1)
    # Shop grid ROI is: X: 780..1640, Y: 240..760
    # Card 1 at (800, 260) with size 180x240
    frame[260:500, 800:980] = 250  # White card
    assert farm_engine.count_sellable_crops_in_shop(frame) == 1

    # Now add a lock icon in top-left of Card 1 (dark pixels < 175)
    frame[260:300, 800:840] = 50  # Dark lock
    assert farm_engine.count_sellable_crops_in_shop(frame) == 0

    # Add Card 2 (unlocked)
    frame[260:500, 1010:1190] = 250  # White card 2
    assert farm_engine.count_sellable_crops_in_shop(frame) == 1


def test_handle_space_prompt_presses_space_without_mouse_click_on_error_popup(farm_engine):
    # Synthetic frame with prompt_space_cyan
    frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    tpl_c = farm_engine._templates.get("prompt_space_cyan")
    if tpl_c is not None:
        th, tw = tpl_c.shape[:2]
        frame[500:500+th, 900:900+tw] = tpl_c

    farm_engine.input_sim.click.reset_mock()
    farm_engine.input_sim.press_key.reset_mock()

    handled = farm_engine.handle_space_prompt_if_present(frame)
    assert handled is True
    # STRICT COMPLIANCE: 100% Space key, ZERO mouse click!
    assert farm_engine.input_sim.press_key.called
    farm_engine.input_sim.press_key.assert_called_with("space")
    assert not farm_engine.input_sim.click.called, "Must NOT use mouse click on Space prompts!"


def test_scroll_harvest_list_down_calls_drag_and_detects_shift(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    b8_shifted = np.roll(b8, 50, axis=0)

    # Mock capturer to return b8_shifted after scroll
    farm_engine.capturer.capture.return_value = (b8_shifted, (0, 0))

    # Test 1: When dy is None (probing/end-game), uses mouse wheel scroll without drag
    moved = farm_engine.scroll_harvest_list_down(b8)
    assert moved is True
    assert farm_engine.input_sim.scroll.called

    # Test 2: When dy is passed (initial boundary alignment), uses calibrated drag
    moved_drag = farm_engine.scroll_harvest_list_down(b8, dy=200)
    assert moved_drag is True
    assert farm_engine.input_sim.drag.called

    # If frame doesn't change, returns False (stationary / bottom reached)
    farm_engine.capturer.capture.return_value = (b8, (0, 0))
    moved_stationary = farm_engine.scroll_harvest_list_down(b8)
    assert moved_stationary is False


def test_farm_engine_parses_092kg_and_maintains_fixed_point_without_jumping(farm_engine):
    img = cv2.resize(cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'man_hinh_thu_hoach_092.png')), (1920, 1080))
    farm_engine.capturer.capture.return_value = (img, (0, 0))

    cards = farm_engine.digit_reader.scan_cards(img)
    # Verify card 0.92kg is parsed correctly as 0.92 (NOT 9999.0!)
    card_092 = [c for c in cards if abs(c.weight - 0.92) < 0.005]
    assert len(card_092) == 1, "Card 0.92kg must be parsed correctly as 0.92kg without fail-closing!"
    c092 = card_092[0]

    # Lock fixed point onto 0.92kg button
    pt = c092.get_click_point()
    farm_engine._fixed_harvest_point = pt

    clicks = []
    farm_engine.input_sim.click.side_effect = lambda x, y, **kwargs: clicks.append((x, y))

    # Round 1: Clicks locked point
    h1, s1 = farm_engine.execute_harvest_round(img, max_kg=3.0)
    assert h1 is True
    assert len(clicks) == 1
    assert clicks[0] == pt
    assert farm_engine._fixed_harvest_point == pt, "Must maintain locked point!"

    # Round 2: Next round MUST keep clicking the exact same point without jumping to 0.98 or 0.91!
    h2, s2 = farm_engine.execute_harvest_round(img, max_kg=3.0)
    assert h2 is True
    assert len(clicks) == 2
    assert clicks[1] == pt, "Must NEVER jump to other cards like 0.98 or 0.91!"
    assert farm_engine._fixed_harvest_point == pt


def test_farm_engine_sell_cycle_polls_oliver_dialog_and_enters_shop(farm_engine):
    b2_tpl = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'ban', 'B2.jpg'))
    f_dlg = np.zeros((1080, 1920, 3), dtype=np.uint8)
    h2, w2 = b2_tpl.shape[:2]
    f_dlg[670:670+h2, 1420:1420+w2] = b2_tpl

    f_b3 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'khung hinh anh ban.jpg'))
    f_b4 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'khung hinh anh ban B4.jpg'))
    f_b5 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'khung hinh anh ban B5.jpg'))
    f_b6 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'khung hinh anh ban B6.jpg'))

    frames = [f_dlg, f_b3, f_b3, f_b4, f_b5, f_b6, f_b3]
    frame_iter = iter(frames)

    def mock_capture(region=None):
        try:
            return next(frame_iter), (0, 0)
        except StopIteration:
            return f_b3, (0, 0)

    farm_engine.capturer.capture.side_effect = mock_capture

    res = farm_engine.step_sell_cycle()
    assert res is True
    assert farm_engine.stats["sell_cycles"] == 1
    assert farm_engine.input_sim.click.called


def test_farm_engine_execute_harvest_round_never_clicks_unreadable_or_inflight_crop(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    cards = farm_engine.digit_reader.scan_cards(b8)
    card = cards[0]
    cx, cy = card.get_click_point()
    farm_engine._fixed_harvest_point = (cx, cy)

    # Corrupt card's weight to 9999.0 (unreadable during animation)
    farm_engine.digit_reader.scan_cards = MagicMock(return_value=[
        type("FakeCard", (), {
            "btn_x": card.btn_x, "btn_y": card.btn_y,
            "btn_w": card.btn_w, "btn_h": card.btn_h,
            "weight": 9999.0, "is_clipped": False, "card_index": 1
        })()
    ])

    clicks = []
    farm_engine.input_sim.click.side_effect = lambda x, y, **kwargs: clicks.append((x, y))

    # Round: weight is 9999.0 -> Must NOT click!
    h, s = farm_engine.execute_harvest_round(b8, max_kg=3.0)
    assert h is False
    assert s is False
    assert len(clicks) == 0, "Must NEVER click on an unreadable / 9999.0kg crop!"


def test_farm_engine_fixed_point_watchdog_unblocks_stuck_card(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    cards = farm_engine.digit_reader.scan_cards(b8)
    card = cards[0]
    cx, cy = card.get_click_point()
    farm_engine._fixed_harvest_point = (cx, cy)
    farm_engine._fixed_point_unsettled_count = 0

    # Corrupt card's weight to 9999.0 (unreadable during animation or glitch)
    farm_engine.digit_reader.scan_cards = MagicMock(return_value=[
        type("FakeCard", (), {
            "btn_x": card.btn_x, "btn_y": card.btn_y,
            "btn_w": card.btn_w, "btn_h": card.btn_h,
            "weight": 9999.0, "is_clipped": False, "card_index": 1,
            "get_click_point": lambda: (cx, cy)
        })()
    ])

    # Calls 1 and 2: waiting for settling
    farm_engine.execute_harvest_round(b8, max_kg=3.0)
    assert farm_engine._fixed_harvest_point == (cx, cy)
    farm_engine.execute_harvest_round(b8, max_kg=3.0)
    assert farm_engine._fixed_harvest_point == (cx, cy)

    # Call 3: Watchdog triggers, resets _fixed_harvest_point!
    farm_engine.execute_harvest_round(b8, max_kg=3.0)
    assert farm_engine._fixed_harvest_point is None
    assert farm_engine._fixed_point_unsettled_count == 0


def test_can_harvest_list_scroll_guards(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    
    # 1. Empty cards -> False
    assert farm_engine.can_harvest_list_scroll([], b8) is False

    # 2. Fewer than 6 cards (e.g. 5 cards like Mango user screenshot) -> False
    fake_cards_5 = [
        type("FakeCard", (), {"btn_x": 100, "btn_y": 200 + i * 130, "btn_w": 140, "btn_h": 85, "weight": 0.55, "is_clipped": False})()
        for i in range(5)
    ]
    assert farm_engine.can_harvest_list_scroll(fake_cards_5, b8) is False

    # 3. Odd number of cards (e.g. 7 cards, incomplete row) -> False
    fake_cards_7 = [
        type("FakeCard", (), {"btn_x": 100, "btn_y": 200 + i * 65, "btn_w": 140, "btn_h": 85, "weight": 0.55, "is_clipped": False})()
        for i in range(7)
    ]
    assert farm_engine.can_harvest_list_scroll(fake_cards_7, b8) is False

    # 4. Scrollbar at bottom -> False
    farm_engine.get_scrollbar_info = MagicMock(return_value=(0.3, 0.98, True))
    fake_cards_8 = [
        type("FakeCard", (), {"btn_x": 100, "btn_y": 200 + i * 65, "btn_w": 140, "btn_h": 85, "weight": 0.55, "is_clipped": False})()
        for i in range(8)
    ]
    assert farm_engine.can_harvest_list_scroll(fake_cards_8, b8) is False

    # 5. Normal full page, scrollbar at top -> True
    farm_engine.get_scrollbar_info = MagicMock(return_value=(0.3, 0.4, False))
    assert farm_engine.can_harvest_list_scroll(fake_cards_8, b8) is True


def test_harvest_round_safe_center_preference(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    
    # Card 1 at Row 1 (btn_y = 220), Card 2 at Row 3 (btn_y = 520, Center), Card 3 at Row 5 (btn_y = 780, Bottom)
    # Both are eligible (< 2.0kg)
    c_top = type("FakeCard", (), {"card_index": 1, "btn_x": 400, "btn_y": 220, "btn_w": 140, "btn_h": 85, "weight": 1.2, "is_clipped": False, "get_click_point": lambda *args, **kwargs: (450, 240)})()
    c_center = type("FakeCard", (), {"card_index": 2, "btn_x": 400, "btn_y": 520, "btn_w": 140, "btn_h": 85, "weight": 1.1, "is_clipped": False, "get_click_point": lambda *args, **kwargs: (450, 540)})()
    c_bottom = type("FakeCard", (), {"card_index": 3, "btn_x": 400, "btn_y": 780, "btn_w": 140, "btn_h": 85, "weight": 1.0, "is_clipped": False, "get_click_point": lambda *args, **kwargs: (450, 800)})()

    farm_engine.digit_reader.scan_cards = MagicMock(return_value=[c_top, c_center, c_bottom])
    farm_engine._fixed_harvest_point = None

    harvested, should_scroll = farm_engine.execute_harvest_round(b8, max_kg=2.0)
    assert harvested is True
    assert should_scroll is False
    # Must lock onto center card at (450, 540)
    assert farm_engine._fixed_harvest_point == (450, 540)


def test_harvest_round_nudges_bottom_only_eligible_cards(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    
    # Only Row 4-5 card is eligible (< 2.0kg), cards in Rows 1-3 are heavy (>= 2.0kg)
    c_heavy_1 = type("FakeCard", (), {"card_index": 1, "btn_x": 400, "btn_y": 220, "btn_w": 140, "btn_h": 85, "weight": 3.5, "is_clipped": False, "get_click_point": lambda *args, **kwargs: (450, 240)})()
    c_heavy_2 = type("FakeCard", (), {"card_index": 2, "btn_x": 400, "btn_y": 380, "btn_w": 140, "btn_h": 85, "weight": 3.2, "is_clipped": False, "get_click_point": lambda *args, **kwargs: (450, 400)})()
    c_bottom = type("FakeCard", (), {"card_index": 3, "btn_x": 400, "btn_y": 720, "btn_w": 140, "btn_h": 85, "weight": 1.5, "is_clipped": False, "get_click_point": lambda *args, **kwargs: (450, 740)})()

    # After nudge, simulated shifted card is in row 3 (btn_y = 500)
    c_shifted = type("FakeCard", (), {"card_index": 3, "btn_x": 400, "btn_y": 500, "btn_w": 140, "btn_h": 85, "weight": 1.5, "is_clipped": False, "get_click_point": lambda *args, **kwargs: (450, 520)})()

    farm_engine.digit_reader.scan_cards = MagicMock(side_effect=[[c_heavy_1, c_heavy_2, c_bottom], [c_heavy_1, c_heavy_2, c_shifted]])
    farm_engine.can_harvest_list_scroll = MagicMock(return_value=True)
    farm_engine.scroll_harvest_list_down = MagicMock(return_value=True)
    farm_engine._fixed_harvest_point = None

    harvested, should_scroll = farm_engine.execute_harvest_round(b8, max_kg=2.0)
    # Nudges up gently to center, then locks onto shifted center crop and harvests it!
    assert farm_engine.scroll_harvest_list_down.called
    assert harvested is True
    assert should_scroll is False
    assert farm_engine._fixed_harvest_point == (450, 520)


def test_harvest_round_exits_immediately_when_no_scroll_possible(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    
    # 5 cards, all >= 0.5kg (like user's Mango screenshot)
    fake_cards_5 = [
        type("FakeCard", (), {"card_index": i, "btn_x": 400, "btn_y": 220 + i * 130, "btn_w": 140, "btn_h": 85, "weight": 0.55 + i * 0.02, "is_clipped": False, "get_click_point": lambda *args, **kwargs: (450, 240)})()
        for i in range(5)
    ]
    farm_engine.digit_reader.scan_cards = MagicMock(return_value=fake_cards_5)
    farm_engine._fixed_harvest_point = None

    harvested, should_scroll = farm_engine.execute_harvest_round(b8, max_kg=0.50)
    assert harvested is False
    # can_harvest_list_scroll returns False -> should_scroll must be False! Zero drag!
    assert should_scroll is False


def test_run_loop_multi_fruit_sequential_transition(farm_engine):
    # Setup 2 Category A fruits: Hạt dẻ and Sầu riêng
    farm_engine.cfg_mgr.rules = {
        "Hạt dẻ": FruitRule(name="Hạt dẻ", max_kg=3.0, enabled=True),
        "Sầu riêng": FruitRule(name="Sầu riêng", max_kg=2.5, enabled=True)
    }
    farm_engine.cfg_mgr.auto_sell = True

    harvest_calls = []
    def mock_harvest_single(fruit_name, max_kg):
        harvest_calls.append(fruit_name)
        farm_engine.stats["harvested_count"] += 5

    farm_engine._harvest_single_fruit = mock_harvest_single
    farm_engine.step_sell_cycle = MagicMock(return_value=True)
    farm_engine.close_harvest_window = MagicMock(return_value=True)
    farm_engine.capturer.capture.return_value = (np.zeros((1080, 1920, 3), dtype=np.uint8), (0, 0))
    farm_engine.count_sellable_crops_in_shop = MagicMock(return_value=0)

    farm_engine._run_loop()

    # Verified sequential transition: Hạt dẻ then Sầu riêng
    assert harvest_calls == ["Hạt dẻ", "Sầu riêng"]
    # Step sell cycle called after each fruit that had harvested items
    assert farm_engine.step_sell_cycle.call_count >= 2


def test_find_close_button_returns_none_when_modal_not_open(farm_engine):
    # Blank frame without [X] button
    clean_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    assert farm_engine.find_close_button(clean_frame, allow_fallback=False) is None
    # With allow_fallback=True (only when actively closing modals)
    assert farm_engine.find_close_button(clean_frame, allow_fallback=True) == (1595, 146, 67, 60)


def test_is_harvest_window_open_state_isolation(farm_engine):
    b8 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'B8.jpg'))
    empty_screen = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tests', 'fixtures', 'farm', 'man_hinh_het_trai.png'))
    empty_1080 = cv2.resize(empty_screen, (1920, 1080))
    
    # 1. Real harvest modal screens -> True
    assert farm_engine.is_harvest_window_open(b8) is True
    assert farm_engine.is_harvest_window_open(empty_1080) is True

    # 2. Main screen HUD (only B1/B2, NO modal [X] or cards) -> Strictly False!
    b1_tpl = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B1.png'))
    b2_tpl = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B2.png'))
    hud_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)
    hud_frame[180:180+b1_tpl.shape[0], 1635:1635+b1_tpl.shape[1]] = b1_tpl
    hud_frame[180:180+b2_tpl.shape[0], 1540:1540+b2_tpl.shape[1]] = b2_tpl

    assert farm_engine.is_harvest_window_open(hud_frame) is False
    # And HUD buttons must be detected correctly
    assert farm_engine.find_hud_harvest_button(hud_frame) is not None
    assert farm_engine.find_hud_sell_button(hud_frame) is not None


def test_click_hud_harvest_button_clicks_strictly_inside_green_circle(farm_engine):
    clicks = []
    farm_engine.input_sim.click.side_effect = lambda x, y, **kw: clicks.append((x, y))

    hit_b2 = (1540, 180, 90, 115)
    for _ in range(50):
        farm_engine.click_hud_harvest_button(hit_b2)

    assert len(clicks) == 50
    for cx, cy in clicks:
        assert 1570 <= cx <= 1605, f'cx={cx} must stay inside green circle horizontally!'
        assert 200 <= cy <= 235, f'cy={cy} must stay inside green circle vertically, strictly avoiding text!'


def test_click_hud_sell_button_clicks_strictly_inside_red_circle(farm_engine):
    clicks = []
    farm_engine.input_sim.click.side_effect = lambda x, y, **kw: clicks.append((x, y))

    hit_b1 = (1635, 180, 90, 115)
    for _ in range(50):
        farm_engine.click_hud_sell_button(hit_b1)

    assert len(clicks) == 50
    for cx, cy in clicks:
        assert 1665 <= cx <= 1700, f'cx={cx} must stay inside red circle horizontally!'
        assert 205 <= cy <= 240, f'cy={cy} must stay inside red circle vertically, strictly avoiding text!'


def test_click_rect_safeguards_hud_aspect_ratio(farm_engine):
    clicks = []
    farm_engine.input_sim.click.side_effect = lambda x, y, **kw: clicks.append((x, y))

    hit_hud = (1540, 180, 90, 115)
    for _ in range(50):
        farm_engine.click_rect(hit_hud)

    assert len(clicks) == 50
    for cx, cy in clicks:
        assert cy <= 180 + 65, f'cy={cy} must NEVER reach label text (>= 250) even via generic click_rect!'


def test_find_tab_nong_san_matches_on_real_game_frame(farm_engine):
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    fixture_path = os.path.join(base_dir, 'tests', 'fixtures', 'farm', 'khung hinh anh ban.jpg')
    real_frame = cv2.imread(fixture_path)
    assert real_frame is not None, f'Fixture file not found: {fixture_path}'
    hit = farm_engine.find_tab_nong_san(real_frame)
    assert hit is not None, 'find_tab_nong_san must locate the Nông sản tab on real game frame!'
    x, y, w, h = hit
    assert w > 0 and h > 0


def test_step_setup_filter_strictly_checks_chk_dot_bien_first(farm_engine):
    """
    Verifies that 'Ngoại trừ trái đột biến' (B4) is processed BEFORE Tab Nông sản (B5)
    when both are visible on the modal screen, ensuring B4 is never skipped.
    """
    b4 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B4.jpg'))
    b5 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B5.jpg'))
    b6 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'item_hat_de.png'))
    b7 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B7.jpg'))

    # Frame containing modal with B4, B5, B6, B7
    frame_modal = np.zeros((1080, 1920, 3), dtype=np.uint8)
    frame_modal[100:100+b4.shape[0], 100:100+b4.shape[1]] = b4
    frame_modal[250:250+b5.shape[0], 250:250+b5.shape[1]] = b5
    frame_modal[400:400+b6.shape[0], 400:400+b6.shape[1]] = b6
    frame_modal[800:800+b7.shape[0], 800:800+b7.shape[1]] = b7

    farm_engine.capturer.capture.return_value = (frame_modal, (0, 0))

    clicks = []
    farm_engine.input_sim.click.side_effect = lambda x, y, **kw: clicks.append((x, y))

    res = farm_engine.step_setup_filter(frame_modal, "Hạt dẻ")
    assert res is True
    # clicks[0] must be inside B4 (Ngoại trừ trái đột biến)
    assert len(clicks) >= 3
    b4_click_x, b4_click_y = clicks[0]
    assert 100 <= b4_click_x <= 100 + 50, f"First click must be on B4 checkbox! Got x={b4_click_x}"
    assert 100 <= b4_click_y <= 100 + b4.shape[0], f"First click must be on B4 checkbox! Got y={b4_click_y}"

    # clicks[1] must be inside B5 (Tab Nông sản)
    b5_click_x, b5_click_y = clicks[1]
    assert 250 <= b5_click_x <= 250 + b5.shape[1], f"Second click must be on B5 tab! Got x={b5_click_x}"
    assert 250 <= b5_click_y <= 250 + b5.shape[0], f"Second click must be on B5 tab! Got y={b5_click_y}"



def test_hud_detection_on_windowed_and_nonstandard_screens(farm_engine):
    """Verifies B1 and B2 HUD buttons are detected on windowed / non-standard aspect ratios."""
    # Test on a small 630x328 windowed frame with buttons placed at non-standard coords
    fh, fw = 328, 630
    frame = np.full((fh, fw, 3), 40, dtype=np.uint8)
    b1_core = farm_engine._templates.get("core_b1_ban")
    b2_core = farm_engine._templates.get("core_b2_harvest")
    if b1_core is not None and b2_core is not None:
        frame[194:194+b1_core.shape[0], 362:362+b1_core.shape[1]] = b1_core
        frame[194:194+b2_core.shape[0], 268:268+b2_core.shape[1]] = b2_core

        hit_b1 = farm_engine.find_hud_sell_button(frame)
        hit_b2 = farm_engine.find_hud_harvest_button(frame)
        hit_oliver = farm_engine.find_oliver_basket(frame)

        assert hit_b1 is not None, "Bán (B1) must be detected on windowed screen without being cropped by ROI!"
        assert hit_b2 is not None, "Thu hoạch (B2) must be detected on windowed screen!"
        assert hit_oliver is None, "Oliver basket must NOT be detected when not present!"


def test_step_open_harvest_window_two_step_order(farm_engine):
    """Verifies strict 2-step order: clicks B1 first if not at Oliver, then clicks B2 when at Oliver."""
    clicks = []
    farm_engine.input_sim.click.side_effect = lambda x, y, **kw: clicks.append((x, y))

    b1_core = farm_engine._templates.get("core_b1_ban")
    b2_core = farm_engine._templates.get("core_b2_harvest")
    oliver_tpl = farm_engine._templates.get("oliver_basket")
    if b1_core is None or b2_core is None or oliver_tpl is None:
        return

    # Scenario 1: Character is in farm field (Oliver NOT visible, B1 and B2 visible)
    farm_engine._teleported_to_oliver = False
    field_frame = np.full((575, 1024, 3), 50, dtype=np.uint8)
    field_frame[100:100+b1_core.shape[0], 880:880+b1_core.shape[1]] = b1_core
    field_frame[100:100+b2_core.shape[0], 820:820+b2_core.shape[1]] = b2_core

    # Mock capturer to return field_frame
    farm_engine.capturer.capture.return_value = (field_frame, None)

    farm_engine.step_open_harvest_window(field_frame)
    assert len(clicks) == 2, "Must click B1 to teleport, then B2 to open harvest!"
    # Check that click was inside B1
    assert 880 <= clicks[0][0] <= 880 + b1_core.shape[1] + 15
    assert farm_engine._teleported_to_oliver is True

    # Scenario 2: Character is now at Oliver (Oliver visible)
    clicks.clear()
    oliver_frame = np.full((575, 1024, 3), 50, dtype=np.uint8)
    oliver_frame[90:90+oliver_tpl.shape[0], 480:480+oliver_tpl.shape[1]] = oliver_tpl
    oliver_frame[100:100+b2_core.shape[0], 820:820+b2_core.shape[1]] = b2_core
    farm_engine.capturer.capture.return_value = (oliver_frame, None)

    farm_engine.step_open_harvest_window(oliver_frame)
    assert len(clicks) == 1, "Must click B2 (Thu hoạch) when already at Oliver!"
    assert 820 <= clicks[0][0] <= 820 + b2_core.shape[1] + 15


def test_farm_engine_dismisses_quit_game_dialog(farm_engine):
    """Verifies that if the quit confirmation modal appears, the bot clicks 'Không, tôi muốn chơi thêm chút nữa.'"""
    tpl = farm_engine._templates.get("btn_khong_thoat")
    assert tpl is not None, "btn_khong_thoat template must be loaded!"

    # Create synthetic frame with quit dialog button
    fh, fw = 575, 1024
    frame = np.full((fh, fw, 3), 40, dtype=np.uint8)
    th, tw = tpl.shape[:2]
    # Place button in center ROI
    bx, by = 400, 310
    frame[by:by+th, bx:bx+tw] = tpl

    farm_engine.input_sim.click.reset_mock()
    farm_engine.input_sim.press_key.reset_mock()

    res = farm_engine.dismiss_quit_game_dialog_if_present(frame)
    assert res is True
    assert farm_engine.input_sim.click.called
    click_x, click_y = farm_engine.input_sim.click.call_args[0][:2]
    assert bx <= click_x <= bx + tw
    assert by <= click_y <= by + th
    assert not farm_engine.input_sim.press_key.called


def test_farm_engine_handles_space_prompt_notice_modal(farm_engine):
    """Verifies that notice modals (#102509) are dismissed with Space key and 0 mouse clicks."""
    tpl = farm_engine._templates.get("prompt_space_cyan")
    assert tpl is not None, "prompt_space_cyan template must be loaded!"

    fh, fw = 575, 1024
    frame = np.full((fh, fw, 3), 40, dtype=np.uint8)
    th, tw = tpl.shape[:2]
    # Place space icon in lower center
    frame[450:450+th, 480:480+tw] = tpl

    farm_engine.input_sim.click.reset_mock()
    farm_engine.input_sim.press_key.reset_mock()

    res = farm_engine.handle_space_prompt_if_present(frame)
    assert res is True
    assert farm_engine.input_sim.press_key.called
    assert farm_engine.input_sim.press_key.call_args[0][0] == "space"
    assert not farm_engine.input_sim.click.called


def test_farm_engine_detects_harvest_window_multi_scale(farm_engine):
    """Verifies that harvest window is correctly detected across windowed resolutions (e.g. scale 0.70)."""
    tpl_loc = farm_engine._templates.get("btn_loc")
    assert tpl_loc is not None, "btn_loc template must be loaded!"

    fh, fw = 575, 1024
    frame = np.full((fh, fw, 3), 200, dtype=np.uint8)
    # Scale btn_loc to 0.70
    s = 0.70
    th, tw = int(tpl_loc.shape[0] * s), int(tpl_loc.shape[1] * s)
    scaled_loc = cv2.resize(tpl_loc, (tw, th))
    # Place in top-right ROI
    frame[25:25+th, 800:800+tw] = scaled_loc

    assert farm_engine.is_harvest_window_open(frame) is True
