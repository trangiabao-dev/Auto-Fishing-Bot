"""
Centralized error catalog and structured error reporter.
Eliminates scattered silent `except Exception: pass` blocks and unformatted print messages.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional

from core.contracts.interfaces import IAuditLogger
from core.contracts.models import AppError, ErrorSeverity


@dataclass(frozen=True)
class ErrorSpec:
    code: str
    default_message: str
    severity: ErrorSeverity = ErrorSeverity.ERROR


ERROR_SPECS: Dict[str, ErrorSpec] = {
    "ERR_CFG_LOAD": ErrorSpec("ERR_CFG_LOAD", "Không thể đọc file cấu hình, đang dùng mặc định.", ErrorSeverity.WARN),
    "ERR_CFG_SAVE": ErrorSpec("ERR_CFG_SAVE", "Không thể lưu cấu hình xuống ổ đĩa.", ErrorSeverity.ERROR),
    "ERR_STARTUP_REG": ErrorSpec("ERR_STARTUP_REG", "Không thể cập nhật thiết lập Tự khởi động cùng Windows.", ErrorSeverity.WARN),
    "ERR_PET_STATE_IO": ErrorSpec("ERR_PET_STATE_IO", "Không thể đọc/ghi dữ liệu chăm sóc Pet.", ErrorSeverity.WARN),
    "ERR_PET_RENDER": ErrorSpec("ERR_PET_RENDER", "Khung hình Desktop Pet gặp lỗi tạm thời.", ErrorSeverity.WARN),
    "ERR_WIN32_DOCK": ErrorSpec("ERR_WIN32_DOCK", "Không thể neo cửa sổ vào góc màn hình.", ErrorSeverity.WARN),
    "ERR_VISION_CAPTURE": ErrorSpec("ERR_VISION_CAPTURE", "Không thể chụp khung hình màn hình.", ErrorSeverity.ERROR),
    "ERR_BOT_LOOP": ErrorSpec("ERR_BOT_LOOP", "Vòng lặp tự động gặp ngoại lệ ngoài dự kiến.", ErrorSeverity.ERROR),
    "ERR_UPDATER_NET": ErrorSpec("ERR_UPDATER_NET", "Không thể kiểm tra hoặc tải bản cập nhật từ GitHub.", ErrorSeverity.WARN),
    "ERR_UNKNOWN": ErrorSpec("ERR_UNKNOWN", "Ứng dụng gặp sự cố không xác định.", ErrorSeverity.ERROR),
}


class ErrorReporter:
    """Builds standardized `AppError` DTOs, writes them to `AuditLogger`, and notifies UI if requested."""

    def __init__(
        self,
        audit_logger: Optional[IAuditLogger] = None,
        on_notify: Optional[Callable[[AppError], None]] = None,
    ) -> None:
        self._audit = audit_logger
        self._on_notify = on_notify

    def bind_logger(self, audit_logger: Optional[IAuditLogger]) -> None:
        self._audit = audit_logger

    def bind_notifier(self, on_notify: Optional[Callable[[AppError], None]]) -> None:
        self._on_notify = on_notify

    def report(
        self,
        code: str,
        module: str,
        action: str,
        exc: Optional[BaseException] = None,
        user_message: Optional[str] = None,
        channel: str = "ui",
        frame: Optional[Any] = None,
        notify_ui: bool = False,
        meta: Optional[Dict[str, Any]] = None,
    ) -> AppError:
        spec = ERROR_SPECS.get(code, ERROR_SPECS["ERR_UNKNOWN"])
        tech = f"{type(exc).__name__}: {exc}" if exc is not None else ""
        err = AppError(
            code=spec.code,
            module=module,
            action=action,
            user_message=user_message or spec.default_message,
            technical_detail=tech,
            severity=spec.severity,
            meta=dict(meta or {}),
        )
        if self._audit is not None:
            try:
                self._audit.log_app_error(err, frame=frame, channel=channel)
            except Exception:
                pass
        if notify_ui and callable(self._on_notify):
            try:
                self._on_notify(err)
            except Exception:
                pass
        return err