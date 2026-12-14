from unittest.mock import MagicMock

import pytest

from core.geometry import Rect


def test_fishing_avoid_rects_cover_all_hud_zones_and_head_roi():
    from core.desktop_pet_avoid import build_fishing_avoid_rects

    head_roi = (820, 210, 240, 320)
    rects = build_fishing_avoid_rects(
        frame_wh=(1920, 1080),
        origin=(0, 0),
        head_roi=head_roi,
        state_name="STAGE_2",
    )
    # Must contain all 5 HUD clusters + padded head_roi
    assert len(rects) >= 6

    # Top-left profile/quests, top-right shop/events, mid-right bag/phone, bottom-right cast/reel/jump, bottom-center hotbar
    expected_hud_points = [
        (120, 120),   # top-left
        (1650, 140),  # top-right
        (1850, 520),  # mid-right bag/phone
        (1700, 860),  # bottom-right cast/reel
        (960, 1010),  # bottom-center hotbar
        (940, 350),   # inside head_roi
    ]
    for px, py in expected_hud_points:
        assert any(r.contains((px, py)) for r in rects), f"Point ({px}, {py}) not protected by avoid_rects"

    farm_rects = build_fishing_avoid_rects((1920, 1080), (0, 0), None, state_name="FARM")
    assert any(r.contains((960, 540)) for r in farm_rects), "FARM harvest cards ('nut thu hoach.jpg') must be protected"


def test_pet_avoids_fishing_zones_and_escapes_quickly_when_dropped_inside():
    from core.desktop_pet_avoid import PetPhysicsState, step_pet_physics

    avoid = [Rect(800, 200, 300, 360)]
    screen = Rect(0, 0, 1920, 1080)

    # 1. Free mode: pet starts inside avoid zone after user drops it -> escapes fast outside avoid zone
    st = PetPhysicsState(x=950.0, y=380.0, tx=950.0, ty=380.0, mode="free")
    escaped = False
    for _ in range(40):
        st = step_pet_physics(st, dt=0.033, screen_rect=screen, pet_size=120, avoid_rects=avoid)
        if not any(r.intersect(Rect(int(st.x - 60), int(st.y - 60), 120, 120)) for r in avoid):
            escaped = True
            break
    assert escaped is True

    # 2. Idle mode: pet stays stationary when outside avoid zones, but still escapes if dropped inside
    st_idle_safe = PetPhysicsState(x=300.0, y=300.0, tx=600.0, ty=600.0, mode="idle")
    st_idle_next = step_pet_physics(st_idle_safe, dt=0.1, screen_rect=screen, pet_size=120, avoid_rects=avoid)
    assert (st_idle_next.x, st_idle_next.y) == (300.0, 300.0)

    st_idle_inside = PetPhysicsState(x=950.0, y=380.0, tx=950.0, ty=380.0, mode="idle")
    st_idle_esc = step_pet_physics(st_idle_inside, dt=0.05, screen_rect=screen, pet_size=120, avoid_rects=avoid)
    assert (st_idle_esc.x, st_idle_esc.y) != (950.0, 380.0)
    assert st_idle_esc.is_escaping is True

    # 3. Region mode: pet stays strictly inside user-drawn flight_region
    region = Rect(200, 200, 400, 300)
    st_reg = PetPhysicsState(x=100.0, y=100.0, tx=550.0, ty=450.0, mode="region", flight_region=region)
    for _ in range(15):
        st_reg = step_pet_physics(st_reg, dt=0.033, screen_rect=screen, pet_size=100, avoid_rects=[])
    assert region.x <= st_reg.x <= region.right
    assert region.y <= st_reg.y <= region.bottom


def test_pet_overlap_check_protects_bot_head_roi():
    from core.desktop_pet_avoid import is_pet_overlapping_head_roi

    head_roi = (820, 210, 240, 320)
    assert is_pet_overlapping_head_roi(Rect(880, 280, 120, 120), head_roi) is True
    assert is_pet_overlapping_head_roi(Rect(100, 100, 120, 120), head_roi) is False
    assert is_pet_overlapping_head_roi(Rect(880, 280, 120, 120), None) is False


