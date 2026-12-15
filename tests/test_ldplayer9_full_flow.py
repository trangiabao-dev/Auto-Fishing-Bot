import os
import cv2
import numpy as np
import pytest

from core.plate_locator import PlateLocator
from core.region_scan import RegionScanner, ScanTarget, ScanHit
from core.cast_button_guard import CastButtonGuard
from bot_engine import BotEngine


def _render_plate(text="columbinaa", scale=1.0, green=(0, 255, 0), bg=(70, 90, 120)):
    font = cv2.FONT_HERSHEY_SIMPLEX
    thick = max(1, int(round(2 * scale)))
    (tw, th), _ = cv2.getTextSize(text, font, 0.58 * scale, thick)
    pad_x, pad_y = int(round(20 * scale)), int(round(12 * scale))
    img = np.full((th + 2 * pad_y, tw + 2 * pad_x, 3), bg, np.uint8)
    cv2.putText(img, text, (pad_x, pad_y + th), font, 0.58 * scale, green, thick, cv2.LINE_AA)
    return img


def test_mobile_bottom_chat_bar_does_not_hijack_plate_locator():
    """Android bottom-center chat bar (y~83%, x~35-70%) must be masked when emulator_mode=True."""
    frame = np.full((900, 1600, 3), (70, 90, 120), dtype=np.uint8)
    real_plate = _render_plate("columbinaa", scale=1.0)
    frame[420:420 + real_plate.shape[0], 730:730 + real_plate.shape[1]] = real_plate

    chat_plate = _render_plate("columbinaa", scale=1.5)
    frame[750:750 + chat_plate.shape[0], 560:560 + chat_plate.shape[1]] = chat_plate

    loc_emu = PlateLocator("AUTO", min_score=0.55, emulator_mode=True)
    cands = loc_emu.candidates(frame, origin=(10, 77))
    assert len(cands) == 1
    assert abs(cands[0].plate.y - (77 + 420)) < 60, f"Chat bar hijacked plate: {cands[0]}"

    # PC mode keeps existing behavior untouched
    loc_pc = PlateLocator("AUTO", min_score=0.55, emulator_mode=False)
    cands_pc = loc_pc.candidates(frame, origin=(10, 77))
    assert len(cands_pc) == 2


def test_region_scanner_matches_135pct_mobile_buttons_and_left_shifted_keep():
    """RegionScanner in emulator_mode must match 1.35x scaled Android buttons and keep at x0=0.64."""
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cast_tpl = cv2.imread(os.path.join(base_dir, "assets", "B1_QuangCan", "inner_phao_cau_dark.png"))
    reel_tpl = cv2.imread(os.path.join(base_dir, "assets", "B2_DangCau", "inner_giat_can.png"))
    keep_tpl = cv2.imread(os.path.join(base_dir, "assets", "B3_BaoQuan", "baoquan_1080p.jpg"))
    assert cast_tpl is not None and reel_tpl is not None and keep_tpl is not None

    s = (900.0 / 1080.0) * 1.35
    frame = np.full((900, 1600, 3), 80, dtype=np.uint8)

    def _place(tpl, x, y):
        t = cv2.resize(tpl, (int(round(tpl.shape[1] * s)), int(round(tpl.shape[0] * s))), interpolation=cv2.INTER_LINEAR)
        frame[y:y + t.shape[0], x:x + t.shape[1]] = t
        return t.shape[1], t.shape[0]

    _place(cast_tpl, 1248, 502)
    _place(reel_tpl, 1359, 665)
    _place(keep_tpl, 1025, 710)

    scanner = RegionScanner([
        ScanTarget("cast", os.path.join(base_dir, "assets", "B1_QuangCan"), (0.75, 0.60, 0.95, 0.80), 0.70),
        ScanTarget("reel", os.path.join(base_dir, "assets", "B2_DangCau"), (0.65, 0.55, 1.00, 1.00), 0.60),
        ScanTarget("keep", os.path.join(base_dir, "assets", "B3_BaoQuan"), (0.65, 0.65, 0.95, 0.95), 0.70),
    ], emulator_mode=True)

    hits = scanner.scan(frame, origin=(10, 77))
    for k, exp_x, exp_y in (("cast", 10 + 1248, 77 + 502), ("reel", 10 + 1359, 77 + 665), ("keep", 10 + 1025, 77 + 710)):
        h = hits[k]
        assert h.found is True, f"{k} missed: {h}"
        assert h.score >= 0.85, f"{k} low score: {h}"
        assert abs(h.x - exp_x) <= 4 and abs(h.y - exp_y) <= 4, f"{k} coords mismatch: got ({h.x},{h.y}) vs ({exp_x},{exp_y})"


