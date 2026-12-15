"""Backward-compatible re-export shim for `core.platform.single_instance`."""
from core.platform.single_instance import (
    DEFAULT_MUTEX_NAME,
    DEFAULT_WAKE_EVENT_NAME,
    ERROR_ACCESS_DENIED,
    ERROR_ALREADY_EXISTS,
    EVENT_MODIFY_STATE,
    WAIT_OBJECT_0,
    WAIT_TIMEOUT,
    SingleInstanceGuard,
)

__all__ = [
    "DEFAULT_MUTEX_NAME",
    "DEFAULT_WAKE_EVENT_NAME",
    "ERROR_ACCESS_DENIED",
    "ERROR_ALREADY_EXISTS",
    "EVENT_MODIFY_STATE",
    "SingleInstanceGuard",
    "WAIT_OBJECT_0",
    "WAIT_TIMEOUT",
]