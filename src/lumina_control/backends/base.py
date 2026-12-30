"""Abstract base interface for brightness control backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from ..models import BackendKind, MonitorInfo


class BrightnessBackend(ABC):
    """Unified contract implemented by each hardware or software dimming backend."""

    kind: BackendKind

    @abstractmethod
    def supports(self, monitor: MonitorInfo) -> bool:
        """Return True if this backend can currently control the given monitor."""

    @abstractmethod
    def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
        """Query current brightness in [0, 100], or None if unavailable."""

    @abstractmethod
    def set_brightness(self, monitor: MonitorInfo, value: float) -> bool:
        """Set brightness in [0.0, 100.0]. Return True on success."""

    def restore(self) -> None:
        """Restore any temporary software state on shutdown (default no-op)."""