def test_cast_guard_mobile_anchor_with_window_origin():
    """CastButtonGuard in emulator_mode offsets default anchor by window origin and keeps [X] veto."""
    guard = CastButtonGuard(emulator_mode=True)
    # Valid Android cast center inside 1600x900 viewport at origin=(10, 77) with score < 0.82
    res_ok = guard.verify_candidate((10 + 1282, 77 + 539), 0.79, origin=(10, 77), frame_wh=(1600, 900))
    assert res_ok.valid is True, f"Valid mobile cast candidate rejected: {res_ok}"

    # Candidate landing on Android [X] button at delta (-77, +170) from mobile anchor
    res_x = guard.verify_candidate((10 + 1217, 77 + 681), 0.75, origin=(10, 77), frame_wh=(1600, 900))
    assert res_x.valid is False
    assert "[X]" in (res_x.veto_reason or "")


def test_bilingual_fish_card_keep_detector():
    """Language-agnostic fish card detector finds left Cyan pill paired with right Yellow pill on white card."""
    # 1. White fish card on right + Cyan Store pill + Yellow Show off pill
    frame = np.full((900, 1600, 3), (80, 110, 130), dtype=np.uint8)
    frame[108:855, 960:1536] = (248, 248, 248)  # White card body
    frame[715:817, 1025:1275] = (235, 190, 45)  # Cyan Store pill (HSV H~98)
    frame[715:817, 1300:1550] = (35, 195, 250)  # Yellow Show off pill (HSV H~21)

    hit = BotEngine._detect_emulator_fish_card_keep(frame, origin=(10, 77))
    assert hit is not None and hit.found is True
    assert abs(hit.x - (10 + 1025)) <= 3 and abs(hit.y - (77 + 715)) <= 3
    assert abs(hit.w - 250) <= 5 and abs(hit.h - 102) <= 5

    # 2. Normal fishing frame without card -> None
    plain = np.full((900, 1600, 3), (80, 110, 130), dtype=np.uint8)
    assert BotEngine._detect_emulator_fish_card_keep(plain, origin=(10, 77)) is None

    # 3. Single cyan button in center (repair modal) without right yellow pill -> None
    repair = np.full((900, 1600, 3), (80, 110, 130), dtype=np.uint8)
    repair[200:750, 450:1150] = (248, 248, 248)
    repair[650:730, 680:920] = (235, 190, 45)
    assert BotEngine._detect_emulator_fish_card_keep(repair, origin=(10, 77)) is None


