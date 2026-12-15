"""Domain state enum and runtime context models for Fishing automation."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class BotState(Enum):
    IDLE = "IDLE (Chờ F1)"
    STAGE_1 = "BƯỚC 1: Quét & Click Nút Quăng Cần"
    STAGE_2 = "BƯỚC 2: Chờ Dấu Chấm Than -> Giật Cần"
    STAGE_3 = "BƯỚC 3: Lưu Cá Vào Balo"
    STAGE_REPAIR = "BƯỚC PHỤ: Sửa Cần Câu Bị Hỏng"
    STOPPED = "ĐÃ DỪNG (F2)"


@dataclass(frozen=True)
class LoopTimingConfig:
    """Immutable timing parameters resolved from config.json for one engine run."""

    scan_interval: float
    hold_min_ms: int
    hold_max_ms: int
    margin_px: int