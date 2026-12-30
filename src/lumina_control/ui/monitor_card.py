"""Minimalist per-monitor brightness slider row for the quick tray flyout."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QMouseEvent, QWheelEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QSlider,
    QStyle,
    QVBoxLayout,
)

from ..i18n import L
from ..models import MonitorInfo


class ClickableSlider(QSlider):
    """Horizontal slider supporting click-to-jump and fine mouse-wheel stepping."""

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            val = QStyle.sliderValueFromPosition(
                self.minimum(),
                self.maximum(),
                int(event.position().x()),
                self.width(),
            )
            self.setValue(val)
            event.accept()
        super().mousePressEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta != 0:
            step = 2 if delta > 0 else -2
            self.setValue(max(self.minimum(), min(self.maximum(), self.value() + step)))
            event.accept()
            return
        super().wheelEvent(event)


class MonitorCard(QFrame):
    """Compact, clean Win11-style brightness row for a single independent monitor."""

    brightness_changed = Signal(str, int)  # monitor_id, new_value (independent control only)
    selected_clicked = Signal(str)  # monitor_id

    def __init__(self, monitor: MonitorInfo, index_number: int = 0, parent=None) -> None:
        super().__init__(parent)
        self.monitor_id = monitor.monitor_id
        self._updating = False

        self.setObjectName("MonitorRow")
        self.setProperty("selected", False)
        self.setToolTip(
            f"{monitor.display_name}\n"
            f"{L('显卡', 'GPU')}: {monitor.gpu_name}\n"
            f"{L('控制模式', 'Control Mode')}: {monitor.active_backend.label}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 10)
        root.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(6)

        if index_number > 0:
            num_badge = QLabel(str(index_number))
            num_badge.setObjectName("IndexBadge")
            num_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num_badge.setFixedSize(18, 18)
            top_row.addWidget(num_badge)

        self.title_label = QLabel(monitor.display_name)
        self.title_label.setObjectName("MonitorTitle")
        top_row.addWidget(self.title_label, 1)

        self.badge_label = QLabel(monitor.active_backend.short_label)
        self.badge_label.setObjectName(
            "HwBadge" if monitor.active_backend.is_hardware else "SwBadge"
        )
        top_row.addWidget(self.badge_label)

        self.value_label = QLabel(f"{monitor.brightness}")
        self.value_label.setObjectName("ValueLabel")
        self.value_label.setFixedWidth(30)
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top_row.addWidget(self.value_label)
        root.addLayout(top_row)

        self.slider = ClickableSlider(Qt.Orientation.Horizontal)
        self.slider.setObjectName("BrightnessSlider")
        self.slider.setRange(0, 100)
        self.slider.setSingleStep(1)
        self.slider.setPageStep(5)
        self.slider.setValue(monitor.brightness)
        self.slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.slider.valueChanged.connect(self._on_slider_changed)
        root.addWidget(self.slider)

    def set_selected(self, selected: bool) -> None:
        self.setProperty("selected", bool(selected))
        self.style().unpolish(self)
        self.style().polish(self)

    def set_brightness_silently(self, value: int) -> None:
        clamped = max(0, min(100, int(value)))
        self._updating = True
        try:
            self.slider.setValue(clamped)
            self.value_label.setText(f"{clamped}")
        finally:
            self._updating = False

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.selected_clicked.emit(self.monitor_id)
        super().mousePressEvent(event)

    def _on_slider_changed(self, value: int) -> None:
        self.value_label.setText(f"{value}")
        if self._updating:
            return
        self.selected_clicked.emit(self.monitor_id)
        self.brightness_changed.emit(self.monitor_id, value)
