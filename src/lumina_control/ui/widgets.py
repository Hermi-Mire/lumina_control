"""Reusable polished UI controls (large vertically-stacked stepper spinbox)."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QHBoxLayout,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


class StepperSpinBox(QWidget):
    """Integer spinbox with large, easy-to-click vertically stacked ▲ / ▼ buttons."""

    valueChanged = Signal(int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("StepperSpinBox")

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(3)

        self._spin = QSpinBox()
        self._spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self._spin.setMinimumHeight(34)
        self._spin.setMinimumWidth(58)
        self._spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._spin.valueChanged.connect(self.valueChanged.emit)
        row.addWidget(self._spin, 1)

        btn_col = QVBoxLayout()
        btn_col.setContentsMargins(0, 0, 0, 0)
        btn_col.setSpacing(2)

        self._up_btn = QToolButton()
        self._up_btn.setObjectName("StepBtn")
        self._up_btn.setText("▲")
        self._up_btn.setFixedSize(26, 16)
        self._up_btn.setAutoRepeat(True)
        self._up_btn.setAutoRepeatDelay(300)
        self._up_btn.setAutoRepeatInterval(60)
        self._up_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._up_btn.clicked.connect(self._spin.stepUp)
        btn_col.addWidget(self._up_btn)

        self._down_btn = QToolButton()
        self._down_btn.setObjectName("StepBtn")
        self._down_btn.setText("▼")
        self._down_btn.setFixedSize(26, 16)
        self._down_btn.setAutoRepeat(True)
        self._down_btn.setAutoRepeatDelay(300)
        self._down_btn.setAutoRepeatInterval(60)
        self._down_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._down_btn.clicked.connect(self._spin.stepDown)
        btn_col.addWidget(self._down_btn)

        row.addLayout(btn_col)

    def setRange(self, minimum: int, maximum: int) -> None:
        self._spin.setRange(minimum, maximum)

    def setSingleStep(self, step: int) -> None:
        self._spin.setSingleStep(step)

    def setSuffix(self, suffix: str) -> None:
        self._spin.setSuffix(suffix)

    def setValue(self, value: int) -> None:
        self._spin.setValue(value)

    def value(self) -> int:
        return self._spin.value()