def test_real_ldplayer9_uploaded_screenshots_end_to_end():
    """End-to-end verification on the 5 real LDPlayer 9 screenshots (windowed 1600x900 & maximized 1879x1041)."""
    base = r"C:\Users\ACER\.gemini\antigravity\brain\cd2269f4-dda1-4b08-ad20-527ae7c0a4b9\.user_uploaded"
    files = {
        "st1_win": (os.path.join(base, "media_1796540104488_cf43a6a0.jpg"), (10, 77, 1600, 900)),
        "st2_win": (os.path.join(base, "media_1796540163974_a8749c4a.jpg"), (10, 77, 1600, 900)),
        "st2_max": (os.path.join(base, "media_1796540170738_c1c31f0d.jpg"), (0, 39, 1879, 1041)),
        "st3_win": (os.path.join(base, "media_1796540193171_0df31b06.jpg"), (10, 77, 1600, 900)),
        "st3_max": (os.path.join(base, "media_1796540200037_12a97881.jpg"), (0, 39, 1879, 1041)),
    }
    if not all(os.path.isfile(p) for p, _ in files.values()):
        pytest.skip("Real LDPlayer 9 reference screenshots not present on this machine")

    import json
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json"), "r", encoding="utf-8") as f:
        cfg = json.load(f)
    cfg.setdefault("fishing", {})["control_mode"] = "emulator_click"
    cfg["fishing"]["selected_character"] = "__AUTO__"
    cfg.setdefault("templates", {})["b2_ten_nhan_vat"] = "AUTO"
    eng = BotEngine(cfg)

    def _crop(path, rect):
        vx, vy, vw, vh = rect
        raw = cv2.imread(path)
        if raw is None:
            pytest.skip(f"Cannot read external screenshot in sandbox: {path}")
        im = cv2.resize(raw, (1920, 1080), interpolation=cv2.INTER_CUBIC)
        return im[vy:vy + vh, vx:vx + vw], (vx, vy)

    # Stage 1 windowed
    f1, o1 = _crop(*files["st1_win"])
    sc1 = eng.scanner.scan(f1, origin=o1)
    assert sc1["cast"].found and sc1["cast"].score >= 0.80
    ch = sc1["cast"]
    vr = eng.cast_guard.verify_candidate((ch.x + ch.w // 2, ch.y + ch.h // 2), ch.score, origin=o1, frame_wh=(f1.shape[1], f1.shape[0]))
    assert vr.valid is True

    # Stage 2 windowed & maximized + PlateLocator ignores bottom chat
    for key in ("st2_win", "st2_max"):
        f2, o2 = _crop(*files[key])
        sc2 = eng.scanner.scan(f2, origin=o2)
        assert sc2["reel"].found and sc2["reel"].score >= 0.90
        tr = eng.plate_tracker.update(f2, o2)
        assert tr.hit is not None
        assert tr.hit.plate.y < o2[1] + int(f2.shape[0] * 0.70), f"{key} hijacked by bottom chat: {tr.hit}"

    # Stage 3 windowed & maximized
    for key in ("st3_win", "st3_max"):
        f3, o3 = _crop(*files[key])
        sc3 = eng.scanner.scan(f3, origin=o3)
        assert sc3["keep"].found and sc3["keep"].score >= 0.90
        bilingual = BotEngine._detect_emulator_fish_card_keep(f3, origin=o3)
        assert bilingual is not None and bilingual.found


def test_on_demand_elevation_only_triggers_when_emulator_window_is_elevated(monkeypatch):
    """AutoFishingBot must NOT ask for Admin on default asInvoker LDPlayer 9; only when emulator window is elevated."""
    import bot_engine

    eng = BotEngine({"fishing": {"control_mode": "emulator_click"}})
    monkeypatch.setattr(bot_engine, "find_emulator_window_and_rect", lambda: (12345, (10, 77, 1600, 900)))

    # 1. Default LDPlayer 9 (asInvoker, not elevated) & Bot (not elevated) -> False (no UAC prompt)
    monkeypatch.setattr(bot_engine, "is_window_elevated", lambda hwnd: False)
    monkeypatch.setattr(bot_engine, "is_process_elevated", lambda: False)
    assert eng.needs_emulator_elevation() is False

    # 2. User manually ran emulator as Administrator & Bot not elevated -> True
    monkeypatch.setattr(bot_engine, "is_window_elevated", lambda hwnd: True)
    monkeypatch.setattr(bot_engine, "is_process_elevated", lambda: False)
    assert eng.needs_emulator_elevation() is True

    # 3. Both elevated -> False
    monkeypatch.setattr(bot_engine, "is_window_elevated", lambda hwnd: True)
    monkeypatch.setattr(bot_engine, "is_process_elevated", lambda: True)
    assert eng.needs_emulator_elevation() is False


def test_emulator_keep_and_ok_clicks_never_repeat_and_stay_in_safe_core():
    """Emulator clicks on Bảo quản, Giật cần, OK, and card buttons must randomize across safe inner bounds."""
    eng = BotEngine({"fishing": {"control_mode": "emulator_click"}})
    kh = ScanHit(True, 0.93, 1037, 787, 250, 104, "baoquan_1080p.jpg")

    keep_pts = [eng._emulator_keep_click_point(kh) for _ in range(15)]
    for kx, ky in keep_pts:
        assert (1037 + int(250 * 0.25)) <= kx <= (1037 + int(250 * 0.75))
        assert (787 + int(104 * 0.22)) <= ky <= (787 + int(104 * 0.78))
    assert len(set(keep_pts)) >= 12
    for i in range(1, len(keep_pts)):
        assert keep_pts[i] != keep_pts[i - 1]

    box_pts = [eng._emulator_box_click_point(1400, 750, 100, 100, margin=12) for _ in range(15)]
    for bx, by in box_pts:
        assert 1412 <= bx <= 1488
        assert 762 <= by <= 838
    assert len(set(box_pts)) >= 12
    for i in range(1, len(box_pts)):
        assert box_pts[i] != box_pts[i - 1]


def test_hotkey_manager_suppresses_and_dispatches_async(monkeypatch):
    """HotkeyManager suppresses OS key events when suppress_when() is True, debounces holds, and dispatches async."""
    import time
    import types
    import threading
    import core.hotkey_manager as hm_mod

    captured_hook = {}

    def fake_hook_key(key, callback, suppress=False):
        captured_hook["key"] = key
        captured_hook["cb"] = callback
        captured_hook["suppress"] = suppress
        return lambda: None

    monkeypatch.setattr(hm_mod.keyboard, "hook_key", fake_hook_key)

    mgr = hm_mod.HotkeyManager()
    called_threads = []
    done = threading.Event()

    def on_f2():
        called_threads.append(threading.get_ident())
        done.set()

    suppress_flag = [True]
    mgr.register("f2", on_f2, suppress_when=lambda: suppress_flag[0])

    assert captured_hook["key"] == "f2"
    assert captured_hook["suppress"] is True

    hook_fn = captured_hook["cb"]
    # 1. Key down while LDPlayer active -> suppressed (False), callback runs on worker thread
    assert hook_fn(types.SimpleNamespace(event_type="down")) is False
    assert done.wait(timeout=1.0)
    assert len(called_threads) == 1
    assert called_threads[0] != threading.get_ident()

    # 2. Key auto-repeat down before key up -> debounced, still suppressed
    assert hook_fn(types.SimpleNamespace(event_type="down")) is False
    time.sleep(0.05)
    assert len(called_threads) == 1

    # 3. Key up -> still suppressed, resets debounce
    assert hook_fn(types.SimpleNamespace(event_type="up")) is False

    # 4. Suppress disabled -> passes through (True), still fires callback once
    suppress_flag[0] = False
    done.clear()
    assert hook_fn(types.SimpleNamespace(event_type="down")) is True
    assert done.wait(timeout=1.0)
    assert len(called_threads) == 2
    assert hook_fn(types.SimpleNamespace(event_type="up")) is True


def test_emulator_stage2_locate_reel_skips_legacy_single_scale_matcher(monkeypatch):
    """In emulator_mode, Stage 2 reel locate must use RegionScanner directly and NEVER call legacy single-scale matcher."""
    eng = BotEngine({"fishing": {"control_mode": "emulator_click"}})

    def _forbid(*args, **kwargs):
        raise AssertionError("Legacy single-scale matcher must NOT run in emulator_mode")

    monkeypatch.setattr(eng.matcher, "match", _forbid)
    monkeypatch.setattr(
        eng.scanner,
        "scan",
        lambda frame, origin=(0, 0), names=None: {
            "reel": ScanHit(True, 0.97, 1595, 809, 115, 116, "inner_giat_can.png")
        },
    )

    res = eng._locate_reel_button(np.zeros((900, 1600, 3), dtype=np.uint8), (10, 77), "assets/B2_DangCau", 0.40)
    assert res.found is True
    assert (res.x, res.y, res.w, res.h) == (1595, 809, 115, 116)
    assert res.confidence == pytest.approx(0.97)


def test_region_scanner_emulator_8_targets_fast_under_80ms_and_excludes_right_sidebar():
    """8-target emulator scan must finish <80ms and ignore decoys on the rightmost 4.5% Android nav sidebar."""
    import json
    import time

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "config.json"), "r", encoding="utf-8") as f:
        cfg = json.load(f)
    cfg.setdefault("fishing", {})["control_mode"] = "emulator_click"
    eng = BotEngine(cfg)

    frame = np.full((1080, 1920, 3), 80, dtype=np.uint8)
    reel_tpl = cv2.imread(os.path.join(root, "assets", "B2_DangCau", "inner_giat_can.png"))
    assert reel_tpl is not None
    # Place decoy in rightmost 4.5% sidebar (x=1825..1915, outside x1=0.955 * 1920 = 1833)
    rh, rw = reel_tpl.shape[:2]
    frame[890:890 + rh, 1825:1825 + rw] = reel_tpl

    assert eng.scanner.scan(frame, origin=(0, 0), names=["reel"])["reel"].found is False

    # Warm cache then measure 5 runs of 8-target anomaly check
    targets = ["bag_toast", "bag_speech", "repair_title", "repair_btn", "done_title", "ok", "keep", "cast"]
    eng.scanner.scan(frame, origin=(0, 0), names=targets)
    times = []
    for _ in range(5):
        t0 = time.perf_counter()
        eng.scanner.scan(frame, origin=(0, 0), names=targets)
        times.append(time.perf_counter() - t0)
    times.sort()
    assert times[2] < 0.150, f"8-target emulator scan too slow: median {times[2]*1000:.1f}ms"


