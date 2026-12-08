import json
import os
import re
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest


def test_obsidian_html_exists_and_is_100_percent_offline():
    html_path = Path("ui/obsidian_glass.html")
    assert html_path.is_file(), "ui/obsidian_glass.html must exist"
    content = html_path.read_text(encoding="utf-8")

    # Must not rely on external CDNs so PyInstaller .exe works completely offline
    assert not re.search(r'<script[^>]+src=["\']https?://', content, re.I)
    assert not re.search(r'<link[^>]+href=["\']https?://', content, re.I)

    # Required custom frameless titlebar & controls
    assert "pywebview-drag-region" in content
    assert "toggleTopmost" in content or "toggle_topmost" in content
    assert "toggleTransparent" in content or "toggle_transparent" in content
    assert "toggleMiniMode" in content or "toggle_mini_mode" in content
    assert "setControlMode" in content or "set_control_mode" in content


def _make_controller(tmp_path, monkeypatch):
    from core.hotkey_manager import HotkeyManager
    import app_gui

    monkeypatch.setattr(HotkeyManager, "register", lambda self, *a, **kw: None)
    monkeypatch.setattr(HotkeyManager, "unregister_all", lambda self: None)

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "fishing": {
                    "selected_character": "columbinaa.png",
                    "character_locked": True,
                    "control_mode": "pc_keyboard",
                },
                "hotkeys": {"start": "f1", "stop": "f2"},
                "templates": {},
                "thresholds": {"b2_ten_nhan_vat": 0.65},
            }
        ),
        encoding="utf-8",
    )

    farm_cfg_path = tmp_path / "farm_config.json"
    farm_cfg_path.write_text(
        json.dumps(
            {
                "auto_sell": True,
                "fruits": [
                    {"name": "Dưa hấu", "enabled": True, "max_kg": 5.0},
                    {"name": "Dâu tây", "enabled": True, "max_kg": 0.0},
                ],
            }
        ),
        encoding="utf-8",
    )

    ctrl = app_gui.BotAppController(
        config_path=str(cfg_path),
        farm_config_path=str(farm_cfg_path),
        start_timers=False,
    )
    return ctrl, cfg_path


def test_controller_initial_state_and_mode_switching(tmp_path, monkeypatch):
    ctrl, cfg_path = _make_controller(tmp_path, monkeypatch)
    snap = ctrl.get_initial_state()

    for key in (
        "active_mode",
        "is_mini",
        "is_topmost",
        "is_transparent",
        "fish_count",
        "control_mode",
        "characters",
        "selected_character",
        "character_locked",
        "farm_rules",
        "farm_auto_sell",
        "fishing_state",
        "farm_state",
    ):
        assert key in snap

    assert snap["active_mode"] == "FISHING"
    assert snap["is_topmost"] is True
    assert snap["control_mode"] == "pc_keyboard"

    res = ctrl.switch_mode("FARM")
    assert res["active_mode"] == "FARM"
    assert ctrl.active_mode == "FARM"

    res = ctrl.switch_mode("FISHING")
    assert res["active_mode"] == "FISHING"

    ctrl.engine.set_control_mode = MagicMock()
    res_emu = ctrl.set_control_mode("emulator_click")
    assert res_emu["control_mode"] == "emulator_click"
    ctrl.engine.set_control_mode.assert_called_once_with("emulator_click")

    persisted = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert persisted["fishing"]["control_mode"] == "emulator_click"

    ctrl.on_engine_mode_changed("pc_keyboard")
    events = ctrl.poll_events()
    assert any(ev["type"] == "mode_changed" and ev["mode"] == "pc_keyboard" for ev in events)


def test_controller_window_controls_mini_topmost_opacity(tmp_path, monkeypatch):
    ctrl, _ = _make_controller(tmp_path, monkeypatch)
    resized = []
    topmost_calls = []
    opacity_calls = []

    ctrl.bind_window_callbacks(
        on_resize=lambda w, h: resized.append((w, h)),
        on_topmost=lambda v: topmost_calls.append(v),
        on_opacity=lambda a: opacity_calls.append(a),
    )

    r1 = ctrl.toggle_mini_mode()
    assert r1["is_mini"] is True
    assert resized[-1] == (430, 228)

    r2 = ctrl.toggle_mini_mode()
    assert r2["is_mini"] is False
    assert resized[-1] == (430, 525)

    t1 = ctrl.toggle_topmost()
    assert t1["is_topmost"] is False
    assert topmost_calls[-1] is False

    o1 = ctrl.toggle_transparent()
    assert o1["is_transparent"] is True
    assert opacity_calls[-1] == pytest.approx(0.85)


