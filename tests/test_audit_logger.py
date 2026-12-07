import json
import os
import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from core.hotkey_manager import HotkeyManager


def test_audit_logger_per_session_files_and_structured_format(tmp_path):
    from core.audit_logger import AuditLogger

    logs_dir = tmp_path / "logs"
    logger = AuditLogger(logs_dir=str(logs_dir), max_age_seconds=86400)
    try:
        fish_log_path = logger.start_session(
            "fishing",
            header_meta={"control_mode": "emulator_click", "selected_character": "__AUTO__"},
        )
        logger.set_context("fishing", state="STAGE_1", round_num=1)
        logger.log("fishing", "Đã thấy nút Quăng Cần", level="INFO", extra={"score": 0.91})
        logger.set_context("fishing", state="STAGE_2", round_num=1)
        logger.end_session("fishing", summary_meta={"caught": 3})

        farm_log_path = logger.start_session(
            "farm",
            header_meta={"auto_sell": True, "fruits": ["Hạt dẻ", "Xoài"]},
        )
        logger.set_context("farm", state="HARVESTING", round_num=2)
        logger.log("farm", "Đang thu quả Hạt dẻ", level="INFO")
        logger.end_session("farm", summary_meta={"harvested_count": 5})

        # Out-of-session UI event
        logger.log("fishing", "📸 Soi Mắt Bot", level="INFO")
        logger.flush(timeout=2.0)

        assert os.path.isfile(fish_log_path)
        assert os.path.isfile(farm_log_path)
        assert fish_log_path != farm_log_path
        assert os.path.basename(fish_log_path).startswith("fishing_")
        assert os.path.basename(farm_log_path).startswith("farm_")

        fish_txt = Path(fish_log_path).read_text(encoding="utf-8")
        assert "[SESSION START] FISHING" in fish_txt
        assert "control_mode=emulator_click" in fish_txt
        assert "STAGE_1" in fish_txt
        assert "score=0.91" in fish_txt
        assert "test_audit_logger.py:" in fish_txt
        assert "[SESSION END] FISHING" in fish_txt
        assert "caught=3" in fish_txt

        ui_logs = list(logs_dir.glob("ui_events_*.log"))
        assert len(ui_logs) == 1
        assert "Soi Mắt Bot" in ui_logs[0].read_text(encoding="utf-8")
    finally:
        logger.shutdown()


def test_audit_logger_snapshots_cooldown_and_exception_traceback(tmp_path):
    from core.audit_logger import AuditLogger

    logs_dir = tmp_path / "logs"
    logger = AuditLogger(logs_dir=str(logs_dir))
    try:
        log_path = logger.start_session("farm")
        big_frame = np.zeros((1080, 1920, 3), dtype=np.uint8)

        snap1 = logger.capture_snapshot("farm", big_frame, reason="step1_timeout", cooldown_s=10.0)
        snap2 = logger.capture_snapshot("farm", big_frame, reason="step1_timeout", cooldown_s=10.0)
        assert snap1 is not None
        assert snap2 is None, "Cooldown must prevent duplicate snapshots within 10s"

        try:
            raise ValueError("Simulated rare OCR crash")
        except ValueError as exc:
            logger.log_exception("farm", "Unhandled crash in test", exc, frame=big_frame, cooldown_s=0.0)

        logger.end_session("farm")
        logger.flush(timeout=2.0)

        snap_file = logs_dir.parent / snap1
        assert snap_file.is_file()
        loaded = cv2.imread(str(snap_file))
        assert loaded is not None and loaded.shape[1] <= 1280

        txt = Path(log_path).read_text(encoding="utf-8")
        assert f"snapshot={snap1}" in txt
        assert "Traceback (most recent call last):" in txt
        assert "ValueError: Simulated rare OCR crash" in txt
    finally:
        logger.shutdown()


def test_audit_logger_24h_retention_deletes_only_expired_closed_files(tmp_path):
    from core.audit_logger import AuditLogger

    logs_dir = tmp_path / "logs"
    snap_dir = logs_dir / "snapshots"
    snap_dir.mkdir(parents=True)

    old_log = logs_dir / "fishing_20250101_000000.log"
    old_log.write_text("expired", encoding="utf-8")
    old_snap = snap_dir / "fishing_20250101_000000_stuck.jpg"
    old_snap.write_bytes(b"fakejpg")

    recent_log = logs_dir / "farm_recent.log"
    recent_log.write_text("recent", encoding="utf-8")

    logger = AuditLogger(logs_dir=str(logs_dir), max_age_seconds=86400)
    try:
        # Active session whose mtime is artificially old must NOT be deleted while open
        active_path = Path(logger.start_session("fishing"))
        logger.flush(timeout=2.0)

        now = time.time()
        os.utime(old_log, (now - 90000, now - 90000))
        os.utime(old_snap, (now - 90000, now - 90000))
        os.utime(recent_log, (now - 3600, now - 3600))
        os.utime(active_path, (now - 90000, now - 90000))

        deleted = logger.cleanup_expired(now=now)
        assert deleted >= 2
        assert not old_log.exists()
        assert not old_snap.exists()
        assert recent_log.exists()
        assert active_path.exists()
    finally:
        logger.shutdown()


def test_controller_mirrors_logs_and_opens_logs_folder(tmp_path, monkeypatch):
    import app_gui

    monkeypatch.setattr(HotkeyManager, "register", lambda self, *a, **kw: None)
    monkeypatch.setattr(HotkeyManager, "unregister_all", lambda self: None)

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps({"fishing": {"control_mode": "pc_keyboard"}}), encoding="utf-8")
    logs_dir = tmp_path / "logs"

    ctrl = app_gui.BotAppController(
        config_path=str(cfg_path),
        logs_dir=str(logs_dir),
        start_timers=False,
    )
    opened = []
    try:
        ctrl.on_engine_log("🎣 Test fishing audit line")
        ctrl.on_farm_log("🌾 Test farm audit line")
        ctrl.audit_logger.flush(timeout=2.0)

        ui_logs = list(logs_dir.glob("ui_events_*.log"))
        assert len(ui_logs) == 1
        content = ui_logs[0].read_text(encoding="utf-8")
        assert "Test fishing audit line" in content
        assert "Test farm audit line" in content

        res = ctrl.open_logs_folder(opener=lambda p: opened.append(p))
        assert res["ok"] is True
        assert opened == [str(logs_dir)]
    finally:
        ctrl.shutdown()