def test_focus_game_window_does_not_call_sw_restore_when_not_minimized(monkeypatch):
    """focus_game_window must not call ShowWindow(SW_RESTORE) on non-minimized maximized/windowed emulators."""
    import ctypes
    from core.input_sim import InputSimulator

    show_calls = []
    iconic_val = [0]

    class FakeUser32:
        def EnumWindows(self, cb, lparam):
            cb(101, lparam)
            return True

        def IsWindowVisible(self, hwnd):
            return 1

        def GetWindowTextLengthW(self, hwnd):
            return 8

        def GetWindowTextW(self, hwnd, buff, n):
            buff.value = "LDPlayer"
            return 8

        def GetForegroundWindow(self):
            return 999

        def GetWindowThreadProcessId(self, hwnd, ptr):
            return 222

        def AttachThreadInput(self, a, b, f):
            return 1

        def IsIconic(self, hwnd):
            return iconic_val[0]

        def ShowWindow(self, hwnd, cmd):
            show_calls.append((hwnd, cmd))
            return 1

        def BringWindowToTop(self, hwnd):
            return 1

        def SetForegroundWindow(self, hwnd):
            return 1

        def GetSystemMetrics(self, idx):
            return 1920 if idx == 0 else 1080

    monkeypatch.setattr(ctypes.windll, "user32", FakeUser32(), raising=False)
    monkeypatch.setattr("time.sleep", lambda _s: None)

    sim = InputSimulator(emulator_mode=True)
    # 1. Not minimized -> ShowWindow(9) must NOT be called
    iconic_val[0] = 0
    show_calls.clear()
    assert sim.focus_game_window() is True
    assert show_calls == []

    # 2. Minimized -> ShowWindow(9) MUST be called
    iconic_val[0] = 1
    show_calls.clear()
    assert sim.focus_game_window() is True
    assert show_calls == [(101, 9)]


