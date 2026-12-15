"""Immutable DTOs and domain enums (C# record / enum equivalents) for Auto Fishing Pro."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Dict, Optional


class ErrorSeverity(StrEnum):
    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class AppWorkspaceMode(StrEnum):
    PET_ONLY = "pet_only"
    FULL = "full"


class HungerStage(StrEnum):
    FULL = "full"          # hunger >= 55: no đủ
    WHINING = "whining"    # 0..15m đói: than thở
    GRUMPY = "grumpy"      # 15..35m bỏ đói: bực mình / dỗi
    PLEADING = "pleading"  # >= 35m bỏ đói: nủng nịu van xin


class SleepType(StrEnum):
    NAP = "nap"      # Ngủ trưa (20-30 phút)
    NIGHT = "night"  # Ngủ tối (60 phút)
    SHORT = "short"  # Ngủ ngắn khung giờ khác (15 phút)


@dataclass(frozen=True)
class AppError:
    """Structured error payload carrying both audit telemetry and user-facing Vietnamese text."""

    code: str
    module: str
    action: str
    user_message: str
    technical_detail: str = ""
    severity: ErrorSeverity = ErrorSeverity.ERROR
    meta: Dict[str, Any] = field(default_factory=dict)

    def format_log(self) -> str:
        detail = f" | detail={self.technical_detail}" if self.technical_detail else ""
        return f"[{self.code}] [{self.module}.{self.action}] {self.user_message}{detail}"

    def format_ui(self) -> str:
        return f"{self.user_message} ({self.code})"


@dataclass(frozen=True)
class PetNeedsSnapshot:
    """Immutable state snapshot of Pet Sanctuary needs, sleep countdown, and study mode."""

    hunger: float
    hunger_stage: HungerStage
    starving_elapsed_sec: float
    sleepiness: float
    is_sleeping: bool
    sleep_type: Optional[SleepType]
    sleep_target_sec: int
    sleep_elapsed_sec: int
    rested_ratio: float
    study_mode: bool
    dialogue_bubble: str = ""