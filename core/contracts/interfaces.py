"""Protocol interfaces (Ports) decoupling domain logic from Windows OS, I/O, and UI."""
from __future__ import annotations

import time
from typing import Any, Dict, Optional, Protocol, runtime_checkable

from core.contracts.models import AppError


@runtime_checkable
class IClock(Protocol):
    """Time source abstraction enabling deterministic fast-forward unit tests."""

    def now(self) -> float: ...
    def monotonic(self) -> float: ...


class SystemClock:
    """Default production clock backed by wall-clock and monotonic timers."""

    def now(self) -> float:
        return time.time()

    def monotonic(self) -> float:
        return time.monotonic()


@runtime_checkable
class IAuditLogger(Protocol):
    """Structured diagnostic logging port."""

    def log(
        self,
        channel: str,
        message: str,
        level: str = "INFO",
        extra: Optional[Dict[str, Any]] = None,
        caller_offset: int = 0,
    ) -> None: ...

    def log_app_error(self, error: AppError, frame: Optional[Any] = None) -> None: ...


@runtime_checkable
class IErrorReporter(Protocol):
    """Centralized error translation and reporting port."""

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
    ) -> AppError: ...


@runtime_checkable
class IKeyValueStore(Protocol):
    """Persistence port for JSON configuration and pet state files."""

    def load(self) -> Dict[str, Any]: ...
    def save(self, data: Dict[str, Any]) -> bool: ...


@runtime_checkable
class IBotRunner(Protocol):
    """Common lifecycle contract for Fishing and Farm automation engines."""

    def start(self) -> None: ...
    def stop(self) -> None: ...


@runtime_checkable
class IWindowHost(Protocol):
    """OS window manipulation port for tray hiding, topmost toggling, and study docking."""

    def show_main(self) -> None: ...
    def hide_main(self) -> None: ...
    def set_topmost(self, topmost: bool) -> None: ...
    def dock_bottom_right(self, width: int, height: int) -> None: ...