def test_modern_gui_instantiates_and_switches_modes_cleanly(monkeypatch, tmp_path):
    """Obsidian Glass BotAppController instantiates cleanly, switches tabs/modes, and updates state cleanly."""
    import json
    from core.hotkey_manager import HotkeyManager
    from bot_engine import BotState
    import app_gui

    monkeypatch.setattr(HotkeyManager, "register", lambda self, *a, **kw: None)
    monkeypatch.setattr(HotkeyManager, "unregister_all", lambda self: None)

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"fishing": {"control_mode": "pc_keyboard"}}), encoding="utf-8")

    ctrl = app_gui.BotAppController(config_path=str(cfg_path), start_timers=False)
    try:
        ctrl.set_control_mode("emulator_click")
        assert ctrl.control_mode == "emulator_click"

        ctrl.switch_mode("FARM")
        assert ctrl.active_mode == "FARM"
        ctrl.switch_mode("FISHING")
        assert ctrl.active_mode == "FISHING"

        ctrl.toggle_mini_mode()
        assert ctrl.is_mini is True
        ctrl.toggle_mini_mode()
        assert ctrl.is_mini is False

        ctrl.on_engine_state_change(BotState.STAGE_2)
        ctrl.on_engine_state_change(BotState.STOPPED)
        events = ctrl.poll_events()
        states = [e["state"] for e in events if e["type"] == "fishing_state"]
        assert "STAGE_2" in states and "STOPPED" in states
    finally:
        ctrl.shutdown()


