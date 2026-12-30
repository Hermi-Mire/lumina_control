"""Always-available software overlay dimming backend (fallback for virtual/locked displays)."""

from __future__ import annotations

from typing import Callable, Dict, Optional

from ..models import BackendKind, MonitorInfo, Rect
from .base import BrightnessBackend

# Callback signature: (monitor_id, rect, brightness_0_to_100_float) -> None
OverlayHook = Callable[[str, Rect, float], None]


class OverlayBackend(BrightnessBackend):
    """Per-monitor click-through dark overlay dimmer.

    This guarantees 100% controllability even when a display driver (e.g., virtual
    display adapters or locked GPU pipelines) rejects both DDC/CI and SetDeviceGammaRamp.
    """

    kind = BackendKind.OVERLAY

    def __init__(self, hook: Optional[OverlayHook] = None) -> None:
        self._hook: Optional[OverlayHook] = hook
        self._values: Dict[str, float] = {}
        self._rects: Dict[str, Rect] = {}

    def set_hook(self, hook: Optional[OverlayHook]) -> None:
        self._hook = hook
        # Sync any existing values to the newly registered UI overlay manager
        if self._hook is not None:
            for mid, val in self._values.items():
                rect = self._rects.get(mid)
                if rect is not None:
                    self._hook(mid, rect, val)

    def supports(self, monitor: MonitorInfo) -> bool:
        return True

    def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
        return int(round(self._values.get(monitor.monitor_id, 100.0)))

    def set_brightness(self, monitor: MonitorInfo, value: float) -> bool:
        clamped = max(0.0, min(100.0, float(value)))
        self._values[monitor.monitor_id] = clamped
        self._rects[monitor.monitor_id] = monitor.rect
        if self._hook is not None:
            self._hook(monitor.monitor_id, monitor.rect, clamped)
        return True

    def reset_monitor(self, monitor: MonitorInfo) -> None:
        self.set_brightness(monitor, 100)

    def restore(self) -> None:
        for mid in list(self._values.keys()):
            rect = self._rects.get(mid)
            self._values[mid] = 100
            if self._hook is not None and rect is not None:
                self._hook(mid, rect, 100)
