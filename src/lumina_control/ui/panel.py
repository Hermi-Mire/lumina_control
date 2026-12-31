"""Lightweight Win11-style quick dimming flyout with circular sliders, per-monitor eye-care & spatial nav."""

from __future__ import annotations

import sys
from typing import Dict, List, Optional

from PySide6.QtCore import QEvent, QPoint, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..adaptive.engine import eye_care_strength_to_kelvin
from ..controller import DisplayManager
from ..i18n import L
from ..spatial import find_spatial_neighbor
from .monitor_card import ClickableSlider, MonitorCard

PANEL_STYLESHEET = """
QWidget#MainContainer {
    background-color: #1d2027;
    border: 1px solid #323744;
    border-radius: 12px;
    color: #f0f2f8;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
}
QLabel#HeaderTitle {
    font-size: 13px;
    font-weight: 600;
    color: #f5f7fc;
}
QLabel#MonitorTitle {
    font-size: 12.5px;
    font-weight: 500;
    color: #eef1f7;
}
QLabel#SubMonitorTitle {
    font-size: 11.5px;
    color: #d6deed;
}
QLabel#MutedText {
    font-size: 11px;
    color: #8f98ab;
}
QLabel#KeyHint {
    font-size: 10px;
    color: #778094;
}
QLabel#ValueLabel {
    font-size: 13px;
    font-weight: 600;
    color: #ffffff;
}
QLabel#WarmValueLabel {
    font-size: 11.5px;
    font-weight: 600;
    color: #ffd18c;
}
QLabel#IndexBadge {
    background-color: rgba(255, 255, 255, 18);
    color: #c8d2e6;
    border-radius: 9px;
    font-size: 10px;
    font-weight: 600;
}
QLabel#HwBadge {
    background-color: rgba(78, 156, 255, 32);
    color: #7cc4ff;
    border-radius: 4px;
    padding: 1px 5px;
    font-size: 10px;
}
QLabel#SwBadge {
    background-color: rgba(255, 196, 86, 28);
    color: #ffd166;
    border-radius: 4px;
    padding: 1px 5px;
    font-size: 10px;
}
QFrame#MonitorRow, QFrame#MasterRow, QFrame#EyeCareRow {
    background-color: #252933;
    border: 1px solid #313644;
    border-radius: 10px;
}
QFrame#MonitorRow[selected="true"], QFrame#MasterRow[selected="true"] {
    background-color: #293040;
    border: 1.5px solid #4e9cff;
}
QSlider#BrightnessSlider::groove:horizontal {
    height: 6px;
    background: #3a4050;
    border-radius: 3px;
}
QSlider#BrightnessSlider::sub-page:horizontal {
    background: #4e9cff;
    border-radius: 3px;
}
QSlider#BrightnessSlider::handle:horizontal {
    background: #ffffff;
    border: 2px solid #4e9cff;
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 9px;
}
QSlider#BrightnessSlider::handle:horizontal:hover {
    background: #f0f7ff;
    border: 2px solid #7cc4ff;
}
QSlider#EyeCareSlider::groove:horizontal {
    height: 6px;
    background: #3a4050;
    border-radius: 3px;
}
QSlider#EyeCareSlider::sub-page:horizontal {
    background: #f4a261;
    border-radius: 3px;
}
QSlider#EyeCareSlider::handle:horizontal {
    background: #fff7eb;
    border: 2px solid #f4a261;
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 9px;
}
QSlider#EyeCareSlider::handle:horizontal:hover {
    background: #ffffff;
    border: 2px solid #ffd18c;
}
QPushButton#TextBtn {
    background-color: transparent;
    color: #c7cfdf;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 2px 8px;
    font-size: 12px;
}
QPushButton#TextBtn:hover {
    background-color: #303544;
    border: 1px solid #42495c;
}
QPushButton#LinkPill {
    background-color: rgba(255, 255, 255, 12);
    color: #c2cadb;
    border: 1px solid #3f4659;
    border-radius: 5px;
    padding: 1px 7px;
    font-size: 10.5px;
}
QPushButton#LinkPill:hover {
    background-color: rgba(255, 255, 255, 22);
}
QPushButton#LinkPill:checked {
    background-color: rgba(78, 156, 255, 38);
    color: #8ccaff;
    border: 1px solid #4e9cff;
}
QPushButton#WarmPill {
    background-color: rgba(255, 255, 255, 12);
    color: #d6c5b3;
    border: 1px solid #4d453d;
    border-radius: 5px;
    padding: 1px 6px;
    font-size: 10.5px;
}
QPushButton#WarmPill:hover {
    background-color: rgba(255, 255, 255, 22);
}
QPushButton#WarmPill:checked {
    background-color: rgba(244, 162, 97, 36);
    color: #ffd18c;
    border: 1px solid #f4a261;
}
QPushButton#AutoPill {
    background-color: rgba(126, 226, 168, 28);
    color: #8de9b5;
    border: 1px solid rgba(126, 226, 168, 90);
    border-radius: 5px;
    padding: 1px 7px;
    font-size: 10.5px;
}
QPushButton#AutoPill:hover {
    background-color: rgba(126, 226, 168, 45);
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 2px 0;
}
QScrollBar::handle:vertical {
    background: rgba(160, 174, 200, 90);
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(190, 204, 230, 140);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
    height: 0px;
}
"""


