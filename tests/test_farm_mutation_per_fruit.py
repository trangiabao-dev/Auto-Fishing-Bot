import os
import json
from unittest.mock import MagicMock

import cv2
import numpy as np
import pytest

from core.farm_config_manager import FarmConfigManager
from core.farm_engine import FarmEngine
from core.hotkey_manager import HotkeyManager


def _make_b4_frame(checked: bool) -> np.ndarray:
    b4 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B4.jpg'))
    frame = np.full((1080, 1920, 3), 220, dtype=np.uint8)
    frame[720 : 720 + b4.shape[0], 180 : 180 + b4.shape[1]] = b4
    if checked:
        frame[732:774, 194:236] = (255, 180, 0)  # Cyan-blue checked box
    return frame


def test_farm_config_exclude_mutation_persistence(tmp_path):
    cfg_path = tmp_path / "farm_config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "auto_sell": True,
                "fruits": [
                    {"name": "Hạt dẻ", "max_kg": 3.0, "enabled": True},
                    {"name": "Xoài", "max_kg": 0.0, "enabled": True},
                ],
            }
        ),
        encoding="utf-8",
    )

    mgr = FarmConfigManager(config_path=str(cfg_path))
    assert mgr.get_rule("Hạt dẻ").exclude_mutation is True
    assert mgr.get_rule("Xoài").exclude_mutation is True

    assert mgr.set_exclude_mutation("Xoài", False) is True

    # Reload from disk and verify persistence
    mgr2 = FarmConfigManager(config_path=str(cfg_path))
    assert mgr2.get_rule("Hạt dẻ").exclude_mutation is True
    assert mgr2.get_rule("Xoài").exclude_mutation is False

    mgr2.set_all_exclude_mutation(False)
    mgr3 = FarmConfigManager(config_path=str(cfg_path))
    assert mgr3.get_rule("Hạt dẻ").exclude_mutation is False
    assert mgr3.get_rule("Xoài").exclude_mutation is False

    mgr3.set_all_exclude_mutation(True)
    mgr4 = FarmConfigManager(config_path=str(cfg_path))
    assert mgr4.get_rule("Hạt dẻ").exclude_mutation is True
    assert mgr4.get_rule("Xoài").exclude_mutation is True


def test_step_setup_filter_toggles_dot_bien_checkbox_both_ways(tmp_path):
    mgr = FarmConfigManager(config_path=str(tmp_path / "cfg.json"))
    eng = FarmEngine(config_manager=mgr, capturer=MagicMock(), input_sim=MagicMock())

    b5 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B5.jpg'))
    b6 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'item_hat_de.png'))
    b7 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B7.jpg'))

    f_b5 = np.full((1080, 1920, 3), 220, dtype=np.uint8)
    f_b5[150 : 150 + b5.shape[0], 150 : 150 + b5.shape[1]] = b5

    f_b6 = np.full((1080, 1920, 3), 220, dtype=np.uint8)
    f_b6[200 : 200 + b6.shape[0], 200 : 200 + b6.shape[1]] = b6

    f_b7_unchecked = _make_b4_frame(checked=False)
    f_b7_unchecked[880 : 880 + b7.shape[0], 800 : 800 + b7.shape[1]] = b7

    # Case 1: exclude_mutation=False when B4 is ALREADY CHECKED -> MUST click B4 to uncheck it!
    f_checked_open = _make_b4_frame(checked=True)
    f_checked_open[880 : 880 + b7.shape[0], 800 : 800 + b7.shape[1]] = b7
    frames_1 = iter([f_b5, f_b6, f_b7_unchecked])
    eng.capturer.capture.side_effect = lambda region=None: (next(frames_1, f_b7_unchecked), (0, 0))
    clicks_1 = []
    eng.input_sim.click.side_effect = lambda x, y: clicks_1.append((x, y))

    assert eng.step_setup_filter(f_checked_open, "Hạt dẻ", exclude_mutation=False) is True
    # First click must be on B4 checkbox (x in [180..250], y in [720..786])
    assert any(180 <= x <= 260 and 720 <= y <= 786 for x, y in clicks_1)

    # Case 2: exclude_mutation=False when B4 is ALREADY UNCHECKED -> MUST NOT click B4!
    f_unchecked_open = _make_b4_frame(checked=False)
    f_unchecked_open[880 : 880 + b7.shape[0], 800 : 800 + b7.shape[1]] = b7
    frames_2 = iter([f_b5, f_b6, f_b7_unchecked])
    eng.capturer.capture.side_effect = lambda region=None: (next(frames_2, f_b7_unchecked), (0, 0))
    clicks_2 = []
    eng.input_sim.click.side_effect = lambda x, y: clicks_2.append((x, y))

    assert eng.step_setup_filter(f_unchecked_open, "Hạt dẻ", exclude_mutation=False) is True
    assert not any(180 <= x <= 260 and 720 <= y <= 786 for x, y in clicks_2)


