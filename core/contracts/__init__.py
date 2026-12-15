"""Shared interfaces (Ports) and immutable data contracts (DTOs) across all domains."""
from core.contracts.interfaces import (
    IAuditLogger,
    IBotRunner,
    IClock,
    IErrorReporter,
    IKeyValueStore,
    IWindowHost,
    SystemClock,
)
from core.contracts.models import (
    AppError,
    AppWorkspaceMode,
    ErrorSeverity,
    HungerStage,
    PetNeedsSnapshot,
    SleepType,
)

__all__ = [
    "AppError",
    "AppWorkspaceMode",
    "ErrorSeverity",
    "HungerStage",
    "IAuditLogger",
    "IBotRunner",
    "IClock",
    "IErrorReporter",
    "IKeyValueStore",
    "IWindowHost",
    "PetNeedsSnapshot",
    "SleepType",
    "SystemClock",
]