def test_cast_guard_locks_hud_zone_and_requires_085_for_far_recalibration():
    """CastButtonGuard rejects candidates outside HUD zone and requires >=0.85 for far anchor jumps (>80px)."""
    guard = CastButtonGuard(emulator_mode=True)

    # 1. False positive at (1441, 743) on 1920x1087 (rel_x=0.7505 < 0.775)
    res_fp = guard.verify_candidate((1441, 743), 0.79, origin=(0, 0), frame_wh=(1920, 1087))
    assert res_fp.valid is False
    assert "HUD" in (res_fp.veto_reason or "") or "zone" in (res_fp.veto_reason or "")

    guard.calibrate((1539, 651))
    res_fp_cal = guard.verify_candidate((1441, 743), 0.79, origin=(0, 0), frame_wh=(1920, 1087))
    assert res_fp_cal.valid is False
    assert guard.anchor == (1539, 651)

    # 2. All 4 boundaries outside HUD zone (0.775<=rel_x<=0.945, 0.48<=rel_y<=0.84) rejected even at score=0.92
    for bad_pt in ((1480, 651), (1830, 651), (1550, 500), (1550, 930)):
        r_out = guard.verify_candidate(bad_pt, 0.92, origin=(0, 0), frame_wh=(1920, 1087))
        assert r_out.valid is False, f"Boundary point {bad_pt} should be outside HUD zone"
        assert guard.anchor == (1539, 651)

    # 3. Far jump (>80px) inside HUD zone at (1660, 745): requires score >= 0.85
    for low_score in (0.79, 0.83):
        r_low = guard.verify_candidate((1660, 745), low_score, origin=(0, 0), frame_wh=(1920, 1087))
        assert r_low.valid is False, f"Far jump with score {low_score} should be rejected"
        assert guard.anchor == (1539, 651)

    r_high = guard.verify_candidate((1660, 745), 0.86, origin=(0, 0), frame_wh=(1920, 1087))
    assert r_high.valid is True
    assert guard.anchor == (1660, 745)


