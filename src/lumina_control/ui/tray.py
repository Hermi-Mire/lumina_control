"""System tray icon with thread-safe physical geometry cache for wheel dimming."""

from __future__ import annotations

import logging
from typing import Optional, Tuple

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .branding import create_tray_icon
from .panel import ControlPanel

_logger = logging.getLogger(__name__)


class LuminaTrayIcon(QSystemTrayIcon):
    """Tray icon binding left-click flyout, thread-safe wheel hit-rect, and context menu."""

    open_settings_requested = Signal()

    def __init__(self, panel: ControlPanel, parent=None) -> None:
        super().__init__(create_tray_icon(), parent)
        self.panel = panel
        self.setToolTip("Lumina Control · 悬停滚轮或点击调节亮度")

        self._cached_phys_rect: Optional[Tuple[int, int, int, int]] = None
        self._logged_rect = False

        menu = QMenu()
        open_act = QAction("打开亮度面板", menu)
        open_act.triggered.connect(self.panel.show_near_tray)
        menu.addAction(open_act)

        settings_act = QAction("设置...", menu)
        settings_act.triggered.connect(self.open_settings_requested.emit)
        menu.addAction(settings_act)

        reset_act = QAction("全部恢复 100%", menu)
        reset_act.triggered.connect(self._reset_all)
        menu.addAction(reset_act)

        logs_act = QAction("打开日志目录", menu)
        logs_act.triggered.connect(self._open_logs)
        menu.addAction(logs_act)

        menu.addSeparator()
        quit_act = QAction("退出（自动恢复软调光）", menu)
        quit_act.triggered.connect(QApplication.quit)
        menu.addAction(quit_act)

        self.setContextMenu(menu)
        self.activated.connect(self._on_activated)

        # Periodically refresh tray icon rect on the GUI main thread (never touch QSystemTrayIcon from hook thread)
        self._rect_timer = QTimer(self)
        self._rect_timer.setInterval(400)
        self._rect_timer.timeout.connect(self._refresh_cached_rect)
        self._rect_timer.start()

    def _refresh_cached_rect(self) -> None:
        geo = self.geometry()
        if not geo.isValid() or geo.width() <= 0 or geo.height() <= 0:
            self._cached_phys_rect = None
            return

        # Find the QScreen containing the tray icon so multi-monitor DPI scaling is exact
        screen = QApplication.screenAt(geo.center()) or QApplication.primaryScreen()
        if screen is not None:
            dpr = screen.devicePixelRatio() or 1.0
            s_geo = screen.geometry()
            # Convert logical coordinates relative to screen origin into physical pixels
            phys_left = int(round(s_geo.left() * dpr + (geo.left() - s_geo.left()) * dpr))
            phys_top = int(round(s_geo.top() * dpr + (geo.top() - s_geo.top()) * dpr))
            phys_w = int(round(geo.width() * dpr))
            phys_h = int(round(geo.height() * dpr))
            rect = (phys_left, phys_top, phys_left + phys_w, phys_top + phys_h)
        else:
            rect = (geo.left(), geo.top(), geo.right(), geo.bottom())

        if not self._logged_rect or rect != self._cached_phys_rect:
            _logger.debug(
                "Tray icon rect updated: logical=(%d,%d,%dx%d) physical=%s",
                geo.left(),
                geo.top(),
                geo.width(),
                geo.height(),
                rect,
            )
            self._logged_rect = True
        self._cached_phys_rect = rect

    def get_cached_physical_rect(self) -> Optional[Tuple[int, int, int, int]]:
        """Thread-safe snapshot of the tray icon's physical screen rect."""
        return self._cached_phys_rect

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.panel.toggle_visibility()

    def _reset_all(self) -> None:
        updated = self.panel.manager.set_all_brightness(100, async_dispatch=True)
        self.panel.sync_from_external(updated)

    @staticmethod
    def _open_logs() -> None:
        from ..app import open_log_directory

        open_log_directory()