def test_startup_command_and_registry_toggle(monkeypatch):
    from core import startup_win32

    cmd_frozen = startup_win32.build_startup_command(
        executable=r"D:\App\Auto Fishing Pro.exe",
        script_path=r"D:\App\app_gui.py",
        is_frozen=True,
    )
    assert cmd_frozen == '"D:\\App\\Auto Fishing Pro.exe" --tray'

    cmd_dev = startup_win32.build_startup_command(
        executable=r"C:\Python313\python.exe",
        script_path=r"D:\Repo\app_gui.py",
        is_frozen=False,
    )
    assert '--tray' in cmd_dev and 'app_gui.py' in cmd_dev

    fake_store = {}

    class _FakeKey:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setattr(startup_win32.winreg, "OpenKey", lambda *a, **kw: _FakeKey())
    monkeypatch.setattr(startup_win32.winreg, "CreateKey", lambda *a, **kw: _FakeKey())
    monkeypatch.setattr(
        startup_win32.winreg,
        "SetValueEx",
        lambda _k, name, _r, _t, val: fake_store.__setitem__(name, val),
    )
    monkeypatch.setattr(
        startup_win32.winreg,
        "QueryValueEx",
        lambda _k, name: (fake_store[name], 1) if name in fake_store else (_ for _ in ()).throw(FileNotFoundError()),
    )
    monkeypatch.setattr(
        startup_win32.winreg,
        "DeleteValue",
        lambda _k, name: fake_store.pop(name, None),
    )

    assert startup_win32.is_windows_startup_enabled() is False


def test_controller_tray_close_behavior_and_pet_avoid_rects(tmp_path):
    import json
    from app_gui import BotAppController
    from bot_engine import BotState

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"ui": {"desktop_pet_enabled": True, "desktop_pet_scale": 1.2}}), encoding="utf-8")

    ctrl = BotAppController(config_path=str(cfg_path), start_timers=False)
    events = []
    try:
        ctrl.bind_window_callbacks(
            on_hide=lambda: events.append("hide"),
            on_show=lambda: events.append("show"),
            on_close=lambda: events.append("close"),
        )
        assert ctrl.desktop_pet_enabled is True
        assert ctrl.get_pet_avoid_rects() == []

        # Clicking [X] while desktop pet is active hides to tray instead of exiting
        ctrl.close_window()
        assert ctrl.is_in_tray is True
        assert events == ["hide"]

        ctrl.restore_from_tray()
        assert ctrl.is_in_tray is False
        assert events == ["hide", "show"]

        # During STAGE_2, avoid rects include HUD + Head ROI
        ctrl.engine.state = BotState.STAGE_2
        ctrl.engine.current_head_roi = (820, 210, 240, 320)
        rects = ctrl.get_pet_avoid_rects()
        assert len(rects) >= 6

        # Force exit destroys the app
        ctrl.exit_completely()
        assert events == ["hide", "show", "close"]
    finally:
        ctrl.shutdown()


def test_gdi_pet_renderer_produces_transparent_per_pixel_alpha_bitmap():
    import clr

    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    from core.desktop_pet_renderer import render_pet_bitmap, resolve_pet_palette

    body, accent, glow = resolve_pet_palette("hoa_tinh_linh", "element_hydro", mascot_tint=False)
    assert body != (82, 204, 255)  # keeps Pyro origin palette when mascot_tint is False

    bmp = render_pet_bitmap(
        size_px=160,
        mascot_id="hoa_tinh_linh",
        theme="element_pyro",
        mascot_tint=False,
        t_sec=1.2,
        yaw=1,
        happy=0.8,
        is_escaping=False,
        is_idle_sleepy=False,
        blink=False,
    )
    try:
        assert bmp.Width == 160 and bmp.Height == 160
        assert bmp.GetPixel(2, 2).A == 0  # transparent corner -> click-through
        assert bmp.GetPixel(80, 86).A > 200  # opaque mascot body center
    finally:
        bmp.Dispose()


