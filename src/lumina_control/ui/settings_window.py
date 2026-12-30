"""Dedicated Win11-inspired Settings window with live Chinese/English switching & imperceptible fade tuning."""

from __future__ import annotations

import webbrowser
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..adaptive.engine import AdaptiveScheduler, eye_care_strength_to_kelvin
from ..adaptive.solar import parse_hhmm_to_minutes
from ..autostart import is_autostart_enabled, set_autostart_enabled
from ..config import HotkeySettings, MonitorCalibration, SchedulePoint, default_schedule_points
from ..controller import DisplayManager
from ..extensions import VisionWellnessStub, WebhookSmartHomeProvider
from ..feedback import APP_LICENSE, GITHUB_REPO_URL, SPONSOR_URL, open_feedback_issue
from ..i18n import LANG_EN, LANG_ZH, L, get_language, set_language
from ..input.base import InputManager
from ..models import BackendKind, MonitorInfo
from .branding import create_app_icon, render_logo_pixmap
from .hotkey_edit import HotkeyCaptureEdit, find_hotkey_conflicts
from .widgets import StepperSpinBox

SETTINGS_STYLESHEET = """
QWidget#SettingsRoot {
    background-color: #181a20;
    color: #eef1f7;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
}
QListWidget#NavList {
    background-color: #1d2028;
    border: none;
    border-right: 1px solid #2d313d;
    padding: 8px 6px;
    outline: none;
    font-size: 13px;
}
QListWidget#NavList::item {
    padding: 10px 12px;
    margin: 2px 0;
    border-radius: 6px;
    color: #c8d0e0;
}
QListWidget#NavList::item:selected {
    background-color: #2c3547;
    color: #ffffff;
    font-weight: 600;
}
QListWidget#NavList::item:hover:!selected {
    background-color: #252934;
}
QLabel#BrandTitle {
    font-size: 14px;
    font-weight: 600;
    color: #ffffff;
}
QLabel#PageTitle {
    font-size: 17px;
    font-weight: 600;
    color: #ffffff;
}
QLabel#SectionTitle {
    font-size: 13px;
    font-weight: 600;
    color: #f0f4fc;
}
QLabel#Muted {
    font-size: 11px;
    color: #97a1b5;
}
QLabel#LiveStatus {
    font-size: 12px;
    color: #cfe6ff;
    background-color: #1c2433;
    border: 1px solid #2f4363;
    border-radius: 8px;
    padding: 10px;
}
QLabel#ErrorText {
    font-size: 11px;
    color: #ff7b7b;
}
QLabel#SuccessText {
    font-size: 11px;
    color: #7ee2a8;
}
QFrame#Card {
    background-color: #222630;
    border: 1px solid #313645;
    border-radius: 10px;
}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QTableWidget {
    background-color: #1a1d24;
    border: 1px solid #383e4f;
    border-radius: 6px;
    padding: 5px 8px;
    color: #eef1f7;
    font-size: 12px;
}
QHeaderView::section {
    background-color: #252a36;
    color: #cdd5e6;
    border: none;
    border-bottom: 1px solid #383e4f;
    padding: 5px;
    font-size: 12px;
}
QLineEdit[invalid="true"] {
    border: 1.5px solid #e55353;
    background-color: #2a1c20;
}
QComboBox QAbstractItemView {
    background-color: #222630;
    color: #eef1f7;
    selection-background-color: #3a6df0;
}
QToolButton#StepBtn {
    background-color: #2e3445;
    color: #e4eaf7;
    border: 1px solid #414a61;
    border-radius: 4px;
    font-size: 9px;
    padding: 0;
}
QToolButton#StepBtn:hover {
    background-color: #3e475e;
    border: 1px solid #596787;
}
QToolButton#StepBtn:pressed {
    background-color: #4e9cff;
    color: #ffffff;
}
QPushButton {
    background-color: #2d3342;
    color: #edf1f8;
    border: 1px solid #3f475c;
    border-radius: 6px;
    padding: 6px 12px;
    font-size: 12px;
}
QPushButton:hover {
    background-color: #3a4256;
}
QPushButton#PrimaryBtn {
    background-color: #3b7be8;
    border: 1px solid #4e90ff;
    color: #ffffff;
    font-weight: 600;
}
QPushButton#PrimaryBtn:hover {
    background-color: #4d8bf2;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #3a4050;
    border-radius: 3px;
}
QSlider::sub-page:horizontal {
    background: #4e9cff;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #ffffff;
    border: 2px solid #4e9cff;
    width: 16px;
    height: 16px;
    margin: -5px 0;
    border-radius: 9px;
}
QCheckBox {
    color: #e4e9f2;
    font-size: 12px;
    spacing: 8px;
}
QScrollArea {
    background: transparent;
    border: none;
}
QScrollBar:vertical {
    background: transparent;
    width: 8px;
    margin: 2px 0;
}
QScrollBar::handle:vertical {
    background: rgba(150, 165, 195, 95);
    border-radius: 4px;
    min-height: 28px;
}
QScrollBar::handle:vertical:hover {
    background: rgba(185, 200, 230, 150);
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
    height: 0px;
}
"""


