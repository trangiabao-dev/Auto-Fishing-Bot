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


def test_fire_spirit_and_face_manager_assets_wired_offline():
    import app_gui

    fire_js = Path("ui/pet/nguyen_to/hoa_tinh_linh.js")
    face_js = Path("ui/core/mascot_face_manager.js")
    assert fire_js.is_file(), "ui/pet/nguyen_to/hoa_tinh_linh.js must exist"
    assert face_js.is_file(), "ui/core/mascot_face_manager.js must exist"
    assert "hoa_tinh_linh" in app_gui._discover_ui_mascots()

    html = Path("ui/obsidian_glass.html").read_text(encoding="utf-8")
    idx_prim = html.index('<script src="core/mascot_primitives.js"></script>')
    idx_face = html.index('<script src="core/mascot_face_manager.js"></script>')
    assert idx_face > idx_prim, "mascot_face_manager.js must load after mascot_primitives.js"
    assert '<script src="pet/nguyen_to/hoa_tinh_linh.js"></script>' in html
    assert 'id="mascot-face-backdrop"' in html
    assert 'id="btn-open-face-manager"' in html
    assert "snap.ui_face_config" in html

    engine_js = Path("ui/core/mascot_engine.js").read_text(encoding="utf-8")
    assert "#mascot-face-backdrop" in engine_js
    assert "MascotFaceManager" in engine_js
    assert "actionType:" in engine_js
    assert "actionTime:" in engine_js
    assert "af:face-changed" in engine_js


def test_controller_save_and_hydrate_face_config_copy_on_write(tmp_path, monkeypatch):
    import app_gui

    ctrl, cfg_path = _make_controller(tmp_path, monkeypatch)
    init_snap = ctrl.get_initial_state()
    assert init_snap["ui_face_config"] == {"activeSlot": "default", "slots": {}}

    # Backward compatibility with 6-arg callers
    res6 = ctrl.save_ui_prefs("firefly", "dot", False, True, "hoa_tinh_linh", False)
    assert res6["ok"] is True
    assert res6["ui_mascot_id"] == "hoa_tinh_linh"
    assert res6["ui_face_config"] == {"activeSlot": "default", "slots": {}}

    # 7-arg save with valid custom_1 + invalid custom_99
    res7 = ctrl.save_ui_prefs(
        None,
        None,
        None,
        None,
        None,
        None,
        {
            "activeSlot": "custom_1",
            "slots": {
                "custom_1": {
                    "name": "Tùy chỉnh 1",
                    "style": "mochi",
                    "map": {"normal": "happy"},
                },
                "custom_99": {"name": "Invalid"},
            },
        },
    )
    assert res7["ui_face_config"]["activeSlot"] == "custom_1"
    assert "custom_1" in res7["ui_face_config"]["slots"]
    assert "custom_99" not in res7["ui_face_config"]["slots"]

    persisted = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert persisted["ui"]["face_config"]["activeSlot"] == "custom_1"

    # Re-instantiate controller and verify hydration
    ctrl2 = app_gui.BotAppController(
        config_path=str(cfg_path),
        farm_config_path=str(tmp_path / "farm_config.json"),
        start_timers=False,
    )
    assert ctrl2.get_initial_state()["ui_face_config"]["activeSlot"] == "custom_1"

    # Active slot missing in slots -> safely falls back to default
    res_fallback = ctrl2.save_ui_prefs(
        None, None, None, None, None, None, {"activeSlot": "custom_3", "slots": {}}
    )
    assert res_fallback["ui_face_config"]["activeSlot"] == "default"


def test_clear_webview2_http_cache_preserves_local_storage(tmp_path):
    import app_gui

    storage_dir = tmp_path / ".webview2_cache"
    default_dir = storage_dir / "EBWebView" / "Default"
    cache_dir = default_dir / "Cache"
    code_cache_dir = default_dir / "Code Cache"
    ls_dir = default_dir / "Local Storage"
    for d in (cache_dir, code_cache_dir, ls_dir):
        d.mkdir(parents=True, exist_ok=True)
        (d / "dummy.dat").write_text("x", encoding="utf-8")

    app_gui._clear_webview2_http_cache(str(storage_dir))

    assert not cache_dir.exists()
    assert not code_cache_dir.exists()
    assert (ls_dir / "dummy.dat").is_file()


def test_app_icon_and_avatar_assets_and_build_wiring(monkeypatch):
    from PIL import Image
    import app_gui
    import build_exe
    import ui.window_win32 as win32

    icon_path = Path("assets/app_icon.ico")
    assert icon_path.is_file()

    with Image.open(icon_path) as ico:
        sizes = ico.info.get("sizes") or set()
        for req in ((16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)):
            assert req in sizes, f"Missing ICO size {req}"

    cmd = build_exe.get_pyinstaller_command(os.path.abspath("."))
    assert "--icon" in cmd
    idx = cmd.index("--icon")
    assert os.path.normcase(cmd[idx + 1]) == os.path.normcase(os.path.abspath(str(icon_path)))

    assert os.path.normcase(app_gui.get_app_icon_path()) == os.path.normcase(os.path.abspath(str(icon_path)))

    # set_window_icon & set_app_user_model_id must be safe on invalid inputs / non-Windows
    win32.set_app_user_model_id("AutoFishingBot.Pro.v2.6")
    assert win32.set_window_icon(0, str(icon_path)) is False
    assert win32.set_window_icon(12345, "non_existent_icon_123.ico") is False

    sent_msgs = []

    class FakeFn:
        def __init__(self, ret):
            self.ret = ret
            self.argtypes = None
            self.restype = None

        def __call__(self, *args):
            if len(args) == 4:
                sent_msgs.append(args)
            return self.ret

    class FakeUser32:
        def __init__(self):
            self.LoadImageW = FakeFn(999)
            self.SendMessageW = FakeFn(0)

        def GetSystemMetrics(self, idx):
            return 32 if idx in (11, 12) else 16

    import ctypes
    monkeypatch.setattr(ctypes.windll, "user32", FakeUser32(), raising=False)
    assert win32.set_window_icon(12345, str(icon_path)) is True
    assert len(sent_msgs) == 2

    html = Path("ui/obsidian_glass.html").read_text(encoding="utf-8")
    assert 'viewBox="0 0 256 256"' in html
    assert "#fff2b2" in html


def test_auto_fishing_pro_exe_naming_and_desktop_shortcut_wiring():
    import build_exe
    import tools.update_desktop_shortcut as uds
    import ui.window_win32 as win32

    cmd = build_exe.get_pyinstaller_command(os.path.abspath("."))
    name_idx = cmd.index("--name")
    assert cmd[name_idx + 1] == "Auto Fishing Pro"

    assert "Auto Fishing Pro.exe" in Path("Start_Bot.bat").read_text(encoding="utf-8")
    assert "dist\\Auto Fishing Pro\\*" in Path(".github/workflows/auto-release.yml").read_text(encoding="utf-8")
    assert uds._DEFAULT_EXE.endswith(os.path.join("dist", "Auto Fishing Pro", "Auto Fishing Pro.exe"))
    assert win32.ensure_desktop_shortcut("non_existent_app_123.exe") is False