def test_single_source_canvas_bridge_handoff_and_no_duplicate_ui_scripts(tmp_path):
    import base64
    import json
    import os
    from app_gui import BotAppController

    # 1. Verify no duplicate initDesktopPetControls and proper CSS hide rule
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    html = open(os.path.join(root, "ui", "obsidian_glass.html"), encoding="utf-8").read()
    assert html.count("function initDesktopPetControls()") == 1
    assert '[data-desktop-pet="on"] #mascot-canvas' in html

    # 2. Verify controller PNG frame bridge & seamless handoff anchor
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"ui": {"desktop_pet_enabled": False}}), encoding="utf-8")
    ctrl = BotAppController(config_path=str(cfg_path), start_timers=False)
    received = []
    try:
        ctrl._on_main_rect = lambda: (100, 120, 430, 525)
        ctrl._on_pet_png_frame = (
            lambda raw, sz, center_x=None, center_y=None, force_pos=False: received.append(
                (raw, sz, center_x, center_y, force_pos)
            )
        )
        ctrl._on_pet_happy = lambda: 0.75

        ctrl.set_desktop_pet(
            enabled=True,
            scale=1.2,
            mode="free",
            anchor={"local_x": 200, "local_y": 250, "yaw": 1, "dpr": 1.0},
        )
        assert ctrl._pet_phys.x == 300.0
        assert ctrl._pet_phys.y == 370.0
        assert ctrl._pet_phys.tx > 530.0  # targets outside main window right edge
        assert ctrl._js_pet_frame_ready is False

        # Live scale slider updates RAM only without disk write
        live = ctrl.set_desktop_pet_live_scale(1.6)
        assert live["ok"] is True and live["desktop_pet_scale"] == 1.6

        # Action trigger increments action_seq
        act = ctrl.trigger_desktop_pet_action("celebrate")
        assert act["ok"] is True and act["action_seq"] == 1

        snap = ctrl.get_desktop_pet_render_state()
        assert snap["scale"] == 1.6
        assert snap["happy"] == 0.75
        assert snap["action_seq"] == 1
        assert snap["action_type"] == "celebrate"
        assert "sub_x" in snap and "sub_y" in snap

        fake_png = b"\x89PNG\r\n\x1a\nfake"
        b64 = "data:image/png;base64," + base64.b64encode(fake_png).decode("ascii")
        res = ctrl.push_desktop_pet_frame(b64, 320)
        assert res["ok"] is True
        assert ctrl._js_pet_frame_ready is True
        assert len(received) == 1
        assert received[0] == (fake_png, 320, 300.0, 370.0, True)

        # Subsequent frames have force_pos=False so they only update bitmap on bucket match
        res2 = ctrl.push_desktop_pet_frame(b64, 320)
        assert res2["ok"] is True
        assert len(received) == 2
        assert received[1] == (fake_png, 320, 300.0, 370.0, False)

        ctrl.set_desktop_pet(enabled=False)
        assert ctrl._js_pet_frame_ready is False
    finally:
        ctrl.shutdown()



    assert startup_win32.set_windows_startup(True) is True
    assert startup_win32.is_windows_startup_enabled() is True
    assert "--tray" in fake_store[startup_win32.STARTUP_VALUE_NAME]
    assert startup_win32.set_windows_startup(False) is True
    assert startup_win32.is_windows_startup_enabled() is False


def test_controller_tray_close_behavior_and_pet_avoid_rects(tmp_path):
    import json
    from app_gui import BotAppController
    from bot_engine import BotState

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"ui": {"desktop_pet_enabled": True, "desktop_pet_scale": 1.2}}), encoding="utf-8")

    ctrl = BotAppController(config_path=str(cfg_path), start_timers=False)
    events = []
    try:
        ctrl.bind_window_callbacks(
            on_hide=lambda: events.append("hide"),
            on_show=lambda: events.append("show"),
            on_close=lambda: events.append("close"),
        )
        assert ctrl.desktop_pet_enabled is True
        assert ctrl.get_pet_avoid_rects() == []

        # Clicking [X] while desktop pet is active hides to tray instead of exiting
        ctrl.close_window()
        assert ctrl.is_in_tray is True
        assert events == ["hide"]

        ctrl.restore_from_tray()
        assert ctrl.is_in_tray is False
        assert events == ["hide", "show"]

        # During STAGE_2, avoid rects include HUD + Head ROI
        ctrl.engine.state = BotState.STAGE_2
        ctrl.engine.current_head_roi = (820, 210, 240, 320)
        rects = ctrl.get_pet_avoid_rects()
        assert len(rects) >= 6

        # Force exit destroys the app
        ctrl.exit_completely()
        assert events == ["hide", "show", "close"]
    finally:
        ctrl.shutdown()