class SettingsWindow(QWidget):
    """Multi-page settings window with live bilingual UI, baseline/blend mix & imperceptible fade."""

    monitors_updated = Signal()
    hotkeys_applied = Signal()
    adaptive_updated = Signal()
    language_changed = Signal(str)

    def __init__(
        self,
        manager: DisplayManager,
        *,
        input_manager: Optional[InputManager] = None,
        adaptive_scheduler: Optional[AdaptiveScheduler] = None,
        on_hotkeys_changed: Optional[Callable[[HotkeySettings], list[str]]] = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.manager = manager
        self.input_manager = input_manager
        self.adaptive_scheduler = adaptive_scheduler
        self._on_hotkeys_changed = on_hotkeys_changed

        self.setObjectName("SettingsRoot")
        self.setWindowIcon(create_app_icon())
        self.resize(820, 640)
        self.setMinimumSize(700, 520)
        self.setStyleSheet(SETTINGS_STYLESHEET)

        self._outer_layout = QHBoxLayout(self)
        self._outer_layout.setContentsMargins(0, 0, 0, 0)
        self._outer_layout.setSpacing(0)
        self._body_host: Optional[QWidget] = None

        self._build_all_ui(initial_page=0)

    def _build_all_ui(self, initial_page: int = 0) -> None:
        """Build (or rebuild on live language switch) sidebar and all 6 stacked pages."""
        self.setWindowTitle(L("Lumina Control · 设置", "Lumina Control · Settings"))

        if self._body_host is not None:
            self._outer_layout.removeWidget(self._body_host)
            self._body_host.deleteLater()
            self._body_host = None

        body = QWidget()
        body.setStyleSheet("background: transparent;")
        root = QHBoxLayout(body)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Left sidebar
        sidebar = QWidget()
        sidebar.setFixedWidth(188)
        sidebar.setStyleSheet("background-color: #1d2028; border-right: 1px solid #2d313d;")
        side_v = QVBoxLayout(sidebar)
        side_v.setContentsMargins(0, 0, 0, 0)
        side_v.setSpacing(0)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(14, 14, 12, 10)
        brand_row.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(render_logo_pixmap(26))
        logo.setFixedSize(26, 26)
        brand_row.addWidget(logo)
        b_lbl = QLabel("Lumina Control")
        b_lbl.setObjectName("BrandTitle")
        brand_row.addWidget(b_lbl, 1)
        side_v.addLayout(brand_row)

        self.nav = QListWidget()
        self.nav.setObjectName("NavList")
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for label in (
            L("显示器与校准", "Displays & Calibration"),
            L("自动调光与护眼", "Adaptive & Eye Care"),
            L("平滑与通用", "Smooth & General"),
            L("快捷键与扩展", "Hotkeys & Extensions"),
            L("诊断与日志", "Diagnostics & Logs"),
            L("关于与反馈", "About & Feedback"),
        ):
            self.nav.addItem(QListWidgetItem(label))
        side_v.addWidget(self.nav, 1)
        root.addWidget(sidebar)

        # Right stacked pages
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        self._monitors_page = self._build_monitors_page()
        self._adaptive_page = self._build_adaptive_page()
        self._smooth_page = self._build_smooth_page()
        self._hotkeys_page = self._build_hotkeys_page()
        self._diag_page = self._build_diag_page()
        self._about_page = self._build_about_page()

        self.stack.addWidget(self._monitors_page)
        self.stack.addWidget(self._adaptive_page)
        self.stack.addWidget(self._smooth_page)
        self.stack.addWidget(self._hotkeys_page)
        self.stack.addWidget(self._diag_page)
        self.stack.addWidget(self._about_page)

        self._body_host = body
        self._outer_layout.addWidget(body, 1)

        self.nav.currentRowChanged.connect(self._on_nav_changed)
        safe_page = max(0, min(self.nav.count() - 1, initial_page))
        self.nav.setCurrentRow(safe_page)

    def _on_nav_changed(self, idx: int) -> None:
        if idx < 0:
            return
        self.stack.setCurrentIndex(idx)
        if idx == 0:
            self._populate_monitor_cards()
        elif idx == 1:
            self._sync_adaptive_location_fields()
            self._refresh_adaptive_status()
        elif idx == 2:
            self._refresh_autostart_checkbox()
        elif idx == 3:
            self._refresh_provider_list()
            self._validate_hotkeys_live()
        elif idx == 4:
            self._refresh_diagnostics()

    def _make_scroll_page(self, title_text: str) -> tuple[QWidget, QVBoxLayout]:
        """Build a vertically scrollable page with generous right padding so scrollbar never overlaps."""
        wrapper = QWidget()
        outer = QVBoxLayout(wrapper)
        outer.setContentsMargins(18, 16, 12, 16)
        outer.setSpacing(10)

        title = QLabel(title_text)
        title.setObjectName("PageTitle")
        outer.addWidget(title)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        inner = QWidget()
        inner.setStyleSheet("background: transparent;")
        content_layout = QVBoxLayout(inner)
        content_layout.setContentsMargins(0, 0, 18, 0)
        content_layout.setSpacing(12)
        scroll.setWidget(inner)
        outer.addWidget(scroll, 1)
        return wrapper, content_layout

    # ---------------- Page 1: Monitors & Calibration ----------------
    def _build_monitors_page(self) -> QWidget:
        page, layout = self._make_scroll_page(
            L("显示器与平衡亮度校准", "Displays & Brightness Balance Calibration")
        )

        tip = QLabel(
            L(
                "支持自定义重命名、切换驱动方式，以及为不同显卡屏幕设置亮度映射曲线以平衡双屏体感亮度。",
                "Rename monitors, switch control backends, and configure 3-point brightness curves to match perceived brightness across GPUs.",
            )
        )
        tip.setObjectName("Muted")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        rescan_btn = QPushButton(L("重新扫描显示器", "Rescan Displays"))
        rescan_btn.clicked.connect(self._on_rescan_monitors)
        btn_row.addWidget(rescan_btn)

        align_btn = QPushButton(L("全部恢复 100%", "Reset All to 100%"))
        align_btn.clicked.connect(self._on_align_100)
        btn_row.addWidget(align_btn)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        self._mon_cards_container = QVBoxLayout()
        self._mon_cards_container.setSpacing(10)
        layout.addLayout(self._mon_cards_container)
        layout.addStretch(1)
        return page

    def _populate_monitor_cards(self) -> None:
        while self._mon_cards_container.count():
            item = self._mon_cards_container.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        for mon in self.manager.list_monitors(include_hidden=True):
            self._mon_cards_container.addWidget(self._create_monitor_setting_card(mon))

    def _create_monitor_setting_card(self, mon: MonitorInfo) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(8)

        head = QHBoxLayout()
        primary = L(" · 主屏", " · Primary") if mon.is_primary else ""
        name_lbl = QLabel(f"{mon.raw_name}{primary}")
        name_lbl.setObjectName("SectionTitle")
        name_lbl.setWordWrap(True)
        head.addWidget(name_lbl, 1)

        hide_cb = QCheckBox(L("在面板中隐藏", "Hide in Flyout"))
        hide_cb.setChecked(mon.hidden)
        hide_cb.toggled.connect(
            lambda checked, mid=mon.monitor_id: self._update_monitor_hidden(mid, checked)
        )
        head.addWidget(hide_cb)
        v.addLayout(head)

        meta = QLabel(
            f"{L('显卡', 'GPU')}: {mon.gpu_name}\n"
            f"{L('设备', 'Device')}: {mon.device_name}  |  "
            f"{L('相对位置', 'Bounds')}: ({mon.rect.left}, {mon.rect.top}, {mon.rect.width}×{mon.rect.height})  |  "
            f"UID: {mon.uid or '-'}"
        )
        meta.setObjectName("Muted")
        meta.setWordWrap(True)
        v.addWidget(meta)

        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        form.setColumnStretch(1, 1)

        form.addWidget(QLabel(L("显示名称:", "Display Name:")), 0, 0)
        name_edit = QLineEdit(mon.custom_name)
        name_edit.setPlaceholderText(
            L(f"留空则使用默认 ({mon.raw_name})", f"Leave blank for default ({mon.raw_name})")
        )
        name_edit.editingFinished.connect(
            lambda mid=mon.monitor_id, ed=name_edit: self._update_monitor_name(mid, ed.text())
        )
        form.addWidget(name_edit, 0, 1)

        form.addWidget(QLabel(L("控制模式:", "Control Mode:")), 1, 0)
        mode_combo = QComboBox()
        for kind in mon.available_backends:
            mode_combo.addItem(kind.label, kind)
        idx = mode_combo.findData(mon.active_backend)
        if idx >= 0:
            mode_combo.setCurrentIndex(idx)
        mode_combo.currentIndexChanged.connect(
            lambda i, mid=mon.monitor_id, cb=mode_combo: self._update_monitor_backend(mid, cb.itemData(i))
        )
        form.addWidget(mode_combo, 1, 1)
        v.addLayout(form)

        cal_title = QLabel(
            L(
                "平衡亮度映射（滑块 0% / 50% / 100% 对应的实际输出百分比）",
                "Brightness Balance Curve (Actual output % for slider 0% / 50% / 100%)",
            )
        )
        cal_title.setObjectName("Muted")
        cal_title.setWordWrap(True)
        v.addWidget(cal_title)

        cal_grid = QGridLayout()
        cal_grid.setHorizontalSpacing(12)
        cal_grid.setVerticalSpacing(6)

        min_spin = StepperSpinBox()
        min_spin.setRange(0, 90)
        min_spin.setSuffix("%")
        min_spin.setValue(int(round(mon.calibration.min_output)))

        mid_spin = StepperSpinBox()
        mid_spin.setRange(5, 95)
        mid_spin.setSuffix("%")
        mid_spin.setValue(int(round(mon.calibration.mid_output)))

        max_spin = StepperSpinBox()
        max_spin.setRange(10, 100)
        max_spin.setSuffix("%")
        max_spin.setValue(int(round(mon.calibration.max_output)))

        def _apply_cal(mid=mon.monitor_id, s_min=min_spin, s_mid=mid_spin, s_max=max_spin) -> None:
            lo = s_min.value()
            hi = max(lo + 5, s_max.value())
            mid_v = max(lo, min(hi, s_mid.value()))
            cal = MonitorCalibration(min_output=lo, max_output=hi, mid_output=mid_v)
            self.manager.update_monitor_preferences(mid, calibration=cal)
            self.monitors_updated.emit()

        min_spin.valueChanged.connect(lambda _: _apply_cal())
        mid_spin.valueChanged.connect(lambda _: _apply_cal())
        max_spin.valueChanged.connect(lambda _: _apply_cal())

        cal_grid.addWidget(QLabel(L("最低输出", "Min Output")), 0, 0)
        cal_grid.addWidget(QLabel(L("中点 (50%)", "Midpoint (50%)")), 0, 1)
        cal_grid.addWidget(QLabel(L("最高输出", "Max Output")), 0, 2)
        cal_grid.addWidget(min_spin, 1, 0)
        cal_grid.addWidget(mid_spin, 1, 1)
        cal_grid.addWidget(max_spin, 1, 2)

        reset_cal_btn = QPushButton(L("重置曲线", "Reset Curve"))
        reset_cal_btn.clicked.connect(
            lambda _=False, s1=min_spin, s2=mid_spin, s3=max_spin: (
                s1.setValue(0),
                s2.setValue(50),
                s3.setValue(100),
            )
        )
        cal_grid.addWidget(reset_cal_btn, 2, 0, 1, 2)
        cal_grid.setColumnStretch(3, 1)
        v.addLayout(cal_grid)

        return card

    def _update_monitor_name(self, monitor_id: str, text: str) -> None:
        self.manager.update_monitor_preferences(monitor_id, custom_name=text)
        self.monitors_updated.emit()

    def _update_monitor_hidden(self, monitor_id: str, hidden: bool) -> None:
        self.manager.update_monitor_preferences(monitor_id, hidden=hidden)
        self.monitors_updated.emit()

    def _update_monitor_backend(self, monitor_id: str, kind) -> None:
        if isinstance(kind, BackendKind):
            self.manager.switch_backend(monitor_id, kind)
            self.monitors_updated.emit()

    def _on_rescan_monitors(self) -> None:
        self.manager.refresh()
        self._populate_monitor_cards()
        self.monitors_updated.emit()

    def _on_align_100(self) -> None:
        self.manager.set_all_brightness(100, async_dispatch=True, source="settings")

    # ---------------- Page 2: Adaptive Lighting & Eye Care ----------------
    def _build_adaptive_page(self) -> QWidget:
        page, layout = self._make_scroll_page(
            L("科学自适应调光、计划与护眼强度", "Scientific Adaptive Lighting, Schedule & Eye Care")
        )
        ad = self.manager.config.adaptive

        # Card 1: Mode selector + live telemetry status
        c1_frame = QFrame()
        c1_frame.setObjectName("Card")
        c1 = QVBoxLayout(c1_frame)
        c1.setContentsMargins(14, 12, 14, 12)
        c1.setSpacing(10)

        mode_grid = QGridLayout()
        mode_grid.setHorizontalSpacing(10)
        mode_grid.setVerticalSpacing(8)
        mode_grid.setColumnStretch(1, 1)
        mode_grid.addWidget(QLabel(L("运行模式:", "Mode:")), 0, 0)
        self.ad_mode_combo = QComboBox()
        self.ad_mode_combo.addItem(L("手动模式（关闭自动调光）", "Manual (Auto Dimming Off)"), "manual")
        self.ad_mode_combo.addItem(
            L("科学自适应（环境光 + 昼夜节律 + 用眼时长）", "Scientific Adaptive (Ambient + Circadian + Eye Strain)"),
            "scientific",
        )
        self.ad_mode_combo.addItem(
            L("自定义时间计划（按时间点平滑插值）", "Custom 24h Schedule (Smooth Cosine Interpolation)"),
            "schedule",
        )
        m_idx = self.ad_mode_combo.findData(ad.mode)
        if m_idx >= 0:
            self.ad_mode_combo.setCurrentIndex(m_idx)
        self.ad_mode_combo.currentIndexChanged.connect(self._on_adaptive_mode_ui_toggled)
        mode_grid.addWidget(self.ad_mode_combo, 0, 1)
        c1.addLayout(mode_grid)

        cb_row = QVBoxLayout()
        cb_row.setSpacing(6)
        self.ad_ctrl_b_cb = QCheckBox(L("自动调节亮度", "Automatically adjust brightness"))
        self.ad_ctrl_b_cb.setChecked(ad.control_brightness)
        cb_row.addWidget(self.ad_ctrl_b_cb)

        self.ad_ctrl_ec_cb = QCheckBox(
            L(
                "同步启用色温（护眼强度）科学/自动调节（不勾选则保持您手动设定的色温）",
                "Also adjust color temperature (Eye Care) automatically (uncheck to keep manual warmth)",
            )
        )
        self.ad_ctrl_ec_cb.setChecked(ad.control_eye_care)
        cb_row.addWidget(self.ad_ctrl_ec_cb)
        c1.addLayout(cb_row)

        self.ad_live_lbl = QLabel(
            L("点击下方「保存并立即应用」启动自适应引擎。", "Click 'Save & Apply Now' below to activate adaptive control.")
        )
        self.ad_live_lbl.setObjectName("LiveStatus")
        self.ad_live_lbl.setWordWrap(True)
        c1.addWidget(self.ad_live_lbl)

        freq_note = QLabel(
            L(
                "频率说明：本地每 30 秒刷新一次节律与用眼估算；Open-Meteo 气象每 15 分钟请求一次并缓存；自动变化均采用无感超慢缓动。",
                "Cadence: local circadian/usage refreshes every 30s; Open-Meteo weather caches for 15 min; auto changes glide imperceptibly.",
            )
        )
        freq_note.setObjectName("Muted")
        freq_note.setWordWrap(True)
        c1.addWidget(freq_note)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        apply_ad_btn = QPushButton(L("保存并立即应用", "Save & Apply Now"))
        apply_ad_btn.setObjectName("PrimaryBtn")
        apply_ad_btn.clicked.connect(self._save_and_apply_adaptive)
        act_row.addWidget(apply_ad_btn)

        refresh_ad_btn = QPushButton(L("刷新实时估算", "Refresh Estimate"))
        refresh_ad_btn.clicked.connect(lambda: self._refresh_adaptive_status(force_weather=True))
        act_row.addWidget(refresh_ad_btn)

        resume_btn = QPushButton(L("解除手动暂缓", "Clear Override"))
        resume_btn.clicked.connect(self._on_clear_manual_override)
        act_row.addWidget(resume_btn)
        act_row.addStretch(1)
        c1.addLayout(act_row)
        layout.addWidget(c1_frame)

        # Card 2: Personal Baseline & Dry/Wet Blend Ratio
        self.blend_card = QFrame()
        self.blend_card.setObjectName("Card")
        cb_lay = QVBoxLayout(self.blend_card)
        cb_lay.setContentsMargins(14, 12, 14, 12)
        cb_lay.setSpacing(10)

        tb = QLabel(L("个人基底数值与科学应用强度（干湿混合比）", "Personal Baseline & Scientific Blend Ratio (Dry/Wet Mix)"))
        tb.setObjectName("SectionTitle")
        cb_lay.addWidget(tb)

        b_desc = QLabel(
            L(
                "不同显示器硬件发光强度差异很大。您可以先设定日常最舒适的基底亮度与基底护眼强度，"
                "科学自适应将在基底值基础上按「干湿混合比」增减（0% = 保持基底，100% = 完全按科学模型输出）。",
                "Monitor panels vary widely in peak luminance. Set your comfortable hardware baseline, then use the Dry/Wet Blend Ratio "
                "to control how strongly the scientific model modulates around it (0% = baseline only, 100% = full scientific curve).",
            )
        )
        b_desc.setObjectName("Muted")
        b_desc.setWordWrap(True)
        cb_lay.addWidget(b_desc)

        base_grid = QGridLayout()
        base_grid.setHorizontalSpacing(12)
        base_grid.setVerticalSpacing(6)

        self.ad_base_b = StepperSpinBox()
        self.ad_base_b.setRange(5, 100)
        self.ad_base_b.setSuffix("%")
        self.ad_base_b.setValue(ad.base_brightness)

        self.ad_base_ec = StepperSpinBox()
        self.ad_base_ec.setRange(0, 100)
        self.ad_base_ec.setSuffix("%")
        self.ad_base_ec.setValue(ad.base_eye_care)

        cap_btn = QPushButton(L("以当前屏幕设为基底", "Use Current Screen as Baseline"))
        cap_btn.setToolTip(
            L(
                "读取当前所有屏幕的平均亮度与护眼强度，填入左侧基底输入框",
                "Capture current average screen brightness and eye-care strength into baseline fields",
            )
        )
        cap_btn.clicked.connect(self._capture_current_as_baseline)

        base_grid.addWidget(QLabel(L("基底亮度", "Base Brightness")), 0, 0)
        base_grid.addWidget(QLabel(L("基底护眼强度", "Base Eye Care")), 0, 1)
        base_grid.addWidget(self.ad_base_b, 1, 0)
        base_grid.addWidget(self.ad_base_ec, 1, 1)
        base_grid.addWidget(cap_btn, 1, 2)
        base_grid.setColumnStretch(3, 1)
        cb_lay.addLayout(base_grid)

        blend_row = QHBoxLayout()
        blend_row.addWidget(QLabel(L("干湿混合比（应用强度）:", "Dry/Wet Blend Ratio:")))
        self.ad_blend_slider = QSlider(Qt.Orientation.Horizontal)
        self.ad_blend_slider.setRange(0, 100)
        self.ad_blend_slider.setValue(ad.blend_ratio)
        self.ad_blend_val_lbl = QLabel(f"{ad.blend_ratio}%")
        self.ad_blend_val_lbl.setFixedWidth(44)
        self.ad_blend_slider.valueChanged.connect(
            lambda v: self.ad_blend_val_lbl.setText(f"{v}%")
        )
        blend_row.addWidget(self.ad_blend_slider, 1)
        blend_row.addWidget(self.ad_blend_val_lbl)
        cb_lay.addLayout(blend_row)

        bp_row = QHBoxLayout()
        bp_row.setSpacing(8)
        for label, val in (
            (L("仅基底 (0%)", "Baseline (0%)"), 0),
            (L("轻柔微调 (40%)", "Subtle (40%)"), 40),
            (L("均衡推荐 (75%)", "Balanced (75%)"), 75),
            (L("完全科学 (100%)", "Full Sci (100%)"), 100),
        ):
            pbtn = QPushButton(label)
            pbtn.clicked.connect(lambda _=False, v=val: self.ad_blend_slider.setValue(v))
            bp_row.addWidget(pbtn)
        bp_row.addStretch(1)
        cb_lay.addLayout(bp_row)
        layout.addWidget(self.blend_card)

        # Card 3: City center coordinates, ambient light & circadian parameters
        self.sci_card = QFrame()
        self.sci_card.setObjectName("Card")
        c2 = QVBoxLayout(self.sci_card)
        c2.setContentsMargins(14, 12, 14, 12)
        c2.setSpacing(10)

        t2 = QLabel(L("所在城市、环境光与昼夜节律参数", "City, Ambient Light & Circadian Parameters"))
        t2.setObjectName("SectionTitle")
        c2.addWidget(t2)

        city_privacy_note = QLabel(
            L(
                "仅根据您手动输入的城市名查询公开的城市中心坐标，用于计算当地日出日落与天气太阳辐射，绝不采集设备 GPS 或精确定位。",
                "Looks up public city-center coordinates solely from the city name you enter (no device GPS or IP geolocation).",
            )
        )
        city_privacy_note.setObjectName("Muted")
        city_privacy_note.setWordWrap(True)
        c2.addWidget(city_privacy_note)

        loc_grid = QGridLayout()
        loc_grid.setHorizontalSpacing(10)
        loc_grid.setVerticalSpacing(8)
        loc_grid.setColumnStretch(1, 1)

        loc_grid.addWidget(QLabel(L("所在城市:", "City:")), 0, 0)
        city_box = QHBoxLayout()
        self.city_edit = QLineEdit(ad.city_name)
        self.city_edit.setPlaceholderText(L("输入城市名如 北京 / 上海 / Sydney", "e.g. Beijing / Sydney / London"))
        city_box.addWidget(self.city_edit, 1)
        geo_btn = QPushButton(L("搜索城市", "Search City"))
        geo_btn.setToolTip(L("根据城市名查询公开的城市中心经纬度", "Look up public city-center coordinates"))
        geo_btn.clicked.connect(self._on_geocode_city)
        city_box.addWidget(geo_btn)
        loc_grid.addLayout(city_box, 0, 1)

        loc_grid.addWidget(QLabel(L("城市中心坐标:", "City Coordinates:")), 1, 0)
        coord_row = QHBoxLayout()
        self.lat_edit = QLineEdit(f"{ad.latitude:.4f}")
        self.lon_edit = QLineEdit(f"{ad.longitude:.4f}")
        coord_row.addWidget(QLabel(L("纬度", "Lat")))
        coord_row.addWidget(self.lat_edit)
        coord_row.addWidget(QLabel(L("经度", "Lon")))
        coord_row.addWidget(self.lon_edit)
        loc_grid.addLayout(coord_row, 1, 1)

        loc_grid.addWidget(QLabel(L("室内采光环境:", "Room Lighting:")), 2, 0)
        self.room_combo = QComboBox()
        self.room_combo.addItem(L("靠窗明亮（自然光占比高）", "Bright Window (High Daylight)"), "bright_window")
        self.room_combo.addItem(L("普通室内办公/书房（推荐）", "Normal Office / Study (Recommended)"), "normal_indoor")
        self.room_combo.addItem(L("阴面房间 / 常拉窗帘", "Dim Room / Curtains Drawn"), "dim_curtain")
        r_idx = self.room_combo.findData(ad.room_lighting_profile)
        if r_idx >= 0:
            self.room_combo.setCurrentIndex(r_idx)
        loc_grid.addWidget(self.room_combo, 2, 1)

        loc_grid.addWidget(QLabel(L("就寝时间 (HH:MM):", "Bedtime (HH:MM):")), 3, 0)
        self.bedtime_edit = QLineEdit(ad.bedtime_hhmm)
        self.bedtime_edit.setPlaceholderText("23:00")
        loc_grid.addWidget(self.bedtime_edit, 3, 1)
        c2.addLayout(loc_grid)

        self.meteo_cb = QCheckBox(
            L(
                "联网获取 Open-Meteo 全球实时太阳辐射与云量（免费免 Key，断网自动切离线 NOAA 模型）",
                "Fetch live global solar radiation & cloud cover via Open-Meteo (free, no key, offline NOAA fallback)",
            )
        )
        self.meteo_cb.setChecked(ad.use_open_meteo)
        c2.addWidget(self.meteo_cb)

        num_grid = QGridLayout()
        num_grid.setHorizontalSpacing(12)
        num_grid.setVerticalSpacing(8)

        self.ad_min_b = StepperSpinBox()
        self.ad_min_b.setRange(5, 80)
        self.ad_min_b.setSuffix("%")
        self.ad_min_b.setValue(ad.min_brightness)

        self.ad_max_b = StepperSpinBox()
        self.ad_max_b.setRange(30, 100)
        self.ad_max_b.setSuffix("%")
        self.ad_max_b.setValue(ad.max_brightness)

        self.ad_day_ec = StepperSpinBox()
        self.ad_day_ec.setRange(0, 80)
        self.ad_day_ec.setSuffix("%")
        self.ad_day_ec.setValue(ad.day_eye_care)

        self.ad_eve_ec = StepperSpinBox()
        self.ad_eve_ec.setRange(10, 100)
        self.ad_eve_ec.setSuffix("%")
        self.ad_eve_ec.setValue(ad.evening_eye_care)

        num_grid.addWidget(QLabel(L("自动最低亮度", "Auto Min Brightness")), 0, 0)
        num_grid.addWidget(QLabel(L("自动最高亮度", "Auto Max Brightness")), 0, 1)
        num_grid.addWidget(self.ad_min_b, 1, 0)
        num_grid.addWidget(self.ad_max_b, 1, 1)

        num_grid.addWidget(QLabel(L("日间护眼强度 (0%=6500K)", "Daytime Eye Care (0%=6500K)")), 2, 0)
        num_grid.addWidget(QLabel(L("睡前护眼强度 (推荐75-85%)", "Evening Eye Care (Rec. 75–85%)")), 2, 1)
        num_grid.addWidget(self.ad_day_ec, 3, 0)
        num_grid.addWidget(self.ad_eve_ec, 3, 1)
        num_grid.setColumnStretch(2, 1)
        c2.addLayout(num_grid)
        layout.addWidget(self.sci_card)

        # Card 4: Fatigue Mitigation & 20-20-20 Reminder
        c3_frame = QFrame()
        c3_frame.setObjectName("Card")
        c3 = QVBoxLayout(c3_frame)
        c3.setContentsMargins(14, 12, 14, 12)
        c3.setSpacing(8)

        t3 = QLabel(L("持续用眼视疲劳保护 & 手动接管", "Continuous Screen Fatigue Protection & Manual Override"))
        t3.setObjectName("SectionTitle")
        c3.addWidget(t3)

        self.fatigue_cb = QCheckBox(
            L(
                "启用连续用眼温和降亮与额外暖色保护（离开电脑 3 分钟自动重置计时）",
                "Gentle dimming & extra warmth after prolonged screen use (resets after 3 min idle)",
            )
        )
        self.fatigue_cb.setChecked(ad.enable_fatigue_mitigation)
        c3.addWidget(self.fatigue_cb)

        fat_grid = QGridLayout()
        fat_grid.setHorizontalSpacing(12)
        fat_grid.setVerticalSpacing(6)

        min_unit = L("分", "m")
        self.fat_onset = StepperSpinBox()
        self.fat_onset.setRange(15, 180)
        self.fat_onset.setSuffix(min_unit)
        self.fat_onset.setValue(ad.fatigue_onset_minutes)

        self.fat_dim = StepperSpinBox()
        self.fat_dim.setRange(0, 30)
        self.fat_dim.setSuffix("%")
        self.fat_dim.setValue(ad.fatigue_max_dim_percent)

        self.override_spin = StepperSpinBox()
        self.override_spin.setRange(5, 180)
        self.override_spin.setSuffix(min_unit)
        self.override_spin.setValue(ad.manual_override_minutes)

        fat_grid.addWidget(QLabel(L("触发用眼时长", "Onset Time")), 0, 0)
        fat_grid.addWidget(QLabel(L("最大柔和降亮", "Max Gentle Dim")), 0, 1)
        fat_grid.addWidget(QLabel(L("手动调光暂缓自动", "Manual Override Pause")), 0, 2)
        fat_grid.addWidget(self.fat_onset, 1, 0)
        fat_grid.addWidget(self.fat_dim, 1, 1)
        fat_grid.addWidget(self.override_spin, 1, 2)
        fat_grid.setColumnStretch(3, 1)
        c3.addLayout(fat_grid)

        rem_row = QHBoxLayout()
        self.break_cb = QCheckBox(
            L("开启 20-20-20 护眼轻提醒（8秒气泡）间隔:", "20-20-20 Eye Break Toast (8s) Interval:")
        )
        self.break_cb.setChecked(ad.enable_break_reminder)
        rem_row.addWidget(self.break_cb)
        self.break_spin = StepperSpinBox()
        self.break_spin.setRange(10, 90)
        self.break_spin.setSuffix(min_unit)
        self.break_spin.setValue(ad.break_interval_minutes)
        rem_row.addWidget(self.break_spin)
        rem_row.addStretch(1)
        c3.addLayout(rem_row)
        layout.addWidget(c3_frame)

        # Card 5: Custom Schedule Editor
        self.sched_card = QFrame()
        self.sched_card.setObjectName("Card")
        c4 = QVBoxLayout(self.sched_card)
        c4.setContentsMargins(14, 12, 14, 12)
        c4.setSpacing(8)

        t4 = QLabel(L("自定义时间计划表（时间点之间自动余弦平滑过渡）", "Custom Schedule Table (Smooth Cosine Interpolation)"))
        t4.setObjectName("SectionTitle")
        c4.addWidget(t4)

        self.sched_table = QTableWidget(0, 3)
        self.sched_table.setHorizontalHeaderLabels(
            [
                L("时间 (HH:MM)", "Time (HH:MM)"),
                L("目标亮度 (%)", "Brightness (%)"),
                L("护眼强度 (%)", "Eye Care (%)"),
            ]
        )
        self.sched_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.sched_table.setMinimumHeight(165)
        self._load_schedule_table(ad.schedule)
        c4.addWidget(self.sched_table)

        sbtn_row = QHBoxLayout()
        add_pt_btn = QPushButton(L("添加时间点", "Add Keyframe"))
        add_pt_btn.clicked.connect(self._on_add_schedule_row)
        sbtn_row.addWidget(add_pt_btn)

        del_pt_btn = QPushButton(L("删除选中行", "Remove Selected"))
        del_pt_btn.clicked.connect(self._on_del_schedule_row)
        sbtn_row.addWidget(del_pt_btn)

        rst_pt_btn = QPushButton(L("恢复默认计划", "Restore Defaults"))
        rst_pt_btn.clicked.connect(lambda: self._load_schedule_table(default_schedule_points()))
        sbtn_row.addWidget(rst_pt_btn)
        sbtn_row.addStretch(1)
        c4.addLayout(sbtn_row)
        layout.addWidget(self.sched_card)

        # Card 6: Authoritative references
        ref_card = QFrame()
        ref_card.setObjectName("Card")
        rc = QVBoxLayout(ref_card)
        rc.setContentsMargins(14, 12, 14, 12)
        rc.setSpacing(6)
        rt = QLabel(L("权威研究与国际标准依据", "Scientific References & Standards"))
        rt.setObjectName("SectionTitle")
        rc.addWidget(rt)
        ref_text = QLabel(
            L(
                "1. 环境光亮度模型：Silverstein & Merrifield (1988, SPIE) 幂函数自适应模型 L = k·E^c (c≈0.35)，结合 ISO 9241-303:2011 办公室 500 lx 参考照度标准。\n"
                "2. 昼夜节律与护眼色温：Brown et al. (2022, PLOS Biology) 专家共识与 CIE S 026:2018 / ISO/TR 9241-610:2022（日间 ≥250 lx melanopic EDI；睡前 ≥3 小时压低至 ≤10 lx melanopic EDI，平滑暖化色温抑制蓝光对褪黑素的抑制）。\n"
                "3. 连续用眼视疲劳保护：Sheppard & Wolffsohn (2018, BMJ Open Ophthalmology) 数字视疲劳综述与 20-20-20 远眺护眼临床研究。",
                "1. Ambient Luminance Model: Silverstein & Merrifield (1988, SPIE) power-function adaptation L = k·E^c (c≈0.35), aligned with ISO 9241-303:2011 (500 lx office reference).\n"
                "2. Circadian Rhythm & Warmth: Brown et al. (2022, PLOS Biology) consensus & CIE S 026:2018 / ISO/TR 9241-610:2022 (daytime ≥250 lx melanopic EDI; ≥3h pre-sleep ≤10 lx melanopic EDI).\n"
                "3. Digital Eye Strain Mitigation: Sheppard & Wolffsohn (2018, BMJ Open Ophthalmology) review & 20-20-20 clinical recommendations.",
            )
        )
        ref_text.setObjectName("Muted")
        ref_text.setWordWrap(True)
        rc.addWidget(ref_text)
        layout.addWidget(ref_card)

        layout.addStretch(1)
        self._on_adaptive_mode_ui_toggled()
        return page

    def _sync_adaptive_location_fields(self) -> None:
        ad = self.manager.config.adaptive
        self.city_edit.setText(ad.city_name)
        self.lat_edit.setText(f"{ad.latitude:.4f}")
        self.lon_edit.setText(f"{ad.longitude:.4f}")
        self.ad_base_b.setValue(ad.base_brightness)
        self.ad_base_ec.setValue(ad.base_eye_care)
        self.ad_blend_slider.setValue(ad.blend_ratio)
        self.ad_blend_val_lbl.setText(f"{ad.blend_ratio}%")
        self.ad_ctrl_b_cb.setChecked(ad.control_brightness)
        self.ad_ctrl_ec_cb.setChecked(ad.control_eye_care)

    def _capture_current_as_baseline(self) -> None:
        cur_b = max(5, min(100, self.manager.average_brightness()))
        cur_ec = max(0, min(100, self.manager.eye_care_strength))
        self.ad_base_b.setValue(cur_b)
        self.ad_base_ec.setValue(cur_ec)

    def _load_schedule_table(self, points: list[SchedulePoint]) -> None:
        self.sched_table.setRowCount(0)
        for pt in points:
            r = self.sched_table.rowCount()
            self.sched_table.insertRow(r)
            self.sched_table.setItem(r, 0, QTableWidgetItem(pt.time_hhmm))
            self.sched_table.setItem(r, 1, QTableWidgetItem(str(pt.brightness)))
            self.sched_table.setItem(r, 2, QTableWidgetItem(str(pt.eye_care)))

    def _on_add_schedule_row(self) -> None:
        r = self.sched_table.rowCount()
        self.sched_table.insertRow(r)
        self.sched_table.setItem(r, 0, QTableWidgetItem("12:00"))
        self.sched_table.setItem(r, 1, QTableWidgetItem("80"))
        self.sched_table.setItem(r, 2, QTableWidgetItem("10"))

    def _on_del_schedule_row(self) -> None:
        row = self.sched_table.currentRow()
        if row >= 0 and self.sched_table.rowCount() > 1:
            self.sched_table.removeRow(row)

    def _on_adaptive_mode_ui_toggled(self) -> None:
        mode = self.ad_mode_combo.currentData()
        self.blend_card.setVisible(mode != "schedule")
        self.sci_card.setVisible(mode != "schedule")
        self.sched_card.setVisible(mode == "schedule")

    def _on_geocode_city(self) -> None:
        city = self.city_edit.text().strip()
        if not city or self.adaptive_scheduler is None:
            return
        res = self.adaptive_scheduler.weather_client.geocode_city(city)
        if res is None:
            QMessageBox.warning(
                self,
                L("搜索失败", "Search Failed"),
                L(
                    f"未能查到「{city}」，请检查网络或尝试英文城市名（如 Beijing / Sydney）。",
                    f"Could not find '{city}'. Check network or try another spelling (e.g. Beijing / Sydney).",
                ),
            )
            return
        label, lat, lon = res
        self.city_edit.setText(label)
        self.lat_edit.setText(f"{lat:.4f}")
        self.lon_edit.setText(f"{lon:.4f}")
        QMessageBox.information(
            self,
            L("城市中心定位成功", "City Coordinates Found"),
            L(
                f"已匹配城市：{label}\n中心坐标：纬度 {lat:.4f}，经度 {lon:.4f}\n\n请点击上方「保存并立即应用」生效。",
                f"Matched city: {label}\nCenter coordinates: Lat {lat:.4f}, Lon {lon:.4f}\n\nClick 'Save & Apply Now' to activate.",
            ),
        )

    def _save_and_apply_adaptive(self) -> None:
        ad = self.manager.config.adaptive
        ad.mode = str(self.ad_mode_combo.currentData() or "manual")
        ad.control_brightness = self.ad_ctrl_b_cb.isChecked()
        ad.control_eye_care = self.ad_ctrl_ec_cb.isChecked()
        ad.base_brightness = self.ad_base_b.value()
        ad.base_eye_care = self.ad_base_ec.value()
        ad.blend_ratio = self.ad_blend_slider.value()
        ad.city_name = self.city_edit.text().strip() or L("北京", "Beijing")
        try:
            lat = round(max(-90.0, min(90.0, float(self.lat_edit.text().strip()))), 4)
            lon = round(max(-180.0, min(180.0, float(self.lon_edit.text().strip()))), 4)
            ad.latitude = lat
            ad.longitude = lon
            self.lat_edit.setText(f"{lat:.4f}")
            self.lon_edit.setText(f"{lon:.4f}")
        except ValueError:
            QMessageBox.warning(
                self,
                L("经纬度格式错误", "Invalid Coordinates"),
                L("请输入有效的数字纬度与经度。", "Please enter valid numeric latitude and longitude."),
            )
            return
        ad.first_run_city_prompted = True

        bed = self.bedtime_edit.text().strip()
        if parse_hhmm_to_minutes(bed) is None:
            QMessageBox.warning(
                self,
                L("就寝时间格式错误", "Invalid Bedtime Format"),
                L("请按 HH:MM 格式输入就寝时间（例如 23:00）。", "Please enter bedtime in HH:MM format (e.g. 23:00)."),
            )
            return
        ad.bedtime_hhmm = bed

        ad.room_lighting_profile = str(self.room_combo.currentData() or "normal_indoor")
        ad.use_open_meteo = self.meteo_cb.isChecked()
        ad.min_brightness = self.ad_min_b.value()
        ad.max_brightness = max(ad.min_brightness + 5, self.ad_max_b.value())
        ad.day_eye_care = self.ad_day_ec.value()
        ad.evening_eye_care = self.ad_eve_ec.value()
        ad.enable_fatigue_mitigation = self.fatigue_cb.isChecked()
        ad.fatigue_onset_minutes = self.fat_onset.value()
        ad.fatigue_max_dim_percent = self.fat_dim.value()
        ad.manual_override_minutes = self.override_spin.value()
        ad.enable_break_reminder = self.break_cb.isChecked()
        ad.break_interval_minutes = self.break_spin.value()

        new_sched: list[SchedulePoint] = []
        for r in range(self.sched_table.rowCount()):
            t_item = self.sched_table.item(r, 0)
            b_item = self.sched_table.item(r, 1)
            e_item = self.sched_table.item(r, 2)
            t_str = t_item.text().strip() if t_item else ""
            if parse_hhmm_to_minutes(t_str) is None:
                continue
            try:
                b_val = max(0, min(100, int(b_item.text().strip()))) if b_item else 70
                e_val = max(0, min(100, int(e_item.text().strip()))) if e_item else 0
            except ValueError:
                continue
            new_sched.append(SchedulePoint(t_str, b_val, e_val))
        if new_sched:
            ad.schedule = new_sched

        self.manager.config_store.save()
        if self.adaptive_scheduler is not None:
            self.adaptive_scheduler.clear_manual_overrides()
        self._refresh_adaptive_status(force_weather=True)
        self.adaptive_updated.emit()

    def _on_clear_manual_override(self) -> None:
        if self.adaptive_scheduler is not None:
            self.adaptive_scheduler.clear_manual_overrides()
        self._refresh_adaptive_status()
        self.adaptive_updated.emit()

    def _refresh_adaptive_status(self, *, force_weather: bool = False) -> None:
        if self.adaptive_scheduler is None:
            self.ad_live_lbl.setText(L("自适应调度器未初始化。", "Adaptive scheduler not initialized."))
            return
        decision = self.adaptive_scheduler.evaluate_once(force_weather=force_weather)
        rem = self.adaptive_scheduler.override_remaining_minutes()
        override_note = (
            L(
                f"\n当前处于手动接管暂缓期（剩余约 {rem} 分钟）",
                f"\nManual override active (~{rem} min remaining)",
            )
            if rem > 0
            else ""
        )
        mode_tag = {
            "manual": L(
                "当前处于手动模式（以下为科学参考估算值，未自动接管）",
                "Manual Mode (live scientific preview only, not auto-applied)",
            ),
            "scientific": L("科学自适应运行中", "Scientific Adaptive Active"),
            "schedule": L("自定义计划运行中", "Custom Schedule Active"),
        }.get(self.manager.config.adaptive.mode, "")
        self.ad_live_lbl.setText(f"[{mode_tag}]\n{decision.summary}{override_note}")

    # ---------------- Page 3: Smooth Transitions, Imperceptible Fade & General ----------------
    def _build_smooth_page(self) -> QWidget:
        page, layout = self._make_scroll_page(
            L("平滑过渡、语言与开机自启", "Smooth Transitions, Language & General")
        )
        tr = self.manager.config.transition

        # Card 1: Interactive + Adaptive Imperceptible Transitions
        card1 = QFrame()
        card1.setObjectName("Card")
        c1 = QVBoxLayout(card1)
        c1.setContentsMargins(14, 12, 14, 12)
        c1.setSpacing(10)

        t1 = QLabel(L("手动调光非线性平滑过渡", "Interactive Smooth Transition (Manual Sliders & Hotkeys)"))
        t1.setObjectName("SectionTitle")
        c1.addWidget(t1)

        desc1 = QLabel(
            L(
                "采用指数缓出（Ease-Out）曲线：手动拖动或按快捷键时快速响应保持跟手感，接近目标亮度或色温时柔和收尾。",
                "Exponential ease-out curve keeps sliders and hotkeys crisp while softly decelerating into the target level.",
            )
        )
        desc1.setObjectName("Muted")
        desc1.setWordWrap(True)
        c1.addWidget(desc1)

        self.smooth_cb = QCheckBox(L("启用非线性平滑过渡", "Enable smooth non-linear transitions"))
        self.smooth_cb.setChecked(tr.enabled)
        self.smooth_cb.toggled.connect(self._on_transition_changed)
        c1.addWidget(self.smooth_cb)

        tau_row = QHBoxLayout()
        tau_row.addWidget(QLabel(L("手动平滑时间常数:", "Manual Smoothing Time:")))
        self.tau_slider = QSlider(Qt.Orientation.Horizontal)
        self.tau_slider.setRange(40, 260)
        self.tau_slider.setValue(int(round(tr.time_constant_sec * 1000)))
        self.tau_val_lbl = QLabel(f"{int(round(tr.time_constant_sec * 1000))} ms")
        self.tau_val_lbl.setFixedWidth(56)
        self.tau_slider.valueChanged.connect(self._on_transition_changed)
        tau_row.addWidget(self.tau_slider, 1)
        tau_row.addWidget(self.tau_val_lbl)
        c1.addLayout(tau_row)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        for label, ms in (
            (L("灵敏 (75ms)", "Snappy (75ms)"), 75),
            (L("均衡 (120ms)", "Balanced (120ms)"), 120),
            (L("柔和 (190ms)", "Soft (190ms)"), 190),
        ):
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, v=ms: self.tau_slider.setValue(v))
            preset_row.addWidget(b)
        preset_row.addStretch(1)
        c1.addLayout(preset_row)

        ddc_row = QHBoxLayout()
        ddc_row.addWidget(QLabel(L("硬件 DDC/CI 刷新间隔:", "Hardware DDC/CI Write Interval:")))
        self.ddc_combo = QComboBox()
        self.ddc_combo.addItem(L("极快 (25 ms)", "Fastest (25 ms)"), 25)
        self.ddc_combo.addItem(L("流畅推荐 (38 ms)", "Fluid Recommended (38 ms)"), 38)
        self.ddc_combo.addItem(L("平稳防闪烁 (65 ms)", "Anti-Flicker (65 ms)"), 65)
        self.ddc_combo.addItem(L("保守兼容 (100 ms)", "Conservative (100 ms)"), 100)
        best_idx = 1
        for i in range(self.ddc_combo.count()):
            if self.ddc_combo.itemData(i) == tr.ddc_interval_ms:
                best_idx = i
                break
        self.ddc_combo.setCurrentIndex(best_idx)
        self.ddc_combo.currentIndexChanged.connect(self._on_transition_changed)
        ddc_row.addWidget(self.ddc_combo)
        ddc_row.addStretch(1)
        c1.addLayout(ddc_row)
        layout.addWidget(card1)

        # Card 1B: Imperceptible Adaptive Fade Speed
        card_fade = QFrame()
        card_fade.setObjectName("Card")
        cf = QVBoxLayout(card_fade)
        cf.setContentsMargins(14, 12, 14, 12)
        cf.setSpacing(10)

        tf = QLabel(L("科学/自动调光无感缓动速度", "Imperceptible Adaptive Glide Speed"))
        tf.setObjectName("SectionTitle")
        cf.addWidget(tf)

        df = QLabel(
            L(
                "限制科学自适应与时间计划自动调光时的最大变化速率，让亮度与色温在注视屏幕时如自然光般缓慢滑移、避免阶梯感；手动拖动滑块和快捷键不受限。",
                "Caps the max slew rate during automatic/scientific brightness & warmth changes so your eyes adapt seamlessly without visible steps. Manual controls stay instant.",
            )
        )
        df.setObjectName("Muted")
        df.setWordWrap(True)
        cf.addWidget(df)

        fade_row = QHBoxLayout()
        fade_row.addWidget(QLabel(L("自动最大变化速率:", "Max Auto Glide Rate:")))
        self.ad_fade_slider = QSlider(Qt.Orientation.Horizontal)
        self.ad_fade_slider.setRange(5, 100)  # 0.5 %/s .. 10.0 %/s
        fade_tenths = max(5, min(100, int(round(tr.adaptive_fade_rate * 10))))
        self.ad_fade_slider.setValue(fade_tenths)
        self.ad_fade_lbl = QLabel(f"{fade_tenths / 10.0:.1f} %/s")
        self.ad_fade_lbl.setFixedWidth(64)
        self.ad_fade_slider.valueChanged.connect(self._on_transition_changed)
        fade_row.addWidget(self.ad_fade_slider, 1)
        fade_row.addWidget(self.ad_fade_lbl)
        cf.addLayout(fade_row)

        fp_row = QHBoxLayout()
        fp_row.setSpacing(8)
        for label, tenths in (
            (L("极柔无感 (0.8%/s)", "Ultra-Gentle (0.8%/s)"), 8),
            (L("无感推荐 (1.2%/s)", "Imperceptible (1.2%/s)"), 12),
            (L("温和过渡 (3.0%/s)", "Moderate (3.0%/s)"), 30),
            (L("快速响应 (8.0%/s)", "Brisk (8.0%/s)"), 80),
        ):
            fb = QPushButton(label)
            fb.clicked.connect(lambda _=False, v=tenths: self.ad_fade_slider.setValue(v))
            fp_row.addWidget(fb)
        fp_row.addStretch(1)
        cf.addLayout(fp_row)
        layout.addWidget(card_fade)

        # Card 2: Language, Autostart & Panel Pin
        card2 = QFrame()
        card2.setObjectName("Card")
        c2 = QVBoxLayout(card2)
        c2.setContentsMargins(14, 12, 14, 12)
        c2.setSpacing(10)
        t2 = QLabel(L("语言与系统集成", "Language & System Integration"))
        t2.setObjectName("SectionTitle")
        c2.addWidget(t2)

        lang_row = QHBoxLayout()
        lang_row.addWidget(QLabel(L("界面语言 / Language:", "Language / 界面语言:")))
        self.lang_combo = QComboBox()
        self.lang_combo.addItem("简体中文（默认）", LANG_ZH)
        self.lang_combo.addItem("English", LANG_EN)
        l_idx = self.lang_combo.findData(get_language())
        if l_idx >= 0:
            self.lang_combo.setCurrentIndex(l_idx)
        self.lang_combo.currentIndexChanged.connect(self._on_language_selected)
        lang_row.addWidget(self.lang_combo)
        lang_row.addStretch(1)
        c2.addLayout(lang_row)

        self.autostart_cb = QCheckBox(
            L(
                "开机自动启动（登录 Windows 后静默驻留系统托盘，无需管理员权限）",
                "Launch on Windows startup (minimized to system tray, no admin rights needed)",
            )
        )
        self._refresh_autostart_checkbox()
        self.autostart_cb.toggled.connect(self._on_autostart_toggled)
        c2.addWidget(self.autostart_cb)

        self.autostart_status = QLabel("")
        self.autostart_status.setObjectName("Muted")
        c2.addWidget(self.autostart_status)

        self.pin_cb = QCheckBox(
            L(
                "固定调光面板（点击屏幕其他区域时不自动收起）",
                "Pin dimming flyout (do not auto-hide when clicking elsewhere)",
            )
        )
        self.pin_cb.setChecked(self.manager.config.pin_panel)
        self.pin_cb.toggled.connect(self._on_pin_changed)
        c2.addWidget(self.pin_cb)
        layout.addWidget(card2)

        layout.addStretch(1)
        return page

    def _on_language_selected(self) -> None:
        new_lang = str(self.lang_combo.currentData() or LANG_ZH)
        if new_lang == get_language():
            return
        self.manager.config.language = new_lang
        self.manager.config_store.save()
        set_language(new_lang)
        cur_page = self.nav.currentRow()
        self._build_all_ui(initial_page=cur_page)
        self.language_changed.emit(new_lang)

    def _refresh_autostart_checkbox(self) -> None:
        self.autostart_cb.blockSignals(True)
        try:
            self.autostart_cb.setChecked(is_autostart_enabled())
        finally:
            self.autostart_cb.blockSignals(False)

    def _on_autostart_toggled(self, checked: bool) -> None:
        ok = set_autostart_enabled(checked)
        if ok:
            self.autostart_status.setObjectName("SuccessText")
            self.autostart_status.setText(
                L("✓ 已开启开机自启（静默托盘运行）。", "✓ Startup launch enabled (minimized to tray).")
                if checked
                else L("✓ 已关闭开机自启。", "✓ Startup launch disabled.")
            )
        else:
            self.autostart_status.setObjectName("ErrorText")
            self.autostart_status.setText(
                L("写入当前用户启动项失败，请检查安全软件拦截。", "Failed to update HKCU startup registry entry.")
            )
            self._refresh_autostart_checkbox()
        self.autostart_status.style().unpolish(self.autostart_status)
        self.autostart_status.style().polish(self.autostart_status)

    def _on_transition_changed(self) -> None:
        ms = self.tau_slider.value()
        self.tau_val_lbl.setText(f"{ms} ms")
        ddc_ms = int(self.ddc_combo.currentData() or 38)
        fade_rate = self.ad_fade_slider.value() / 10.0
        self.ad_fade_lbl.setText(f"{fade_rate:.1f} %/s")
        self.manager.update_transition_settings(
            enabled=self.smooth_cb.isChecked(),
            time_constant_sec=ms / 1000.0,
            ddc_interval_ms=ddc_ms,
            adaptive_fade_rate=fade_rate,
        )

    def _on_pin_changed(self, checked: bool) -> None:
        self.manager.config.pin_panel = checked
        self.manager.config_store.save()

    # ---------------- Page 4: Hotkeys, Tray Wheel & Extensible Plugins ----------------
    def _build_hotkeys_page(self) -> QWidget:
        page, layout = self._make_scroll_page(
            L("快捷键、托盘滚轮与生态扩展接口", "Hotkeys, Tray Wheel & Extensible Plugins")
        )
        hk = self.manager.config.hotkeys

        card = QFrame()
        card.setObjectName("Card")
        c = QVBoxLayout(card)
        c.setContentsMargins(14, 12, 14, 12)
        c.setSpacing(10)

        self.hk_enable_cb = QCheckBox(
            L("启用全局快捷键（支持长按连续平滑调光）", "Enable global hotkeys (hold key for continuous dimming)")
        )
        self.hk_enable_cb.setChecked(hk.enabled)
        c.addWidget(self.hk_enable_cb)

        self.hk_up_edit = HotkeyCaptureEdit(hk.brightness_up)
        self.hk_down_edit = HotkeyCaptureEdit(hk.brightness_down)
        self.hk_toggle_edit = HotkeyCaptureEdit(hk.toggle_panel)

        self._hk_edits = {
            L("增加亮度", "Brightness Up"): self.hk_up_edit,
            L("降低亮度", "Brightness Down"): self.hk_down_edit,
            L("显示/隐藏面板", "Toggle Panel"): self.hk_toggle_edit,
        }

        hk_grid = QGridLayout()
        hk_grid.setHorizontalSpacing(10)
        hk_grid.setVerticalSpacing(8)
        hk_grid.setColumnStretch(1, 1)
        for row_idx, (label, edit) in enumerate(self._hk_edits.items()):
            hk_grid.addWidget(QLabel(f"{label}:"), row_idx, 0)
            hk_grid.addWidget(edit, row_idx, 1)
            edit.hotkey_changed.connect(lambda _v: self._validate_hotkeys_live())
        c.addLayout(hk_grid)

        hint = QLabel(
            L(
                "点击输入框后直接按下键盘组合键即可录制（Backspace 清空禁用，Esc 取消）。"
                "呼出面板后可用方向键 ←/→ 按物理位置选屏、0/1-9 直选、↑/↓ 调亮度。",
                "Click a field and press your desired key combination (Backspace clears, Esc cancels). "
                "When the flyout is open, use ←/→ for spatial selection, 0/1–9 direct pick, and ↑/↓ to dim.",
            )
        )
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        c.addWidget(hint)

        opt_grid = QGridLayout()
        opt_grid.setHorizontalSpacing(10)
        opt_grid.setVerticalSpacing(8)

        opt_grid.addWidget(QLabel(L("快捷键步进:", "Hotkey Step:")), 0, 0)
        self.hk_step_spin = StepperSpinBox()
        self.hk_step_spin.setRange(1, 25)
        self.hk_step_spin.setSuffix("%")
        self.hk_step_spin.setValue(hk.step_percent)
        opt_grid.addWidget(self.hk_step_spin, 0, 1)

        self.wheel_cb = QCheckBox(L("托盘图标悬停滚轮调光（步进）:", "Tray icon hover scroll dimming (step):"))
        self.wheel_cb.setChecked(hk.tray_wheel_enabled)
        opt_grid.addWidget(self.wheel_cb, 1, 0)
        self.wheel_step_spin = StepperSpinBox()
        self.wheel_step_spin.setRange(1, 25)
        self.wheel_step_spin.setSuffix("%")
        self.wheel_step_spin.setValue(hk.tray_wheel_step)
        opt_grid.addWidget(self.wheel_step_spin, 1, 1)
        opt_grid.setColumnStretch(2, 1)
        c.addLayout(opt_grid)

        wheel_tip = QLabel(
            L(
                "提示：若图标被 Windows 11 折叠在任务栏「^」抽屉中，将其拖出固定到任务栏即可直接悬停滚轮调光。",
                "Tip: If Windows 11 hides the tray icon inside the '^' overflow menu, drag it onto the taskbar to scroll directly over it.",
            )
        )
        wheel_tip.setObjectName("Muted")
        wheel_tip.setWordWrap(True)
        c.addWidget(wheel_tip)

        self.osd_cb = QCheckBox(
            L("快捷键或滚轮调光时显示屏幕底部悬浮 OSD 亮度条", "Show floating bottom-center OSD pill on hotkey/wheel dimming")
        )
        self.osd_cb.setChecked(hk.show_osd)
        c.addWidget(self.osd_cb)

        self.hk_status_lbl = QLabel("")
        self.hk_status_lbl.setObjectName("Muted")
        self.hk_status_lbl.setWordWrap(True)
        c.addWidget(self.hk_status_lbl)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        reset_hk_btn = QPushButton(L("恢复默认快捷键", "Restore Default Hotkeys"))
        reset_hk_btn.clicked.connect(self._reset_default_hotkeys)
        btn_row.addWidget(reset_hk_btn)

        btn_row.addStretch(1)
        self.apply_hk_btn = QPushButton(L("应用并保存快捷键", "Apply & Save Hotkeys"))
        self.apply_hk_btn.setObjectName("PrimaryBtn")
        self.apply_hk_btn.clicked.connect(self._apply_hotkey_settings)
        btn_row.addWidget(self.apply_hk_btn)
        c.addLayout(btn_row)
        layout.addWidget(card)

        ext_card = QFrame()
        ext_card.setObjectName("Card")
        ec = QVBoxLayout(ext_card)
        ec.setContentsMargins(14, 12, 14, 12)
        ec.setSpacing(6)
        et = QLabel(
            L(
                "已注册输入、智能家居与健康视觉扩展接口（面向未来开发 / PR）",
                "Registered Input, Smart Home & Vision Wellness Extension Interfaces (PR-Ready)",
            )
        )
        et.setObjectName("SectionTitle")
        ec.addWidget(et)
        self.providers_box = QVBoxLayout()
        self.providers_box.setSpacing(6)
        ec.addLayout(self.providers_box)
        layout.addWidget(ext_card)

        layout.addStretch(1)
        return page

    def _validate_hotkeys_live(self) -> bool:
        bindings = {label: edit.hotkey() for label, edit in self._hk_edits.items()}
        errors = find_hotkey_conflicts(bindings)
        for label, edit in self._hk_edits.items():
            edit.set_invalid(label in errors)

        if errors:
            lines = [f"• {lbl}: {msg}" for lbl, msg in errors.items()]
            self.hk_status_lbl.setObjectName("ErrorText")
            self.hk_status_lbl.setText(
                L("快捷键校验未通过：\n", "Shortcut validation failed:\n") + "\n".join(lines)
            )
            self.hk_status_lbl.style().unpolish(self.hk_status_lbl)
            self.hk_status_lbl.style().polish(self.hk_status_lbl)
            self.apply_hk_btn.setEnabled(False)
            return False

        self.hk_status_lbl.setObjectName("Muted")
        self.hk_status_lbl.setText("")
        self.hk_status_lbl.style().unpolish(self.hk_status_lbl)
        self.hk_status_lbl.style().polish(self.hk_status_lbl)
        self.apply_hk_btn.setEnabled(True)
        return True

    def _reset_default_hotkeys(self) -> None:
        defaults = HotkeySettings()
        self.hk_enable_cb.setChecked(defaults.enabled)
        self.hk_up_edit.set_hotkey(defaults.brightness_up)
        self.hk_down_edit.set_hotkey(defaults.brightness_down)
        self.hk_toggle_edit.set_hotkey(defaults.toggle_panel)
        self.hk_step_spin.setValue(defaults.step_percent)
        self.wheel_cb.setChecked(defaults.tray_wheel_enabled)
        self.wheel_step_spin.setValue(defaults.tray_wheel_step)
        self.osd_cb.setChecked(defaults.show_osd)
        self._apply_hotkey_settings()

    def _apply_hotkey_settings(self) -> None:
        if not self._validate_hotkeys_live():
            return

        hk = self.manager.config.hotkeys
        hk.enabled = self.hk_enable_cb.isChecked()
        hk.brightness_up = self.hk_up_edit.hotkey()
        hk.brightness_down = self.hk_down_edit.hotkey()
        hk.toggle_panel = self.hk_toggle_edit.hotkey()
        hk.step_percent = self.hk_step_spin.value()
        hk.tray_wheel_enabled = self.wheel_cb.isChecked()
        hk.tray_wheel_step = self.wheel_step_spin.value()
        hk.show_osd = self.osd_cb.isChecked()
        self.manager.config_store.save()

        failed: list[str] = []
        if self._on_hotkeys_changed is not None:
            failed = self._on_hotkeys_changed(hk)

        if failed:
            self.hk_status_lbl.setObjectName("ErrorText")
            self.hk_status_lbl.setText(
                L("系统注册冲突：", "OS registration conflict: ") + "; ".join(failed)
            )
        else:
            self.hk_status_lbl.setObjectName("SuccessText")
            self.hk_status_lbl.setText(L("✓ 快捷键已生效并保存。", "✓ Hotkeys saved and active."))
        self.hk_status_lbl.style().unpolish(self.hk_status_lbl)
        self.hk_status_lbl.style().polish(self.hk_status_lbl)

        self._refresh_provider_list()
        self.hotkeys_applied.emit()

    def _refresh_provider_list(self) -> None:
        while self.providers_box.count():
            item = self.providers_box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        entries: list[tuple[str, str, str]] = []
        if self.input_manager is not None:
            for p in self.input_manager.list_providers():
                entries.append(
                    (
                        p.display_name,
                        L("运行中", "Active") if p.is_running else L("预留 / 待扩展", "Reserved / PR-Ready"),
                        p.description,
                    )
                )

        sh = WebhookSmartHomeProvider(self.manager.config.adaptive.smart_home_webhook_url)
        entries.append(
            (
                sh.display_name,
                L("已配置", "Configured") if sh.is_enabled() else L("预留 / 待扩展", "Reserved / PR-Ready"),
                sh.description,
            )
        )

        vw = VisionWellnessStub()
        entries.append((vw.display_name, L("预留 / 待扩展", "Reserved / PR-Ready"), vw.description))

        for name, status, desc in entries:
            lbl = QLabel(f"• {name} [{status}]\n   {desc}")
            lbl.setObjectName("Muted")
            lbl.setWordWrap(True)
            self.providers_box.addWidget(lbl)

    # ---------------- Page 5: Diagnostics & Logs ----------------
    def _build_diag_page(self) -> QWidget:
        page, layout = self._make_scroll_page(
            L("多显卡诊断与调试日志", "Multi-GPU Diagnostics & Debug Logs")
        )

        self.diag_text = QPlainTextEdit()
        self.diag_text.setReadOnly(True)
        self.diag_text.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.diag_text.setMinimumHeight(320)
        layout.addWidget(self.diag_text)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        refresh_btn = QPushButton(L("刷新诊断报告", "Refresh Report"))
        refresh_btn.clicked.connect(self._refresh_diagnostics)
        btn_row.addWidget(refresh_btn)

        copy_btn = QPushButton(L("复制诊断文本", "Copy Report"))
        copy_btn.clicked.connect(self._copy_diagnostics)
        btn_row.addWidget(copy_btn)

        open_log_btn = QPushButton(L("打开日志目录", "Open Log Folder"))
        open_log_btn.setObjectName("PrimaryBtn")
        open_log_btn.clicked.connect(self._open_logs)
        btn_row.addWidget(open_log_btn)
        btn_row.addStretch(1)
        layout.addLayout(btn_row)

        return page

    def _refresh_diagnostics(self) -> None:
        from ..app import export_diagnose_report

        full_text, report_path = export_diagnose_report(self.manager)
        ec_kelvin = eye_care_strength_to_kelvin(self.manager.eye_care_strength)
        ec_note = (
            f"{L('全局护眼均值', 'Global Avg Eye Care')}: {self.manager.eye_care_strength}% ({ec_kelvin}K)"
            + (L(" [已暂停]", " [Paused]") if self.manager.eye_care_paused else "")
            + f" | {L('自动模式', 'Adaptive Mode')}: {self.manager.config.adaptive.mode}"
        )
        self.diag_text.setPlainText(
            f"{full_text}\n{ec_note}\n"
            f"{L('配置文件', 'Config File')}: {self.manager.config_store.path}\n"
            f"{L('诊断文件', 'Report File')}: {report_path}"
        )

    def _copy_diagnostics(self) -> None:
        QApplication.clipboard().setText(self.diag_text.toPlainText())
        QMessageBox.information(
            self,
            L("已复制", "Copied"),
            L("诊断报告已复制到剪贴板。", "Diagnostic report copied to clipboard."),
        )

    @staticmethod
    def _open_logs() -> None:
        from ..app import open_log_directory

        open_log_directory()

    # ---------------- Page 6: About, GitHub, Sponsor & One-Click Issue Feedback ----------------
    def _build_about_page(self) -> QWidget:
        page, layout = self._make_scroll_page(L("关于 Lumina Control", "About Lumina Control"))

        hero = QFrame()
        hero.setObjectName("Card")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(16, 16, 16, 16)
        hl.setSpacing(14)

        logo = QLabel()
        logo.setPixmap(render_logo_pixmap(56))
        logo.setFixedSize(56, 56)
        hl.addWidget(logo)

        info_v = QVBoxLayout()
        info_v.setSpacing(4)
        name_lbl = QLabel(f"Lumina Control  v{__version__}")
        name_lbl.setObjectName("PageTitle")
        info_v.addWidget(name_lbl)

        desc_lbl = QLabel(
            L(
                f"跨显卡多显示器亮度与科学护眼控制中心（{APP_LICENSE}）\n"
                "支持异构显卡统一调光、无感平滑过渡、分屏护眼色温、权威昼夜节律自适应模型与插件化扩展。",
                f"Cross-GPU Multi-Display Brightness & Scientific Eye-Care Control Center ({APP_LICENSE})\n"
                "Unified heterogeneous-GPU dimming, imperceptible transitions, per-monitor eye care, research-backed adaptive lighting, and extensible plugins.",
            )
        )
        desc_lbl.setObjectName("Muted")
        desc_lbl.setWordWrap(True)
        info_v.addWidget(desc_lbl)
        hl.addLayout(info_v, 1)
        layout.addWidget(hero)

        fb_card = QFrame()
        fb_card.setObjectName("Card")
        fv = QVBoxLayout(fb_card)
        fv.setContentsMargins(14, 12, 14, 12)
        fv.setSpacing(8)

        ft = QLabel(L("开源仓库与一键日志反馈", "Open-Source Repository & One-Click Log Feedback"))
        ft.setObjectName("SectionTitle")
        fv.addWidget(ft)

        fdesc = QLabel(
            L(
                "遇到问题或有功能建议？点击「一键打包日志并创建 GitHub Issue」会自动打包调试日志、多显卡诊断与脱敏配置（自动清除 Webhook 密钥），"
                "并在资源管理器中为您选中该压缩包，同时跳转到预填好环境信息的 GitHub Issue 页面，直接拖入附件即可提交。",
                "Found a bug or have a feature idea? Click 'Bundle Logs & Open GitHub Issue' to package debug logs, multi-GPU diagnostics, and sanitized config "
                "(webhook secrets redacted), highlight the zip in Explorer, and open a pre-filled GitHub Issue ready for drag-and-drop upload.",
            )
        )
        fdesc.setObjectName("Muted")
        fdesc.setWordWrap(True)
        fv.addWidget(fdesc)

        fbtn_row = QHBoxLayout()
        fbtn_row.setSpacing(8)
        gh_btn = QPushButton(L("访问 GitHub 仓库", "Visit GitHub Repo"))
        gh_btn.clicked.connect(lambda: webbrowser.open(GITHUB_REPO_URL))
        fbtn_row.addWidget(gh_btn)

        issue_btn = QPushButton(
            L("一键打包日志并反馈 (GitHub Issue)", "Bundle Logs & Open GitHub Issue")
        )
        issue_btn.setObjectName("PrimaryBtn")
        issue_btn.clicked.connect(self._on_one_click_feedback)
        fbtn_row.addWidget(issue_btn)
        fbtn_row.addStretch(1)
        fv.addLayout(fbtn_row)
        layout.addWidget(fb_card)

        sp_card = QFrame()
        sp_card.setObjectName("Card")
        sv = QVBoxLayout(sp_card)
        sv.setContentsMargins(14, 12, 14, 12)
        sv.setSpacing(8)

        st = QLabel(L("赞赏与支持开发", "Sponsor & Support"))
        st.setObjectName("SectionTitle")
        sv.addWidget(st)

        sdesc = QLabel(
            L(
                "Lumina Control 坚持免费、开源、无广告、尊重隐私。如果它让您的多屏工作和眼睛更舒适，欢迎给仓库点个 Star 或请作者喝杯咖啡！",
                "Lumina Control is free, open-source, ad-free, and privacy-respecting. If it makes your multi-monitor workspace easier on the eyes, consider starring the repo or buying the author a coffee!",
            )
        )
        sdesc.setObjectName("Muted")
        sdesc.setWordWrap(True)
        sv.addWidget(sdesc)

        sp_row = QHBoxLayout()
        sp_btn = QPushButton(L("☕ 打赏支持作者", "☕ Sponsor Author"))
        sp_btn.clicked.connect(self._on_sponsor_clicked)
        sp_row.addWidget(sp_btn)
        sp_row.addStretch(1)
        sv.addLayout(sp_row)
        layout.addWidget(sp_card)

        layout.addStretch(1)
        return page

    def _on_one_click_feedback(self) -> None:
        bundle, _url = open_feedback_issue(self.manager)
        QMessageBox.information(
            self,
            L("已打包日志并打开反馈页面", "Feedback Bundle Ready"),
            L(
                f"已生成脱敏后的诊断日志包：\n{bundle}\n\n"
                "系统已自动打开文件所在位置并跳转到 GitHub 新建 Issue 页面，您只需将该 zip 文件拖入浏览器编辑框即可提交！",
                f"Created sanitized diagnostic bundle:\n{bundle}\n\n"
                "Explorer has opened to the zip file and GitHub's new issue form is open in your browser — just drag and drop the zip to attach!",
            ),
        )

    def _on_sponsor_clicked(self) -> None:
        ans = QMessageBox.information(
            self,
            L("感谢支持 Lumina Control", "Thank You for Supporting Lumina Control"),
            L(
                f"感谢您的认可与支持！\n\n点击确定将打开项目的赞助说明页：\n{SPONSOR_URL}\n\n"
                "（开发者可在 src/lumina_control/feedback.py 中替换为您自己的 GitHub / 赞赏页面链接。）",
                f"Thank you for your support!\n\nClick OK to open the project sponsor page:\n{SPONSOR_URL}",
            ),
            QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Ok:
            webbrowser.open(SPONSOR_URL)
