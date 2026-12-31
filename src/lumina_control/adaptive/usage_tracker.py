"""Active continuous screen-usage tracker (Win32 GetLastInputInfo + macOS CoreGraphics)."""

from __future__ import annotations

import ctypes
import sys
import time
from typing import Callable, Optional


def get_system_idle_seconds() -> float:
    """Return seconds elapsed since the last keyboard or mouse input on Windows or macOS."""
    if sys.platform == "darwin":
        try:
            cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
            cg.CGEventSourceSecondsSinceLastEventType.argtypes = [ctypes.c_int32, ctypes.c_uint32]
            cg.CGEventSourceSecondsSinceLastEventType.restype = ctypes.c_double
            # kCGEventSourceStateCombinedSessionState = 0, kCGAnyInputEventType = ~0 (0xFFFFFFFF)
            return max(0.0, float(cg.CGEventSourceSecondsSinceLastEventType(0, 0xFFFFFFFF)))
        except Exception:
            return 0.0

    if sys.platform != "win32":
        return 0.0

    try:
        from ctypes import wintypes

        class _LASTINPUTINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("dwTime", wintypes.DWORD),
            ]

        lii = _LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return 0.0
        tick_now = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        elapsed_ms = (tick_now - (lii.dwTime & 0xFFFFFFFF)) & 0xFFFFFFFF
        return elapsed_ms / 1000.0
    except Exception:
        return 0.0


class ScreenUsageTracker:
    """Tracks continuous active screen viewing duration and resets automatically after rest."""

    def __init__(
        self,
        *,
        idle_reset_seconds: float = 180.0,
        idle_provider: Callable[[], float] = get_system_idle_seconds,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.idle_reset_seconds = max(30.0, float(idle_reset_seconds))
        self._idle_provider = idle_provider
        self._clock = clock
        self._session_start: float = self._clock()
        self._last_tick: float = self._session_start
        self._active_seconds: float = 0.0
        self._last_break_reminder_minute: int = 0

    def tick(self) -> float:
        """Advance tracker and return continuous active screen time in minutes."""
        now = self._clock()
        dt = max(0.0, now - self._last_tick)
        self._last_tick = now

        # Guard against sleep/hibernate jumps (>2 minutes gap counts as a rest break)
        if dt > self.idle_reset_seconds:
            self.reset()
            return 0.0

        idle = self._idle_provider()
        if idle >= self.idle_reset_seconds:
            self.reset()
            return 0.0

        # Only accumulate active screen time when user interacted within last 60s
        if idle < 60.0:
            self._active_seconds += dt
        return self.active_minutes

    @property
    def active_minutes(self) -> float:
        return self._active_seconds / 60.0

    def reset(self) -> None:
        self._active_seconds = 0.0
        self._last_break_reminder_minute = 0
        self._session_start = self._clock()
        self._last_tick = self._session_start

    def check_break_reminder(self, interval_minutes: int) -> Optional[int]:
        """Return milestone minutes (e.g. 20, 40, 60) once when a 20-20-20 break is due."""
        if interval_minutes <= 0:
            return None
        mins = int(self.active_minutes)
        if mins >= interval_minutes:
            milestone = (mins // interval_minutes) * interval_minutes
            if milestone > self._last_break_reminder_minute:
                self._last_break_reminder_minute = milestone
                return milestone
        return None
