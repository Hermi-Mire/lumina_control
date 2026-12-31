"""Application entry point for Lumina Control."""

from __future__ import annotations

import argparse
import atexit
import ctypes
import logging
import os
import sys
from pathlib import Path

from .controller import DisplayManager
from .i18n import L, set_language
from .logging_setup import get_log_file_path, install_qt_message_handler, setup_logging

_logger = logging.getLogger(__name__)


def _attach_parent_console_if_needed() -> None:
    """In windowed PyInstaller builds on Windows, re-attach stdout/stderr to parent console."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return
    if sys.stdout is not None and sys.stderr is not None:
        return
    try:
        ATTACH_PARENT_PROCESS = -1
        if ctypes.windll.kernel32.AttachConsole(ATTACH_PARENT_PROCESS):
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
    except Exception:
        pass


def open_log_directory() -> Path:
    """Open the active logs directory in Windows Explorer or macOS Finder."""
    import subprocess

    log_dir = get_log_file_path().parent
    log_dir.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(log_dir)])
        elif sys.platform == "win32":
            os.startfile(str(log_dir))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(log_dir)])
    except Exception as exc:
        _logger.warning("Failed to open log directory %s: %r", log_dir, exc)
    return log_dir


def export_diagnose_report(manager: DisplayManager) -> tuple[str, Path]:
    """Generate diagnostic text, log it, and persist logs/diagnose_latest.txt."""
    report = manager.format_diagnostics()
    log_file = get_log_file_path()
    report_path = log_file.parent / "diagnose_latest.txt"
    full_text = f"{report}\n\n日志文件: {log_file}\n"
    try:
        report_path.write_text(full_text, encoding="utf-8")
    except OSError as exc:
        _logger.warning("Failed to write %s: %r", report_path, exc)
    _logger.info("Diagnostic report:\n%s", report)
    return full_text, report_path


def run_diagnose(open_logs: bool = False) -> int:
    """Print multi-GPU and backend probe diagnostics to stdout and logs/diagnose_latest.txt."""
    _attach_parent_console_if_needed()
    manager = DisplayManager(enable_async_worker=False)
    try:
        manager.refresh()
        full_text, report_path = export_diagnose_report(manager)
        if sys.stdout is not None:
            print(full_text)
            print(f"诊断报告已保存至: {report_path}")
        if open_logs:
            open_log_directory()
        return 0
    finally:
        manager.shutdown()


def run_gui(start_hidden: bool = False) -> int:
    """Start the PySide6 tray application, adaptive scheduler, flyout, and settings window."""
    from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Signal
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon

    from .adaptive.engine import AdaptiveDecision, AdaptiveScheduler
    from .config import HotkeySettings
    from .input.base import InputEvent, InputEventKind, InputManager
    from .input.hotkey_win import WinHotkeyProvider
    from .input.peripheral_stub import ExternalPeripheralStub
    from .input.tray_wheel import WinTrayWheelProvider
    from .ui.branding import create_app_icon
    from .ui.osd import BrightnessOsd
    from .ui.overlay import QtOverlayManager
    from .ui.panel import ControlPanel
    from .ui.settings_window import SettingsWindow
    from .ui.tray import LuminaTrayIcon

    install_qt_message_handler()

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Lumina Control")
    app.setWindowIcon(create_app_icon())

    app.screenAdded.connect(lambda s: _logger.warning("OS display event: screenAdded %s", s.name()))
    app.screenRemoved.connect(lambda s: _logger.warning("OS display event: screenRemoved %s", s.name()))

    overlay_manager = QtOverlayManager()
    manager = DisplayManager(overlay_hook=overlay_manager.handle_brightness)
    set_language(manager.config.language)
    manager.refresh()
    export_diagnose_report(manager)

    panel = ControlPanel(manager)
    osd = BrightnessOsd()
    tray = LuminaTrayIcon(panel)

    native_filter = None
    if sys.platform == "win32":
        # Catch Win32 WM_DISPLAYCHANGE (0x007E) & WM_POWERBROADCAST (0x0218) to log driver/display resets
        # and auto-heal wiped Gamma LUTs (brightness + eye-care color temp).
        class _WinDisplayEventFilter(QAbstractNativeEventFilter):
            def nativeEventFilter(self, event_type, message):
                try:
                    if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                        from ctypes import wintypes

                        msg = wintypes.MSG.from_address(int(message))
                        if msg.message == 0x007E:  # WM_DISPLAYCHANGE
                            _logger.warning("OS native event: WM_DISPLAYCHANGE received; scheduling Gamma check")
                            QTimer.singleShot(1500, manager.verify_and_heal_gamma)
                        elif msg.message == 0x0218:  # WM_POWERBROADCAST
                            _logger.info("OS native event: WM_POWERBROADCAST (wParam=%#x); scheduling Gamma check", msg.wParam)
                            QTimer.singleShot(2000, manager.verify_and_heal_gamma)
                except Exception:
                    pass
                return False, 0

        native_filter = _WinDisplayEventFilter()
        app.installNativeEventFilter(native_filter)

    # Lightweight 12s read-only Gamma LUT watchdog: zero writes unless OS/GPU driver wiped our LUT
    gamma_guard_timer = QTimer()
    gamma_guard_timer.setInterval(12000)
    gamma_guard_timer.timeout.connect(manager.verify_and_heal_gamma)
    gamma_guard_timer.start()

    # Thread-safe Qt signal bridge from background threads to GUI thread
    class _UiBridge(QObject):
        input_received = Signal(object)
        external_brightness = Signal(dict, str)
        external_eyecare = Signal(int, bool, str)
        adaptive_apply = Signal(object, bool, bool)
        break_reminder = Signal(int)

    bridge = _UiBridge()
    input_manager = InputManager(on_event=bridge.input_received.emit)

    hotkey_provider = WinHotkeyProvider(manager.config.hotkeys)
    tray_wheel_provider = WinTrayWheelProvider(
        manager.config.hotkeys, rect_provider=tray.get_cached_physical_rect
    )
    peripheral_stub = ExternalPeripheralStub()

    input_manager.register(hotkey_provider)
    input_manager.register(tray_wheel_provider)
    input_manager.register(peripheral_stub)

    adaptive_scheduler = AdaptiveScheduler(
        get_settings=lambda: manager.config.adaptive,
        on_apply=lambda dec, ab, ae: bridge.adaptive_apply.emit(dec, ab, ae),
        on_break_reminder=lambda mins: bridge.break_reminder.emit(mins),
    )

    def _handle_input_event(event: InputEvent) -> None:
        if event.kind == InputEventKind.TOGGLE_PANEL:
            panel.toggle_visibility()
            return
        if event.kind == InputEventKind.ADJUST_DELTA:
            adaptive_scheduler.notify_manual_brightness()
            panel.update_auto_badge(adaptive_scheduler.override_remaining_minutes())
            if event.monitor_id:
                mon = manager.get_monitor(event.monitor_id)
                if mon is not None:
                    new_v = max(0, min(100, mon.brightness + event.value))
                    manager.set_brightness(
                        mon.monitor_id, new_v, async_dispatch=True, source=event.source
                    )
            else:
                manager.apply_linked_delta(event.value, async_dispatch=True, source=event.source)
        elif event.kind == InputEventKind.SET_ABSOLUTE:
            adaptive_scheduler.notify_manual_brightness()
            panel.update_auto_badge(adaptive_scheduler.override_remaining_minutes())
            if event.monitor_id:
                manager.set_brightness(
                    event.monitor_id, event.value, async_dispatch=True, source=event.source
                )
            else:
                manager.set_all_brightness(event.value, async_dispatch=True, source=event.source)

    def _on_external_brightness(updated: dict, source: str) -> None:
        panel.sync_from_external(updated)
        if manager.config.hotkeys.show_osd and source in ("hotkey", "tray_wheel", "usb_knob"):
            avg = manager.average_brightness()
            mons = manager.list_monitors(include_hidden=False)
            title = (
                mons[0].display_name
                if len(mons) == 1
                else L(f"全部显示器 ({len(mons)}台)", f"All Displays ({len(mons)})")
            )
            osd.show_level(avg, title=title)

    def _on_external_eyecare(strength: int, paused: bool, _source: str) -> None:
        panel.sync_eyecare_from_external(strength, paused)

    def _on_adaptive_apply(decision: AdaptiveDecision, apply_b: bool, apply_e: bool) -> None:
        if apply_b:
            manager.set_all_brightness(
                decision.target_brightness, async_dispatch=True, source="adaptive"
            )
        if apply_e and not manager.eye_care_paused:
            manager.set_eye_care_strength(
                decision.target_eye_care, async_dispatch=True, source="adaptive", save=False
            )
        panel.update_auto_badge(adaptive_scheduler.override_remaining_minutes())

    def _on_break_reminder(minutes: int) -> None:
        tray.showMessage(
            L("Lumina Control · 20-20-20 护眼提醒", "Lumina Control · 20-20-20 Eye Break"),
            L(
                f"您已连续使用屏幕 {minutes} 分钟，建议远眺 6 米外景物 20 秒放松睫状肌。",
                f"You have used your screen continuously for {minutes} min. Look 20 ft (6 m) away for 20 seconds to relax your eyes.",
            ),
            QSystemTrayIcon.MessageIcon.Information,
            8000,
        )

    bridge.input_received.connect(_handle_input_event)
    bridge.external_brightness.connect(_on_external_brightness)
    bridge.external_eyecare.connect(_on_external_eyecare)
    bridge.adaptive_apply.connect(_on_adaptive_apply)
    bridge.break_reminder.connect(_on_break_reminder)

    manager.add_brightness_listener(lambda upd, src: bridge.external_brightness.emit(upd, src))
    manager.add_eye_care_listener(lambda s, p, src: bridge.external_eyecare.emit(s, p, src))

    panel.manual_brightness_adjusted.connect(
        lambda: (
            adaptive_scheduler.notify_manual_brightness(),
            panel.update_auto_badge(adaptive_scheduler.override_remaining_minutes()),
        )
    )
    panel.manual_eye_care_adjusted.connect(
        lambda: (
            adaptive_scheduler.notify_manual_eye_care(),
            panel.update_auto_badge(adaptive_scheduler.override_remaining_minutes()),
        )
    )
    panel.resume_auto_requested.connect(
        lambda: (
            adaptive_scheduler.clear_manual_overrides(),
            panel.update_auto_badge(0),
        )
    )

    def _reload_inputs(new_hk: HotkeySettings) -> list[str]:
        failed = hotkey_provider.reload(new_hk)
        tray_wheel_provider.reload(new_hk)
        return failed

    settings_win = SettingsWindow(
        manager,
        input_manager=input_manager,
        adaptive_scheduler=adaptive_scheduler,
        on_hotkeys_changed=_reload_inputs,
    )
    settings_win.monitors_updated.connect(panel.rebuild_cards)
    settings_win.adaptive_updated.connect(
        lambda: panel.update_auto_badge(adaptive_scheduler.override_remaining_minutes())
    )

    def _on_language_changed(_lang: str) -> None:
        panel.retranslate_ui()
        tray.retranslate_ui()

    settings_win.language_changed.connect(_on_language_changed)

    def _open_settings() -> None:
        panel.hide()
        settings_win.show()
        settings_win.raise_()
        settings_win.activateWindow()

    panel.open_settings_requested.connect(_open_settings)
    tray.open_settings_requested.connect(_open_settings)

    cleaned_up = False

    def _cleanup() -> None:
        nonlocal cleaned_up
        if cleaned_up:
            return
        cleaned_up = True
        _logger.info("Shutting down Lumina Control and restoring software dimmers.")
        gamma_guard_timer.stop()
        if native_filter is not None:
            app.removeNativeEventFilter(native_filter)
        adaptive_scheduler.stop()
        input_manager.stop_all()
        manager.shutdown()
        osd.hide()
        overlay_manager.close_all()

    atexit.register(_cleanup)
    app.aboutToQuit.connect(_cleanup)

    input_manager.start_all()
    adaptive_scheduler.start()
    tray.show()

    # One-time first-run city setup (skipped on silent --hidden autostart or after first prompt)
    if not start_hidden and not manager.config.adaptive.first_run_city_prompted:
        prompt_first_run_city_setup(manager, adaptive_scheduler)

    if not start_hidden:
        panel.show_near_tray()

    return app.exec()


def create_first_run_city_dialog(manager: DisplayManager, adaptive_scheduler):
    """Build the lightweight one-time city setup dialog (no GPS or IP geolocation)."""
    from PySide6.QtWidgets import (
        QDialog,
        QHBoxLayout,
        QLabel,
        QLineEdit,
        QPushButton,
        QVBoxLayout,
    )

    from .ui.branding import create_app_icon

    dlg = QDialog()
    dlg.setWindowTitle(
        L("欢迎使用 Lumina Control · 首次城市设置", "Welcome to Lumina Control · City Setup")
    )
    dlg.setWindowIcon(create_app_icon())
    dlg.setFixedWidth(440)
    dlg.setStyleSheet(
        """
        QDialog {
            background-color: #1c1f26;
            color: #eef1f7;
            font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
        }
        QLabel#Title { font-size: 15px; font-weight: 600; color: #ffffff; }
        QLabel#Desc { font-size: 12px; color: #b5bfd4; }
        QLabel#Status { font-size: 11px; color: #8ec5ff; }
        QLineEdit {
            background-color: #14171d;
            border: 1px solid #3a4254;
            border-radius: 6px;
            padding: 7px 10px;
            color: #ffffff;
            font-size: 13px;
        }
        QPushButton {
            background-color: #2d3342;
            color: #eef1f7;
            border: 1px solid #404960;
            border-radius: 6px;
            padding: 7px 14px;
            font-size: 12px;
        }
        QPushButton:hover { background-color: #3a4357; }
        QPushButton#Primary {
            background-color: #3b7be8;
            border: 1px solid #4e90ff;
            color: #ffffff;
            font-weight: 600;
        }
        QPushButton#Primary:hover { background-color: #4d8bf2; }
        """
    )

    lay = QVBoxLayout(dlg)
    lay.setContentsMargins(20, 18, 20, 18)
    lay.setSpacing(12)

    title = QLabel(L("设置您所在的城市（可选）", "Set Your City (Optional)"))
    title.setObjectName("Title")
    lay.addWidget(title)

    desc = QLabel(
        L(
            "输入城市名称后，软件仅查询公开的城市中心经纬度，用于计算当地日出日落时间与天气光照参考"
            "（绝不读取设备定位或 IP 地址）。\n您也可以直接跳过，随时在「设置 → 自动调光与护眼」中修改。",
            "Enter your city name to look up public city-center coordinates for local sunrise/sunset and solar weather "
            "(no device GPS or IP tracking).\nYou can skip now and change it anytime in Settings → Adaptive & Eye Care.",
        )
    )
    desc.setObjectName("Desc")
    desc.setWordWrap(True)
    lay.addWidget(desc)

    city_input = QLineEdit()
    city_input.setPlaceholderText(
        L("例如：北京 / 上海 / 深圳 / Sydney / Tokyo", "e.g. Beijing / Shanghai / Sydney / New York")
    )
    lay.addWidget(city_input)

    status_lbl = QLabel("")
    status_lbl.setObjectName("Status")
    status_lbl.setWordWrap(True)
    lay.addWidget(status_lbl)

    btn_row = QHBoxLayout()
    btn_row.setSpacing(8)
    skip_btn = QPushButton(L("暂不设置（跳过）", "Skip for Now"))
    save_btn = QPushButton(L("查询并保存", "Search & Save"))
    save_btn.setObjectName("Primary")
    save_btn.setDefault(True)
    btn_row.addStretch(1)
    btn_row.addWidget(skip_btn)
    btn_row.addWidget(save_btn)
    lay.addLayout(btn_row)

    def _on_skip() -> None:
        manager.config.adaptive.first_run_city_prompted = True
        manager.config_store.save()
        dlg.reject()

    def _on_save() -> None:
        city = city_input.text().strip()
        if not city:
            status_lbl.setText(
                L("请输入城市名称，或点击「暂不设置（跳过）」。", "Please enter a city name, or click Skip.")
            )
            return
        status_lbl.setText(
            L(f"正在查询「{city}」城市中心坐标…", f"Looking up city-center coordinates for '{city}'...")
        )
        save_btn.setEnabled(False)
        from PySide6.QtWidgets import QApplication

        QApplication.processEvents()
        res = adaptive_scheduler.weather_client.geocode_city(city)
        save_btn.setEnabled(True)
        if res is None:
            status_lbl.setText(
                L(
                    f"未能查到「{city}」，请检查网络、尝试英文名（如 Beijing / Sydney），或先点击跳过。",
                    f"Could not find '{city}'. Check network, try an English city name, or click Skip.",
                )
            )
            return
        label, lat, lon = res
        ad = manager.config.adaptive
        ad.city_name = label
        ad.latitude = lat
        ad.longitude = lon
        ad.first_run_city_prompted = True
        manager.config_store.save()
        adaptive_scheduler.trigger_now()
        dlg.accept()

    skip_btn.clicked.connect(_on_skip)
    save_btn.clicked.connect(_on_save)
    city_input.returnPressed.connect(_on_save)
    return dlg


def prompt_first_run_city_setup(manager: DisplayManager, adaptive_scheduler) -> None:
    """Show the one-time first-run city setup dialog and mark prompted on close."""
    dlg = create_first_run_city_dialog(manager, adaptive_scheduler)
    dlg.exec()
    if not manager.config.adaptive.first_run_city_prompted:
        manager.config.adaptive.first_run_city_prompted = True
        manager.config_store.save()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lumina-control",
        description="Multi-GPU display brightness and eye-care control center.",
    )
    parser.add_argument(
        "--diagnose",
        action="store_true",
        help="Enumerate displays, GPUs, and available control backends then exit.",
    )
    parser.add_argument(
        "--open-logs",
        action="store_true",
        help="Open the logs folder in Explorer after running --diagnose.",
    )
    parser.add_argument(
        "--hidden",
        action="store_true",
        help="Start minimized to the system tray.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable verbose debug logging on stderr (file log always captures DEBUG).",
    )
    args = parser.parse_args(argv)

    setup_logging(console_debug=args.debug)

    if args.diagnose:
        return run_diagnose(open_logs=args.open_logs)
    return run_gui(start_hidden=args.hidden)


if __name__ == "__main__":
    raise SystemExit(main())