def test_gdi_pet_renderer_produces_transparent_per_pixel_alpha_bitmap():
    import clr

    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    from core.desktop_pet_renderer import render_pet_bitmap, resolve_pet_palette

    body, accent, glow = resolve_pet_palette("hoa_tinh_linh", "element_hydro", mascot_tint=False)
    assert body != (82, 204, 255)  # keeps Pyro origin palette when mascot_tint is False

    bmp = render_pet_bitmap(
        size_px=160,
        mascot_id="hoa_tinh_linh",
        theme="element_pyro",
        mascot_tint=False,
        t_sec=1.2,
        yaw=1,
        happy=0.8,
        is_escaping=False,
        is_idle_sleepy=False,
        blink=False,
    )
    try:
        assert bmp.Width == 160 and bmp.Height == 160
        assert bmp.GetPixel(2, 2).A == 0  # transparent corner -> click-through
        assert bmp.GetPixel(80, 86).A > 200  # opaque mascot body center
    finally:
        bmp.Dispose()


def test_single_source_canvas_bridge_handoff_and_no_duplicate_ui_scripts(tmp_path):
    import base64
    import json
    import os
    from app_gui import BotAppController

    # 1. Verify no duplicate initDesktopPetControls and proper CSS hide rule
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    html = open(os.path.join(root, "ui", "obsidian_glass.html"), encoding="utf-8").read()
    assert html.count("function initDesktopPetControls()") == 1
    assert '[data-desktop-pet="on"] #mascot-canvas' in html

    # 2. Verify controller PNG frame bridge & seamless handoff anchor
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"ui": {"desktop_pet_enabled": False}}), encoding="utf-8")
    ctrl = BotAppController(config_path=str(cfg_path), start_timers=False)
    received = []
    try:
        ctrl._on_main_rect = lambda: (100, 120, 430, 525)
        ctrl._on_pet_png_frame = (
            lambda raw, sz, center_x=None, center_y=None, force_pos=False: received.append(
                (raw, sz, center_x, center_y, force_pos)
            )
        )
        ctrl._on_pet_happy = lambda: 0.75

        ctrl.set_desktop_pet(
            enabled=True,
            scale=1.2,
            mode="free",
            anchor={"local_x": 200, "local_y": 250, "yaw": 1, "dpr": 1.0},
        )
        assert ctrl._pet_phys.x == 300.0
        assert ctrl._pet_phys.y == 370.0
        assert ctrl._pet_phys.tx > 530.0  # targets outside main window right edge
        assert ctrl._js_pet_frame_ready is False

        # Live scale slider updates RAM only without disk write
        live = ctrl.set_desktop_pet_live_scale(1.6)
        assert live["ok"] is True and live["desktop_pet_scale"] == 1.6

        # Action trigger increments action_seq
        act = ctrl.trigger_desktop_pet_action("celebrate")
        assert act["ok"] is True and act["action_seq"] == 1

        snap = ctrl.get_desktop_pet_render_state()
        assert snap["scale"] == 1.6
        assert snap["happy"] == 0.75
        assert snap["action_seq"] == 1
        assert snap["action_type"] == "celebrate"
        assert "sub_x" in snap and "sub_y" in snap

        fake_png = b"\x89PNG\r\n\x1a\nfake"
        b64 = "data:image/png;base64," + base64.b64encode(fake_png).decode("ascii")
        res = ctrl.push_desktop_pet_frame(b64, 320)
        assert res["ok"] is True
        assert ctrl._js_pet_frame_ready is True
        assert len(received) == 1
        assert received[0] == (fake_png, 320, 300.0, 370.0, True)

        # Subsequent frames have force_pos=False so they only update bitmap on bucket match
        res2 = ctrl.push_desktop_pet_frame(b64, 320)
        assert res2["ok"] is True
        assert len(received) == 2
        assert received[1] == (fake_png, 320, 300.0, 370.0, False)

        ctrl.set_desktop_pet(enabled=False)
        assert ctrl._js_pet_frame_ready is False
    finally:
        ctrl.shutdown()



