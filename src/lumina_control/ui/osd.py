"""Win11-style translucent floating OSD brightness pill for hotkey & tray-wheel feedback."""

from __future__ import annotations

from PySide6.QtCore import QPropertyAnimation, QTimer, Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from ..i18n import L

OSD_STYLESHEET = """
QWidget#OsdContainer {
    background-color: rgba(28, 30, 36, 232);
    border: 1px solid rgba(255, 255, 255, 26);
    border-radius: 14px;
    color: #f3f5fa;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
}
QLabel#OsdIcon {
    font-size: 16px;
    color: #ffd166;
}
QLabel#OsdTitle {
    font-size: 11px;
    color: #a8b1c4;
}
QLabel#OsdValue {
    font-size: 14px;
    font-weight: 600;
    color: #ffffff;
}
QProgressBar#OsdBar {
    background-color: rgba(255, 255, 255, 28);
    border: none;
    border-radius: 3px;
    height: 6px;
}
QProgressBar#OsdBar::chunk {
    background-color: #4e9cff;
    border-radius: 3px;
}
"""


class BrightnessOsd(QWidget):
    """Non-focusing click-through floating brightness indicator that auto-hides."""

    def __init__(self, parent=None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedSize(230, 56)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        box = QWidget()
        box.setObjectName("OsdContainer")
        box.setStyleSheet(OSD_STYLESHEET)
        outer.addWidget(box)

        row = QHBoxLayout(box)
        row.setContentsMargins(14, 8, 14, 8)
        row.setSpacing(10)

        icon = QLabel("☀")
        icon.setObjectName("OsdIcon")
        row.addWidget(icon)

        center = QVBoxLayout()
        center.setSpacing(4)
        self.title_label = QLabel(L("所有显示器", "All Displays"))
        self.title_label.setObjectName("OsdTitle")
        center.addWidget(self.title_label)

        self.bar = QProgressBar()
        self.bar.setObjectName("OsdBar")
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        center.addWidget(self.bar)
        row.addLayout(center, 1)

        self.value_label = QLabel("100%")
        self.value_label.setObjectName("OsdValue")
        self.value_label.setFixedWidth(38)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.value_label)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._fade_out)

        self._anim = QPropertyAnimation(self, b"windowOpacity", self)
        self._anim.setDuration(180)
        self._anim.finished.connect(self._on_anim_finished)

    def show_level(self, percent: int, title: str | None = None) -> None:
        clamped = max(0, min(100, int(round(percent))))
        self.title_label.setText(title if title is not None else L("所有显示器", "All Displays"))
        self.bar.setValue(clamped)
        self.value_label.setText(f"{clamped}%")

        self._anim.stop()
        self.setWindowOpacity(1.0)
        self._position_bottom_center()
        if not self.isVisible():
            self.show()
        self._hide_timer.start(1400)

    def _position_bottom_center(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        x = geo.left() + (geo.width() - self.width()) // 2
        y = geo.bottom() - self.height() - 48
        self.move(x, y)

    def _fade_out(self) -> None:
        self._anim.stop()
        self._anim.setStartValue(self.windowOpacity())
        self._anim.setEndValue(0.0)
        self._anim.start()

    def _on_anim_finished(self) -> None:
        if self.windowOpacity() <= 0.01:
            self.hide()
