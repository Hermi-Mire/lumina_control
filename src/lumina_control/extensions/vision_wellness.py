"""Reserved camera-based Vision Wellness plugin interface (head-tilt, viewing distance, blink rate)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable

from ..i18n import L


@dataclass(frozen=True)
class PostureAlert:
    """Ergonomic alert emitted by a future camera-based vision wellness assistant."""

    alert_type: str  # e.g. "head_tilt", "too_close", "low_blink_rate"
    severity: str  # "info" | "warning"
    message: str


PostureCallback = Callable[[PostureAlert], None]


class VisionWellnessProvider(ABC):
    """Plugin interface for future optional camera-assisted healthy viewing features.

    Contributors can implement head-tilt detection (e.g. MediaPipe Face Mesh / OpenCV),
    screen-distance estimation, or blink-rate monitoring without bloating the core package.
    """

    provider_id: str = "vision_wellness_generic"

    @property
    def display_name(self) -> str:
        return L("健康用眼视觉助手接口（预留）", "Vision Wellness Camera Interface (Reserved)")

    @property
    def description(self) -> str:
        return L(
            "已预留 VisionWellnessProvider 接口，支持后续可选接入摄像头实现歪头提醒、过近提醒与眨眼频率监测",
            "Reserved VisionWellnessProvider interface for optional future head-tilt, distance, and blink-rate reminders",
        )

    @abstractmethod
    def start(self, on_alert: PostureCallback) -> bool:
        """Start monitoring (must require explicit user opt-in and local-only processing)."""

    @abstractmethod
    def stop(self) -> None:
        """Stop monitoring and immediately release the camera device."""

    @property
    @abstractmethod
    def is_running(self) -> bool:
        """Return True while actively monitoring."""


class VisionWellnessStub(VisionWellnessProvider):
    """Inactive placeholder showing up in the Extensions registry."""

    provider_id = "vision_wellness_stub"

    def start(self, on_alert: PostureCallback) -> bool:
        return False

    def stop(self) -> None:
        pass

    @property
    def is_running(self) -> bool:
        return False
