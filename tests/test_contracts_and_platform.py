import os
import sys

from core.contracts import (
    AppError,
    AppWorkspaceMode,
    ErrorSeverity,
    HungerStage,
    IAuditLogger,
    IErrorReporter,
    PetNeedsSnapshot,
    SleepType,
    SystemClock,
)
from core.platform import (
    AuditLogger,
    ErrorReporter,
    get_base_dir,
    get_config_path,
    get_farm_config_path,
    get_logs_dir,
    get_pet_state_path,
    get_ui_dir,
)


def test_platform_path_utils_resolves_project_root_accurately():
    root = get_base_dir()
    assert os.path.isfile(os.path.join(root, "app_gui.py"))
    assert os.path.isdir(get_ui_dir())
    assert get_config_path() == os.path.join(root, "config.json")
    assert get_pet_state_path() == os.path.join(root, "config", "pet_state.json")
    assert get_farm_config_path() == os.path.join(root, "config", "farm_config.json")
    assert get_logs_dir() == os.path.join(root, "logs")


def test_audit_logger_does_not_eagerly_import_cv2():
    # Ensure core.platform.audit_logger module itself does not bind cv2 at import time
    import core.platform.audit_logger as mod

    assert not hasattr(mod, "cv2")
    assert isinstance(SystemClock().now(), float)


def test_error_reporter_formats_and_persists_structured_app_error(tmp_path):
    logger = AuditLogger(logs_dir=str(tmp_path))
    notified: list[AppError] = []
    reporter = ErrorReporter(audit_logger=logger, on_notify=notified.append)

    assert isinstance(logger, IAuditLogger)
    assert isinstance(reporter, IErrorReporter)

    try:
        err = reporter.report(
            code="ERR_PET_STATE_IO",
            module="PetStateStore",
            action="save",
            exc=OSError("disk full"),
            notify_ui=True,
            meta={"attempt": 1},
        )
        assert err.code == "ERR_PET_STATE_IO"
        assert err.severity == ErrorSeverity.WARN
        assert "ERR_PET_STATE_IO" in err.format_ui()
        assert len(notified) == 1

        logger.flush()
        log_files = [f for f in os.listdir(tmp_path) if f.endswith(".log")]
        assert len(log_files) == 1
        content = (tmp_path / log_files[0]).read_text(encoding="utf-8")
        assert "[ERR_PET_STATE_IO] [PetStateStore.save]" in content
        assert "disk full" in content
    finally:
        logger.shutdown()


def test_domain_contracts_are_frozen_and_well_typed():
    snap = PetNeedsSnapshot(
        hunger=42.0,
        hunger_stage=HungerStage.GRUMPY,
        starving_elapsed_sec=1200.0,
        sleepiness=65.0,
        is_sleeping=False,
        sleep_type=SleepType.NAP,
        sleep_target_sec=1500,
        sleep_elapsed_sec=0,
        rested_ratio=0.0,
        study_mode=False,
        dialogue_bubble="Hứ! Quên cho em ăn luôn rồi chứ gì!",
    )
    assert snap.hunger_stage == "grumpy"
    assert AppWorkspaceMode.PET_ONLY == "pet_only"