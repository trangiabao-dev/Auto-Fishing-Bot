from core.app.log_formatter import LogFormatter
from core.app.prefs_service import PrefsService, sanitize_face_config
from core.platform.audit_logger import AuditLogger
from core.platform.error_catalog import ErrorReporter


def test_prefs_service_persists_valid_values_and_sanitizes_invalid(tmp_path):
    cfg_path = tmp_path / "config.json"
    logger = AuditLogger(logs_dir=str(tmp_path))
    reporter = ErrorReporter(audit_logger=logger)
    try:
        prefs = PrefsService(config_path=str(cfg_path), error_reporter=reporter)
        assert prefs.ui_theme == "firefly"
        assert prefs.get_theme_accent_rgb() == (99, 220, 255)

        res = prefs.save_ui_prefs(
            theme="sunset",
            logstyle="glass",
            farm_log_hidden=True,
            mascots=False,
            mascot_id="non_existent_pet",
            mascot_tint=True,
            face_config={"activeSlot": "custom_9", "slots": {"custom_1": {"eyes": "happy"}, "bad": {}}},
        )
        assert res["ok"] is True
        assert prefs.ui_theme == "sunset"
        assert prefs.ui_logstyle == "glass"
        assert prefs.farm_log_hidden is True
        assert prefs.ui_mascots is False
        assert prefs.ui_mascot_id == "auto"
        assert prefs.ui_mascot_tint is True
        assert prefs.ui_face_config == {"activeSlot": "default", "slots": {"custom_1": {"eyes": "happy"}}}

        # Reload from disk to verify persistence
        reloaded = PrefsService(config_path=str(cfg_path))
        assert reloaded.ui_theme == "sunset"
        assert reloaded.farm_log_hidden is True
    finally:
        logger.shutdown()


def test_log_formatter_classifies_and_summarizes_fishing_and_farm_logs():
    assert LogFormatter.classify_fishing_debug_tag("✅ PHÁT HIỆN dấu chấm than") == "SUCCESS"
    assert LogFormatter.classify_fishing_debug_tag("⚠️ CẢNH BÁO kẹt") == "WARN"
    assert LogFormatter.classify_fishing_debug_tag("❌ LỖI nghiêm trọng") == "ALERT"

    simple = LogFormatter.format_fishing_simple("Đã thấy nút Quăng Cần - Click an toàn tại (810, 620)", 3)
    assert simple == ("🎣 [BƯỚC 1] Đã quăng cần câu tại (810, 620)", "STEP_CAST")

    done = LogFormatter.format_fishing_simple("HOÀN THÀNH 1 VÒNG CÂU", 7)
    assert done is not None and done[1] == "ROUND_COMPLETE"
    assert LogFormatter.build_ticker(done[0], 7) == "✨ Xong 1 vòng (7 cá)"

    assert LogFormatter.classify_farm_tag("🎉 ĐÃ THU HOẠCH Dâu tây") == "HARVEST"
    assert LogFormatter.classify_farm_tag("BỎ QUA quả khổng lồ >= 12.0 kg") == "SKIP_HEAVY"
    assert LogFormatter.classify_farm_tag("BÁN THÀNH CÔNG tại Oliver") == "SELL"
    assert sanitize_face_config(None) == {"activeSlot": "default", "slots": {}}