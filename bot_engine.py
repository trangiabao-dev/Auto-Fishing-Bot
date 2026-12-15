"""Backward-compatible re-export shim for `core.fishing`."""
from core.detector import MatchResult, TemplateMatcher
from core.fishing.engine import BotEngine
from core.fishing.models import BotState
from core.fishing.vision_helpers import FishingVisionHelper
from core.input_sim import InputSimulator, is_process_elevated, is_window_elevated
from core.screen_capture import (
    ScreenCapturer,
    find_emulator_render_rect,
    find_emulator_window_and_rect,
    has_pc_play_together_window,
)

__all__ = [
    "BotEngine",
    "BotState",
    "FishingVisionHelper",
    "InputSimulator",
    "MatchResult",
    "ScreenCapturer",
    "TemplateMatcher",
    "find_emulator_render_rect",
    "find_emulator_window_and_rect",
    "has_pc_play_together_window",
    "is_process_elevated",
    "is_window_elevated",
]