"""Backward-compatible re-export shim for `core.platform.audit_logger`."""
from core.platform.audit_logger import AuditLogger, _format_kv, _resolve_caller

__all__ = ["AuditLogger", "_format_kv", "_resolve_caller"]