def test_controller_character_lock_and_selection(tmp_path, monkeypatch):
    ctrl, cfg_path = _make_controller(tmp_path, monkeypatch)

    unlocked = ctrl.toggle_character_lock()
    assert unlocked["character_locked"] is False

    res = ctrl.select_character("__AUTO__")
    assert res["selected_character"] == "__AUTO__"
    assert res["character_locked"] is True
    assert ctrl.engine.plate_locator._auto_mode is True

    saved = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert saved["fishing"]["selected_character"] == "__AUTO__"


def test_controller_logs_and_farm_crud_and_mutual_exclusion(tmp_path, monkeypatch):
    from bot_engine import BotState
    from core.farm_engine import FarmState

    ctrl, _ = _make_controller(tmp_path, monkeypatch)

    assert ctrl._format_simple_log("Đã thấy nút Quăng Cần tại (100, 200)")[1] == "STEP_CAST"
    assert ctrl._format_simple_log("PHÁT HIỆN DẤU CHẤM THAN tại 300, 400")[1] == "STEP_BITE"
    assert ctrl._format_simple_log("HOÀN THÀNH 1 VÒNG CÂU")[1] == "ROUND_COMPLETE"

    ctrl.on_engine_log("PHÁT HIỆN DẤU CHẤM THAN tại 300, 400")
    ctrl.on_farm_log("🎉 ĐÃ THU HOẠCH Dưa hấu")
    events = ctrl.poll_events()
    assert any(ev["type"] == "fishing_log" for ev in events)
    assert any(ev["type"] == "farm_log" for ev in events)

    # Farm CRUD
    r_tog = ctrl.toggle_fruit("Dưa hấu")
    assert any(r["name"] == "Dưa hấu" and r["enabled"] is False for r in r_tog["farm_rules"])

    r_kg = ctrl.update_fruit_kg("Dưa hấu", "6.5")
    assert any(r["name"] == "Dưa hấu" and r["max_kg"] == pytest.approx(6.5) for r in r_kg["farm_rules"])

    r_add = ctrl.add_fruit("Xoài", "4.0")
    assert any(r["name"] == "Xoài" and r["max_kg"] == pytest.approx(4.0) for r in r_add["farm_rules"])

    r_del = ctrl.delete_fruit("Xoài")
    assert not any(r["name"] == "Xoài" for r in r_del["farm_rules"])

    r_sell = ctrl.set_auto_sell(False)
    assert r_sell["farm_auto_sell"] is False

    # Mutual exclusion
    ctrl.engine.state = BotState.STAGE_2
    warn_farm = ctrl.start_farm_bot()
    assert warn_farm["ok"] is False

    ctrl.engine.state = BotState.STOPPED
    ctrl.farm_engine.state = FarmState.HARVESTING
    warn_fish = ctrl.start_bot()
    assert warn_fish["ok"] is False


def test_farm_auto_hides_window_on_start_and_restores_on_stop_or_complete(tmp_path, monkeypatch):
    from bot_engine import BotState
    from core.farm_engine import FarmState

    ctrl, _ = _make_controller(tmp_path, monkeypatch)
    hide_calls = []
    show_calls = []
    ctrl.bind_window_callbacks(
        on_hide=lambda: hide_calls.append(1),
        on_show=lambda: show_calls.append(1),
    )
    ctrl.farm_engine.start = MagicMock()
    ctrl.farm_engine.stop = MagicMock()

    # Blocked start (fishing running) must NOT hide window
    ctrl.engine.state = BotState.STAGE_1
    res_blocked = ctrl.start_farm_bot()
    assert res_blocked["ok"] is False
    assert hide_calls == []
    assert ctrl.is_hidden_for_farm is False

    # Valid start -> hides window (and does NOT shrink to mini mode)
    ctrl.engine.state = BotState.STOPPED
    res_ok = ctrl.start_farm_bot()
    assert res_ok["ok"] is True
    assert ctrl.is_hidden_for_farm is True
    assert ctrl.is_mini is False
    assert len(hide_calls) == 1
    ctrl.farm_engine.start.assert_called_once()

    # Manual F6 stop -> restores window
    ctrl.stop_farm_bot()
    assert ctrl.is_hidden_for_farm is False
    assert len(show_calls) == 1
    ctrl.farm_engine.stop.assert_called_once()

    # Start again -> COMPLETED followed by STOPPED must call on_show exactly once (idempotent)
    ctrl.start_farm_bot()
    assert ctrl.is_hidden_for_farm is True
    assert len(hide_calls) == 2

    ctrl.on_farm_state_change(FarmState.COMPLETED)
    ctrl.on_farm_state_change(FarmState.STOPPED)
    assert ctrl.is_hidden_for_farm is False
    assert len(show_calls) == 2