def test_step_setup_multi_filter_deselects_other_fruits_and_unchecks_dot_bien(tmp_path):
    mgr = FarmConfigManager(config_path=str(tmp_path / "cfg.json"))
    eng = FarmEngine(config_manager=mgr, capturer=MagicMock(), input_sim=MagicMock())

    b5 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B5.jpg'))
    b_hd = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'item_hat_de.png'))
    b_xoai = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'item_xoai.png'))
    b7 = cv2.imread(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'farm', 'thu_hoach', 'B7.jpg'))

    f_open = _make_b4_frame(checked=True)
    f_open[880 : 880 + b7.shape[0], 800 : 800 + b7.shape[1]] = b7

    f_b5 = np.full((1080, 1920, 3), 220, dtype=np.uint8)
    f_b5[150 : 150 + b5.shape[0], 150 : 150 + b5.shape[1]] = b5

    # Frame after opening Nong San tab: Hat de is checked [✓] at (200, 200), Xoai is unchecked at (200, 420)
    f_items = np.full((1080, 1920, 3), 220, dtype=np.uint8)
    f_items[200 : 200 + b_hd.shape[0], 200 : 200 + b_hd.shape[1]] = b_hd
    card_w_hd = max(int(b_hd.shape[0] * 3.5), int(b_hd.shape[1] * 1.4))
    f_items[205 : 205 + b_hd.shape[0] - 10, 200 + int(card_w_hd * 0.72) : 200 + card_w_hd] = (255, 180, 0)
    f_items[420 : 420 + b_xoai.shape[0], 200 : 200 + b_xoai.shape[1]] = b_xoai
    f_items[880 : 880 + b7.shape[0], 800 : 800 + b7.shape[1]] = b7

    frames = iter([f_b5, f_items, f_items, f_items, f_items])
    eng.capturer.capture.side_effect = lambda region=None: (next(frames, f_items), (0, 0))
    clicks = []
    eng.input_sim.click.side_effect = lambda x, y: clicks.append((x, y))

    assert eng.step_setup_multi_filter(f_open, ["Xoài"], exclude_mutation=False) is True
    # 1) Clicked B4 to uncheck it
    assert any(180 <= x <= 260 and 720 <= y <= 786 for x, y in clicks)
    # 2) Clicked Hat de to deselect it
    assert any(200 <= x <= 200 + card_w_hd and 200 <= y <= 200 + b_hd.shape[0] for x, y in clicks)
    # 3) Clicked Xoai to select it
    card_w_xoai = max(int(b_xoai.shape[0] * 3.5), int(b_xoai.shape[1] * 1.4))
    assert any(200 <= x <= 200 + card_w_xoai and 420 <= y <= 420 + b_xoai.shape[0] for x, y in clicks)


def test_run_loop_splits_category_b_by_exclude_mutation(tmp_path):
    mgr = FarmConfigManager(config_path=str(tmp_path / "cfg.json"))
    mgr.auto_sell = False
    mgr.set_rule("Hạt dẻ", max_kg=3.0, enabled=True, exclude_mutation=True)
    mgr.set_rule("Đu đủ", max_kg=3.0, enabled=True, exclude_mutation=False)
    mgr.set_rule("Sầu riêng", max_kg=18.0, enabled=False, exclude_mutation=True)
    mgr.set_rule("Xoài", max_kg=0.0, enabled=True, exclude_mutation=True)
    mgr.set_rule("Cây đậu", max_kg=0.0, enabled=True, exclude_mutation=False)
    mgr.set_rule("Dừa", max_kg=0.0, enabled=False, exclude_mutation=False)

    eng = FarmEngine(config_manager=mgr, capturer=MagicMock(), input_sim=MagicMock())
    single_calls = []
    multi_calls = []
    eng._harvest_single_fruit = lambda name, kg, exclude_mutation=True: single_calls.append((name, kg, exclude_mutation))
    eng._harvest_multi_fruits_fast = lambda names, exclude_mutation=True: multi_calls.append((list(names), exclude_mutation))
    eng.close_harvest_window = MagicMock(return_value=True)

    eng._run_loop()

    assert single_calls == [
        ("Hạt dẻ", 3.0, True),
        ("Đu đủ", 3.0, False),
    ]
    assert multi_calls == [
        (["Xoài"], True),
        (["Cây đậu"], False),
    ]


def test_controller_mutation_api_methods(tmp_path, monkeypatch):
    import app_gui

    monkeypatch.setattr(HotkeyManager, "register", lambda self, *a, **kw: None)
    monkeypatch.setattr(HotkeyManager, "unregister_all", lambda self: None)

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"fishing": {"control_mode": "pc_keyboard"}}), encoding="utf-8")
    farm_cfg = tmp_path / "farm_config.json"
    farm_cfg.write_text(
        json.dumps(
            {
                "auto_sell": True,
                "fruits": [
                    {"name": "Xoài", "max_kg": 0.0, "enabled": True},
                    {"name": "Hạt dẻ", "max_kg": 3.0, "enabled": True},
                ],
            }
        ),
        encoding="utf-8",
    )

    ctrl = app_gui.BotAppController(config_path=str(cfg_path), farm_config_path=str(farm_cfg), start_timers=False)
    try:
        snap = ctrl.get_initial_state()
        assert all("exclude_mutation" in r and r["exclude_mutation"] is True for r in snap["farm_rules"])

        r1 = ctrl.toggle_fruit_mutation("Xoài")
        xoai = [r for r in r1["farm_rules"] if r["name"] == "Xoài"][0]
        assert xoai["exclude_mutation"] is False

        r2 = ctrl.set_all_fruits_mutation(False)
        assert all(r["exclude_mutation"] is False for r in r2["farm_rules"])

        r3 = ctrl.add_fruit("Mít", "5.0", False)
        mit = [r for r in r3["farm_rules"] if r["name"] == "Mít"][0]
        assert mit["exclude_mutation"] is False
    finally:
        ctrl.shutdown()
