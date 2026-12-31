"""Click-through per-monitor dimming overlay windows (fallback when GammaRamp is unavailable)."""

from __future__ import annotations

import ctypes
import sys
from typing import Dict

from PySide6.QtCore import QObject, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication, QWidget

from ..models import Rect

# Maximum opacity (0.85) so brightness=0% dims heavily without making screen completely unusable
MAX_OVERLAY_ALPHA = 0.85

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000


class _MonitorOverlayWindow(QWidget):
    """Single click-through topmost translucent black window bound to one monitor rect."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self._alpha_int = 0
        self._win_style_applied = False

    def _apply_win32_click_through(self) -> None:
        if self._win_style_applied or sys.platform != "win32":
            return
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            new_style = (
                ex_style
                | WS_EX_LAYERED
                | WS_EX_TRANSPARENT
                | WS_EX_TOOLWINDOW
                | WS_EX_NOACTIVATE
            )
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, new_style)
            self._win_style_applied = True
        except Exception:
            pass

    def set_dim_level(self, rect: Rect, brightness: float) -> None:
        clamped = max(0.0, min(100.0, float(brightness)))
        if clamped >= 99.95:
            self._alpha_int = 0
            if self.isVisible():
                self.hide()
            return

        # Convert physical pixel rect into Qt logical coordinates matching the target screen DPI
        qrect = self._map_rect_to_qt(rect)
        self.setGeometry(qrect)
        self._alpha_int = int(round(((100.0 - clamped) / 100.0) * MAX_OVERLAY_ALPHA * 255.0))
        if not self.isVisible():
            self.show()
            self._apply_win32_click_through()
        self.update()

    @staticmethod
    def _map_rect_to_qt(rect: Rect) -> QRect:
        app = QApplication.instance()
        if app is not None:
            for screen in app.screens():
                dpr = screen.devicePixelRatio() or 1.0
                geo = screen.geometry()
                phys_left = int(round(geo.x() * dpr))
                phys_top = int(round(geo.y() * dpr))
                phys_w = int(round(geo.width() * dpr))
                phys_h = int(round(geo.height() * dpr))
                if abs(phys_left - rect.left) <= 8 and abs(phys_top - rect.top) <= 8:
                    return geo
                if (
                    abs(phys_w - rect.width) <= 8
                    and abs(phys_h - rect.height) <= 8
                    and len(app.screens()) == 1
                ):
                    return geo
        return QRect(rect.left, rect.top, rect.width, rect.height)

    def paintEvent(self, _event) -> None:
        if self._alpha_int <= 0:
            return
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, self._alpha_int))


class QtOverlayManager(QObject):
    """Thread-safe bridge from OverlayBackend callbacks to Qt GUI thread overlay windows."""

    _update_signal = Signal(str, object, float)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._windows: Dict[str, _MonitorOverlayWindow] = {}
        self._update_signal.connect(self._on_update)

    def handle_brightness(self, monitor_id: str, rect: Rect, brightness: float) -> None:
        """Callable passed into DisplayManager.set_overlay_hook (safe from any thread)."""
        self._update_signal.emit(monitor_id, rect, float(brightness))

    def _on_update(self, monitor_id: str, rect: Rect, brightness: float) -> None:
        win = self._windows.get(monitor_id)
        if brightness >= 99.95 and win is None:
            return
        if win is None:
            win = _MonitorOverlayWindow()
            self._windows[monitor_id] = win
        win.set_dim_level(rect, brightness)

    def close_all(self) -> None:
        for win in self._windows.values():
            win.hide()
            win.close()
        self._windows.clear()
