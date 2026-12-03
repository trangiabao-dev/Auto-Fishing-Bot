import numpy as np
import pytest
from unittest.mock import MagicMock, patch
from core.farm_engine import FarmEngine, FarmState
from core.input_sim import InputSimulator


def test_focus_game_window_titles_include_emulators():
    """Verifies that focus_game_window includes LDPlayer, BlueStacks, and Play Together."""
    sim = InputSimulator()
    # Check default titles argument
    import inspect
    sig = inspect.signature(sim.focus_game_window)
    default_titles = sig.parameters["titles"].default

    assert "Play Together" in default_titles
    assert "PlayTogether" in default_titles
    assert "BlueStacks" in default_titles
    assert "LDPlayer" in default_titles
    assert "LdPlayer" in default_titles
    assert "dnplayer" in default_titles


def test_find_hud_harvest_button_rejects_emulator_chat_position():
    """
    On BlueStacks/LDPlayer (e.g. 1560x720), chat and emotes are at (382, 406).
    find_hud_harvest_button MUST reject any detection where X_center < 0.40 * width.
    """
    capturer = MagicMock()
    input_sim = MagicMock()
    engine = FarmEngine(capturer=capturer, input_sim=input_sim)

    # Frame 1560x720 (Ultrawide Mobile)
    frame = np.zeros((720, 1560, 3), dtype=np.uint8)

    # Mock find_template to simulate a false match at (382, 406, 87, 111)
    # 382 + 87/2 = 425.5 < 1560 * 0.40 = 624
    def mock_find(f, name, threshold=0.70, roi=None):
        if "harvest" in name:
            if roi is None or (roi[0] <= 382 and roi[0] + roi[2] >= 382 + 87):
                return (382, 406, 87, 111)
        return None

    engine.find_template = MagicMock(side_effect=mock_find)

    hit = engine.find_hud_harvest_button(frame)
    assert hit is None, f"Expected None due to Negative Zone veto, got {hit}"


def test_find_hud_sell_button_rejects_emulator_chat_position():
    """Verifies that find_hud_sell_button rejects detections in the left negative zone (X < 0.40W)."""
    capturer = MagicMock()
    input_sim = MagicMock()
    engine = FarmEngine(capturer=capturer, input_sim=input_sim)

    frame = np.zeros((720, 1560, 3), dtype=np.uint8)

    def mock_find(f, name, threshold=0.70, roi=None):
        if "ban" in name or "b1" in name:
            return (300, 200, 50, 50)  # center X = 325 < 624
        return None

    engine.find_template = MagicMock(side_effect=mock_find)

    hit = engine.find_hud_sell_button(frame)
    assert hit is None, f"Expected None due to Negative Zone veto, got {hit}"


def test_find_hud_buttons_accept_valid_right_side():
    """Verifies that valid buttons in the interaction zone (X >= 0.40W) are accepted."""
    capturer = MagicMock()
    input_sim = MagicMock()
    engine = FarmEngine(capturer=capturer, input_sim=input_sim)

    frame = np.zeros((720, 1560, 3), dtype=np.uint8)

    # Valid HUD button on right side: X=1200, Y=150, W=60, H=60 -> center=1230 > 624
    def mock_find(f, name, threshold=0.70, roi=None):
        if "core_b2_harvest" in name or "harvest_b2" in name:
            return (1200, 150, 60, 60)
        return None

    engine.find_template = MagicMock(side_effect=mock_find)

    hit = engine.find_hud_harvest_button(frame)
    assert hit == (1200, 150, 60, 60)


def test_click_hud_buttons_veto_negative_zone_clicks():
    """Defense-in-depth: click_hud_harvest_button must NOT dispatch clicks if target is in negative zone."""
    capturer = MagicMock()
    input_sim = MagicMock()
    engine = FarmEngine(capturer=capturer, input_sim=input_sim)

    # Target in chat region (X=382, W=87) on 1560px screen
    hit_chat = (382, 406, 87, 111)

    engine.click_hud_harvest_button(hit_chat, frame_width=1560)
    input_sim.click.assert_not_called()

    engine.click_hud_sell_button(hit_chat, frame_width=1560)
    input_sim.click.assert_not_called()

    # Valid target in right region (X=1200, W=87) -> click MUST be called
    hit_valid = (1200, 406, 87, 111)
    engine.click_hud_harvest_button(hit_valid, frame_width=1560)
    input_sim.click.assert_called_once()


def test_step_open_harvest_window_self_healing_escapes_loop():
    """
    Verifies that if step_open_harvest_window encounters consecutive failures (e.g. chat opened),
    it dispatches ESC to dismiss the overlay and recover.
    """
    capturer = MagicMock()
    input_sim = MagicMock()
    engine = FarmEngine(capturer=capturer, input_sim=input_sim)

    frame = np.zeros((720, 1560, 3), dtype=np.uint8)
    engine.dismiss_quit_game_dialog_if_present = MagicMock(return_value=False)
    engine.handle_space_prompt_if_present = MagicMock(return_value=False)
    engine.is_filter_modal_open = MagicMock(return_value=False)
    engine.is_harvest_window_open = MagicMock(return_value=False)
    engine.is_shop_open = MagicMock(return_value=False)
    engine.find_oliver_sell_option = MagicMock(return_value=None)
    engine.find_oliver_basket = MagicMock(return_value=None)
    engine.find_hud_sell_button = MagicMock(return_value=None)

    # Run 3 failures
    for _ in range(3):
        res = engine.step_open_harvest_window(frame)
        assert res is False

    input_sim.press_key.assert_not_called()

    # 4th failure triggers self-healing ESC
    res = engine.step_open_harvest_window(frame)
    assert res is False
    input_sim.press_key.assert_called_with("esc")