class ControlPanel(QWidget):
    """Lightweight icon-free dimming flyout with independent brightness & per-monitor eye-care."""

    open_settings_requested = Signal()
    manual_brightness_adjusted = Signal()
    manual_eye_care_adjusted = Signal()
    resume_auto_requested = Signal()

    def __init__(self, manager: DisplayManager, parent=None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.manager = manager
        self._cards: Dict[str, MonitorCard] = {}
        self._per_mon_ec_sliders: Dict[str, tuple[ClickableSlider, QLabel]] = {}
        self._ordered_ids: List[str] = []
        self._selected_id: Optional[str] = None
        self._updating_master = False
        self._updating_eyecare = False
        self._last_master_value = 100
        self._ec_expanded = False

        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedWidth(342)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        container = QWidget()
        container.setObjectName("MainContainer")
        container.setStyleSheet(PANEL_STYLESHEET)
        outer.addWidget(container)

        layout = QVBoxLayout(container)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)

        # Ultra-light icon-free header
        header = QHBoxLayout()
        header.setSpacing(6)

        self.header_title_lbl = QLabel(L("亮度调节", "Brightness"))
        self.header_title_lbl.setObjectName("HeaderTitle")
        header.addWidget(self.header_title_lbl, 1)

        self.auto_pill = QPushButton(L("自动中", "Auto"))
        self.auto_pill.setObjectName("AutoPill")
        self.auto_pill.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.auto_pill.setToolTip(
            L(
                "点击立即按当前自动策略更新（或解除手动暂缓）",
                "Click to resume automatic lighting immediately",
            )
        )
        self.auto_pill.clicked.connect(self.resume_auto_requested.emit)
        self.auto_pill.setVisible(False)
        header.addWidget(self.auto_pill)

        self.settings_btn = QPushButton(L("设置", "Settings"))
        self.settings_btn.setObjectName("TextBtn")
        self.settings_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.settings_btn.setToolTip(
            L(
                "打开设置面板（显示器校准、自动调光、护眼、快捷键、关于）",
                "Open Settings (calibration, adaptive lighting, eye care, hotkeys, about)",
            )
        )
        self.settings_btn.clicked.connect(self.open_settings_requested.emit)
        header.addWidget(self.settings_btn)
        layout.addLayout(header)

        # Master card ("全部显示器"): "联动" applies ONLY to this slider
        self.master_frame = QFrame()
        self.master_frame.setObjectName("MasterRow")
        self.master_frame.setProperty("selected", True)
        m_layout = QVBoxLayout(self.master_frame)
        m_layout.setContentsMargins(12, 8, 12, 9)
        m_layout.setSpacing(6)

        m_top = QHBoxLayout()
        m_top.setSpacing(6)

        zero_badge = QLabel("0")
        zero_badge.setObjectName("IndexBadge")
        zero_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        zero_badge.setFixedSize(18, 18)
        m_top.addWidget(zero_badge)

        self.master_title_lbl = QLabel(L("全部显示器", "All Displays"))
        self.master_title_lbl.setObjectName("MonitorTitle")
        m_top.addWidget(self.master_title_lbl, 1)

        self.link_btn = QPushButton()
        self.link_btn.setObjectName("LinkPill")
        self.link_btn.setCheckable(True)
        self.link_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.link_btn.setChecked(self.manager.config.linked_sync)
        self._update_link_btn_text(self.manager.config.linked_sync)
        self.link_btn.toggled.connect(self._on_link_toggled)
        m_top.addWidget(self.link_btn)

        self.master_val_label = QLabel("100")
        self.master_val_label.setObjectName("ValueLabel")
        self.master_val_label.setFixedWidth(28)
        self.master_val_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        m_top.addWidget(self.master_val_label)
        m_layout.addLayout(m_top)

        self.master_slider = ClickableSlider(Qt.Orientation.Horizontal)
        self.master_slider.setObjectName("BrightnessSlider")
        self.master_slider.setRange(0, 100)
        self.master_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.master_slider.valueChanged.connect(self._on_master_slider_changed)
        m_layout.addWidget(self.master_slider)
        layout.addWidget(self.master_frame)

        # Per-monitor independent slider rows (extra right margin prevents scrollbar overlap)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.cards_host = QWidget()
        self.cards_host.setStyleSheet("background: transparent;")
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(0, 0, 8, 0)
        self.cards_layout.setSpacing(7)
        self.scroll.setWidget(self.cards_host)
        layout.addWidget(self.scroll, 1)

        # Eye-Care Warmth card with collapsible per-monitor sub-sliders
        self.eyecare_frame = QFrame()
        self.eyecare_frame.setObjectName("EyeCareRow")
        ec_layout = QVBoxLayout(self.eyecare_frame)
        ec_layout.setContentsMargins(12, 8, 12, 9)
        ec_layout.setSpacing(6)

        ec_top = QHBoxLayout()
        ec_top.setSpacing(5)
        self.ec_title_lbl = QLabel(L("护眼强度", "Eye Care"))
        self.ec_title_lbl.setObjectName("MonitorTitle")
        ec_top.addWidget(self.ec_title_lbl, 1)

        self.ec_split_btn = QPushButton(L("分屏 ▾", "Split ▾"))
        self.ec_split_btn.setObjectName("WarmPill")
        self.ec_split_btn.setCheckable(True)
        self.ec_split_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.ec_split_btn.setToolTip(
            L(
                "展开或收起各显示器独立的护眼强度滑块",
                "Expand or collapse independent per-monitor eye-care sliders",
            )
        )
        self.ec_split_btn.toggled.connect(self._on_eyecare_split_toggled)
        ec_top.addWidget(self.ec_split_btn)

        self.ec_pause_btn = QPushButton(L("暂停", "Pause"))
        self.ec_pause_btn.setObjectName("WarmPill")
        self.ec_pause_btn.setCheckable(True)
        self.ec_pause_btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.ec_pause_btn.setToolTip(
            L(
                "临时暂停护眼滤色（恢复 6500K 原始色彩，适合修图/观影）",
                "Temporarily pause color filter (restore 6500K neutral white)",
            )
        )
        self.ec_pause_btn.toggled.connect(self._on_eyecare_pause_toggled)
        ec_top.addWidget(self.ec_pause_btn)

        self.ec_val_label = QLabel("0% · 6500K")
        self.ec_val_label.setObjectName("WarmValueLabel")
        self.ec_val_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        ec_top.addWidget(self.ec_val_label)
        ec_layout.addLayout(ec_top)

        self.ec_slider = ClickableSlider(Qt.Orientation.Horizontal)
        self.ec_slider.setObjectName("EyeCareSlider")
        self.ec_slider.setRange(0, 100)
        self.ec_slider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.ec_slider.valueChanged.connect(self._on_eyecare_slider_changed)
        ec_layout.addWidget(self.ec_slider)

        self.ec_sub_host = QWidget()
        self.ec_sub_host.setStyleSheet("background: transparent;")
        self.ec_sub_layout = QVBoxLayout(self.ec_sub_host)
        self.ec_sub_layout.setContentsMargins(2, 4, 0, 0)
        self.ec_sub_layout.setSpacing(6)
        self.ec_sub_host.setVisible(False)
        ec_layout.addWidget(self.ec_sub_host)

        layout.addWidget(self.eyecare_frame)

        # Compact keyboard navigation hint footer
        self.key_hint = QLabel(
            L(
                "←/→ 选屏 · 0全部 / 1-9直选 · ↑/↓ 调亮 · Esc收起",
                "←/→ Pick · 0 All / 1-9 Direct · ↑/↓ Dim · Esc Hide",
            )
        )
        self.key_hint.setObjectName("KeyHint")
        self.key_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.key_hint)

        self._last_override_minutes = 0
        self.sync_eyecare_from_external(self.manager.eye_care_strength, self.manager.eye_care_paused)
        self.update_auto_badge()
        self.rebuild_cards()

    def retranslate_ui(self) -> None:
        """Refresh all visible panel strings immediately when UI language changes."""
        self.header_title_lbl.setText(L("亮度调节", "Brightness"))
        self.auto_pill.setToolTip(
            L(
                "点击立即按当前自动策略更新（或解除手动暂缓）",
                "Click to resume automatic lighting immediately",
            )
        )
        self.settings_btn.setText(L("设置", "Settings"))
        self.settings_btn.setToolTip(
            L(
                "打开设置面板（显示器校准、自动调光、护眼、快捷键、关于）",
                "Open Settings (calibration, adaptive lighting, eye care, hotkeys, about)",
            )
        )
        self.master_title_lbl.setText(L("全部显示器", "All Displays"))
        self._update_link_btn_text(self.link_btn.isChecked())
        self.ec_title_lbl.setText(L("护眼强度", "Eye Care"))
        self.ec_split_btn.setText(
            L("分屏 ▴", "Split ▴") if self._ec_expanded else L("分屏 ▾", "Split ▾")
        )
        self.ec_split_btn.setToolTip(
            L(
                "展开或收起各显示器独立的护眼强度滑块",
                "Expand or collapse independent per-monitor eye-care sliders",
            )
        )
        self.ec_pause_btn.setText(
            L("已暂停", "Paused") if self.ec_pause_btn.isChecked() else L("暂停", "Pause")
        )
        self.ec_pause_btn.setToolTip(
            L(
                "临时暂停护眼滤色（恢复 6500K 原始色彩，适合修图/观影）",
                "Temporarily pause color filter (restore 6500K neutral white)",
            )
        )
        self.key_hint.setText(
            L(
                "←/→ 选屏 · 0全部 / 1-9直选 · ↑/↓ 调亮 · Esc收起",
                "←/→ Pick · 0 All / 1-9 Direct · ↑/↓ Dim · Esc Hide",
            )
        )
        self._refresh_eyecare_label(self.ec_slider.value(), self.ec_pause_btn.isChecked())
        self.update_auto_badge(self._last_override_minutes)
        self.rebuild_cards()

    def _update_link_btn_text(self, linked: bool) -> None:
        if linked:
            self.link_btn.setText(L("联动·保差", "Link · Offset"))
            self.link_btn.setToolTip(
                L(
                    "联动模式：拖动「全部显示器」保留各屏相对亮度差（单屏滑块始终独立）",
                    "Linked mode: dragging All Displays preserves relative offsets (per-display sliders remain independent)",
                )
            )
        else:
            self.link_btn.setText(L("对齐·统一", "Sync · Align"))
            self.link_btn.setToolTip(
                L(
                    "对齐模式：拖动「全部显示器」将所有屏幕统一为相同数值（单屏滑块始终独立）",
                    "Align mode: dragging All Displays sets all screens to the same value (per-display sliders remain independent)",
                )
            )

    def update_auto_badge(self, override_minutes: int = 0) -> None:
        self._last_override_minutes = override_minutes
        mode = self.manager.config.adaptive.mode
        if mode == "manual":
            self.auto_pill.setVisible(False)
            return
        self.auto_pill.setVisible(True)
        label = (
            L("科学自动", "Sci Auto")
            if mode == "scientific"
            else L("计划自动", "Schedule")
        )
        if override_minutes > 0:
            self.auto_pill.setText(
                L(f"{label}·暂缓{override_minutes}分", f"{label} · Paused {override_minutes}m")
            )
        else:
            self.auto_pill.setText(L(f"{label}中", f"{label} On"))

    def reload_monitors(self) -> None:
        self.manager.refresh()
        self.rebuild_cards()

    def rebuild_cards(self) -> None:
        monitors = self.manager.list_monitors(include_hidden=False)

        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards.clear()

        while self.ec_sub_layout.count():
            item = self.ec_sub_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._per_mon_ec_sliders.clear()

        self._ordered_ids = [m.monitor_id for m in monitors]
        show_master = len(monitors) > 1
        self.master_frame.setVisible(show_master)
        self.key_hint.setVisible(show_master)
        self.ec_split_btn.setVisible(show_master)
        if not show_master:
            self._ec_expanded = False
            self.ec_split_btn.setChecked(False)
            self.ec_sub_host.setVisible(False)

        if not monitors:
            empty = QLabel(
                L(
                    "未检测到活动显示器，请在「设置」中刷新。",
                    "No active displays detected. Refresh in Settings.",
                )
            )
            empty.setObjectName("MutedText")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.cards_layout.addWidget(empty)
        else:
            for idx, mon in enumerate(monitors, start=1):
                card = MonitorCard(mon, index_number=idx if show_master else 0)
                card.brightness_changed.connect(self._on_card_brightness_changed)
                card.selected_clicked.connect(self.select_monitor)
                self._cards[mon.monitor_id] = card
                self.cards_layout.addWidget(card)

                if show_master:
                    sub_row = QWidget()
                    sv = QVBoxLayout(sub_row)
                    sv.setContentsMargins(0, 0, 0, 0)
                    sv.setSpacing(3)
                    sh = QHBoxLayout()
                    sh.setSpacing(6)
                    slbl = QLabel(mon.display_name)
                    slbl.setObjectName("SubMonitorTitle")
                    sh.addWidget(slbl, 1)
                    sval = QLabel(f"{mon.eye_care_strength}%")
                    sval.setObjectName("WarmValueLabel")
                    sh.addWidget(sval)
                    sv.addLayout(sh)

                    sslider = ClickableSlider(Qt.Orientation.Horizontal)
                    sslider.setObjectName("EyeCareSlider")
                    sslider.setRange(0, 100)
                    sslider.setValue(mon.eye_care_strength)
                    sslider.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                    sslider.valueChanged.connect(
                        lambda v, mid=mon.monitor_id: self._on_per_mon_eyecare_changed(mid, v)
                    )
                    sv.addWidget(sslider)
                    self.ec_sub_layout.addWidget(sub_row)
                    self._per_mon_ec_sliders[mon.monitor_id] = (sslider, sval)

        self.cards_layout.addStretch(1)

        if show_master:
            if self._selected_id not in self._cards:
                self._selected_id = None
        else:
            self._selected_id = monitors[0].monitor_id if monitors else None

        self._update_selection_visuals()
        self._sync_master_display()
        self._recompute_height()

    def _recompute_height(self) -> None:
        monitors = self.manager.list_monitors(include_hidden=False)
        show_master = len(monitors) > 1
        visible_cards = max(1, min(4, len(monitors)))
        base_h = 224 if show_master else 134
        ec_extra = (len(monitors) * 44 + 8) if (self._ec_expanded and show_master) else 0
        self.setFixedHeight(min(680, base_h + visible_cards * 72 + ec_extra))

    def _on_eyecare_split_toggled(self, checked: bool) -> None:
        self._ec_expanded = checked
        self.ec_split_btn.setText(L("分屏 ▴", "Split ▴") if checked else L("分屏 ▾", "Split ▾"))
        self.ec_sub_host.setVisible(checked)
        self._recompute_height()
        if self.isVisible():
            self.show_near_tray()

    def select_monitor(self, monitor_id: Optional[str]) -> None:
        if monitor_id is not None and monitor_id not in self._cards:
            return
        self._selected_id = monitor_id
        self._update_selection_visuals()

    def _update_selection_visuals(self) -> None:
        self.master_frame.setProperty("selected", self._selected_id is None)
        self.master_frame.style().unpolish(self.master_frame)
        self.master_frame.style().polish(self.master_frame)
        for mid, card in self._cards.items():
            card.set_selected(mid == self._selected_id)

    def sync_from_external(self, updated: Dict[str, int]) -> None:
        for mid, val in updated.items():
            card = self._cards.get(mid)
            if card is not None:
                card.set_brightness_silently(val)
        self._sync_master_display()

    def sync_eyecare_from_external(self, strength: int, paused: bool) -> None:
        self._updating_eyecare = True
        try:
            self.ec_slider.setValue(max(0, min(100, int(strength))))
            self.ec_pause_btn.setChecked(paused)
            self.ec_pause_btn.setText(L("已暂停", "Paused") if paused else L("暂停", "Pause"))
            self._refresh_eyecare_label(strength, paused)
            for mid, (slider, lbl) in self._per_mon_ec_sliders.items():
                mon = self.manager.get_monitor(mid)
                if mon is not None:
                    slider.setValue(mon.eye_care_strength)
                    lbl.setText(f"{mon.eye_care_strength}%")
        finally:
            self._updating_eyecare = False

    def _refresh_eyecare_label(self, strength: int, paused: bool) -> None:
        if paused:
            self.ec_val_label.setText(L("已暂停 · 6500K", "Paused · 6500K"))
        else:
            kelvin = eye_care_strength_to_kelvin(strength)
            self.ec_val_label.setText(f"{strength}% · {kelvin}K")

    def _sync_master_display(self) -> None:
        avg = self.manager.average_brightness()
        self._updating_master = True
        try:
            self._last_master_value = avg
            self.master_slider.setValue(avg)
            self.master_val_label.setText(f"{avg}")
        finally:
            self._updating_master = False

    def _on_link_toggled(self, checked: bool) -> None:
        self._update_link_btn_text(checked)
        self.manager.config.linked_sync = checked
        self.manager.config_store.save()

    def _on_card_brightness_changed(self, monitor_id: str, value: int) -> None:
        self.manager.set_brightness(monitor_id, value, async_dispatch=True)
        self._sync_master_display()
        self.manual_brightness_adjusted.emit()

    def _on_master_slider_changed(self, value: int) -> None:
        self.master_val_label.setText(f"{value}")
        if self._updating_master:
            return
        self.select_monitor(None)
        delta = value - self._last_master_value
        self._last_master_value = value
        if delta == 0:
            return

        if self.link_btn.isChecked():
            updated = self.manager.apply_linked_delta(delta, async_dispatch=True)
        else:
            updated = self.manager.set_all_brightness(value, async_dispatch=True)

        for mid, new_val in updated.items():
            card = self._cards.get(mid)
            if card is not None:
                card.set_brightness_silently(new_val)
        self.manual_brightness_adjusted.emit()

    def _on_eyecare_slider_changed(self, value: int) -> None:
        if self._updating_eyecare:
            return
        self._updating_eyecare = True
        try:
            paused = False if value > 0 else self.ec_pause_btn.isChecked()
            if not paused and self.ec_pause_btn.isChecked():
                self.ec_pause_btn.setChecked(False)
                self.ec_pause_btn.setText(L("暂停", "Pause"))
            self._refresh_eyecare_label(value, paused)
            for slider, lbl in self._per_mon_ec_sliders.values():
                slider.setValue(value)
                lbl.setText(f"{value}%")
        finally:
            self._updating_eyecare = False

        self.manager.set_eye_care_strength(value, async_dispatch=True, source="ui")
        self.manual_eye_care_adjusted.emit()

    def _on_per_mon_eyecare_changed(self, monitor_id: str, value: int) -> None:
        if self._updating_eyecare:
            return
        pair = self._per_mon_ec_sliders.get(monitor_id)
        if pair is not None:
            pair[1].setText(f"{value}%")
        self.manager.set_monitor_eye_care(monitor_id, value, async_dispatch=True, source="ui")

        self._updating_eyecare = True
        try:
            avg_ec = self.manager.eye_care_strength
            self.ec_slider.setValue(avg_ec)
            if self.ec_pause_btn.isChecked() and value > 0:
                self.ec_pause_btn.setChecked(False)
                self.ec_pause_btn.setText(L("暂停", "Pause"))
            self._refresh_eyecare_label(avg_ec, self.manager.eye_care_paused)
        finally:
            self._updating_eyecare = False
        self.manual_eye_care_adjusted.emit()

    def _on_eyecare_pause_toggled(self, checked: bool) -> None:
        self.ec_pause_btn.setText(L("已暂停", "Paused") if checked else L("暂停", "Pause"))
        if self._updating_eyecare:
            return
        self._refresh_eyecare_label(self.ec_slider.value(), checked)
        self.manager.set_eye_care_paused(checked, async_dispatch=True, source="ui")
        self.manual_eye_care_adjusted.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mons = self.manager.list_monitors(include_hidden=False)
        step = max(1, int(self.manager.config.hotkeys.step_percent))

        if key == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return

        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and len(mons) > 1:
            direction = "left" if key == Qt.Key.Key_Left else "right"
            nxt = find_spatial_neighbor(mons, self._selected_id, direction)
            if nxt is not None:
                self.select_monitor(nxt)
            event.accept()
            return

        if key == Qt.Key.Key_0 and len(mons) > 1:
            self.select_monitor(None)
            event.accept()
            return
        if Qt.Key.Key_1 <= key <= Qt.Key.Key_9:
            idx = key - Qt.Key.Key_1
            if idx < len(self._ordered_ids):
                self.select_monitor(self._ordered_ids[idx])
            event.accept()
            return

        if key in (Qt.Key.Key_Up, Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self._adjust_selected(+step)
            event.accept()
            return
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Minus):
            self._adjust_selected(-step)
            event.accept()
            return

        super().keyPressEvent(event)

    def _adjust_selected(self, delta: int) -> None:
        if self._selected_id is None:
            if self.link_btn.isChecked():
                updated = self.manager.apply_linked_delta(delta, async_dispatch=True)
            else:
                target = max(0, min(100, self.manager.average_brightness() + delta))
                updated = self.manager.set_all_brightness(target, async_dispatch=True)
            self.sync_from_external(updated)
        else:
            mon = self.manager.get_monitor(self._selected_id)
            if mon is None:
                return
            target = max(0, min(100, mon.brightness + delta))
            self.manager.set_brightness(mon.monitor_id, target, async_dispatch=True)
            card = self._cards.get(mon.monitor_id)
            if card is not None:
                card.set_brightness_silently(target)
            self._sync_master_display()
        self.manual_brightness_adjusted.emit()

    def show_near_tray(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            x = avail.right() - self.width() - 12
            if sys.platform == "darwin":
                # macOS menu bar sits at the top of the screen
                y = avail.top() + 8
            else:
                y = avail.bottom() - self.height() - 12
            self.move(QPoint(x, y))
        self.show()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def toggle_visibility(self) -> None:
        if self.isVisible():
            self.hide()
        else:
            self.show_near_tray()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange:
            if not self.isActiveWindow() and not self.manager.config.pin_panel:
                self.hide()