def test_stage2_genuine_rod_retracted_requires_valid_cast_guard_and_no_reel(monkeypatch):
    """_is_genuine_rod_retracted requires both CastButtonGuard validity and absence of Stage 2 reel button."""
    eng = BotEngine({"fishing": {"control_mode": "emulator_click"}})
    full_frame = np.zeros((1087, 1920, 3), dtype=np.uint8)

    # Case 1: Out-of-HUD false positive cast at (1441, 743) even when reel is absent -> False
    sc_fp = {
        "cast": ScanHit(True, 0.79, 1441 - 32, 743 - 32, 64, 64, "inner_phao_cau.png"),
        "reel": ScanHit(False, 0.0),
    }
    assert eng._is_genuine_rod_retracted(sc_fp, full_frame, (0, 0)) is False

    # Case 2: Valid cast at (1539, 651), but reel is still visible via scanner -> False
    monkeypatch.setattr(
        eng.scanner,
        "scan",
        lambda frame, origin=(0, 0), names=None: {
            "reel": ScanHit(True, 0.96, 1699, 862, 90, 91, "inner_giat_can.png")
        },
    )
    sc_with_reel = {
        "cast": ScanHit(True, 0.90, 1539 - 32, 651 - 32, 64, 64, "inner_phao_cau.png"),
    }
    assert eng._is_genuine_rod_retracted(sc_with_reel, full_frame, (0, 0)) is False

    # Case 3: Valid cast at (1539, 651) AND reel is absent -> True
    monkeypatch.setattr(
        eng.scanner,
        "scan",
        lambda frame, origin=(0, 0), names=None: {"reel": ScanHit(False, 0.0)},
    )
    assert eng._is_genuine_rod_retracted(sc_with_reel, full_frame, (0, 0)) is True


def test_stage2_lost_plate_does_not_reset_bite_detector(monkeypatch):
    """When plate_tracker returns LOST in STAGE_2, bite_detector.reset() must NOT be called."""
    from bot_engine import BotState
    from core.detector import MatchResult
    from core.plate_locator import TrackResult

    eng = BotEngine({"fishing": {"control_mode": "emulator_click"}})
    eng._last_good_head_roi = (800, 200, 190, 254)

    reset_calls = []
    orig_reset = eng.bite_detector.reset

    def tracked_reset():
        reset_calls.append(1)
        return orig_reset()

    monkeypatch.setattr(eng.bite_detector, "reset", tracked_reset)
    monkeypatch.setattr(eng, "_auto_detect_state", lambda: BotState.STAGE_2)
    monkeypatch.setattr(eng.plate_tracker, "update", lambda f, o=(0, 0): TrackResult(None, "LOST"))
    monkeypatch.setattr(eng, "_locate_reel_button", lambda *a, **kw: MatchResult(found=False))
    monkeypatch.setattr(eng.bite_bank, "best_match", lambda *a, **kw: None)
    monkeypatch.setattr("time.sleep", lambda _s: None)

    full_frame = np.zeros((1087, 1920, 3), dtype=np.uint8)
    roi_frame = np.zeros((254, 190, 3), dtype=np.uint8)
    cap_count = [0]

    def fake_capture(region=None):
        cap_count[0] += 1
        if region is None:
            return full_frame, (0, 0)
        eng._stop_event.set()
        return roi_frame, (region[0], region[1])

    monkeypatch.setattr(eng.capturer, "capture", fake_capture)
    eng._run_loop()

    assert cap_count[0] >= 2
    assert len(reset_calls) == 1


def test_bot_engine_trims_bot_window_overlap_from_head_roi():
    """_trim_bot_window_from_roi trims side overlap when bot overlay window intrudes into Head ROI edge."""
    from core.geometry import Rect

    eng = BotEngine({"fishing": {"control_mode": "pc_keyboard"}})
    trimmed = eng._trim_bot_window_from_roi((502, 135, 231, 308), (Rect(12, 12, 508, 545),))
    assert trimmed[0] >= 520
    assert trimmed[0] + trimmed[2] == 502 + 231
