"""Portable rotating file logging and global crash hooks for Lumina Control."""

from __future__ import annotations

import logging
import os
import platform
import sys
import threading
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from . import __version__

_LOG_PATH: Optional[Path] = None


class _DesktopWmiNoiseFilter(logging.Filter):
    """Allow the desktop-PC WMI 'not supported' warning once, then suppress spam."""

    def __init__(self) -> None:
        super().__init__()
        self._seen_wmi_unsupported = False

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if "0x8004100c" in msg and "failed to gather list of laptop displays" in msg:
            if self._seen_wmi_unsupported:
                return False
            self._seen_wmi_unsupported = True
        return True


def resolve_log_dir() -> Path:
    """Resolve the best writable log directory across Windows & macOS."""
    candidates: list[Path] = []
    if sys.platform == "darwin":
        if not getattr(sys, "frozen", False):
            candidates.append(Path(__file__).resolve().parents[2] / "logs")
        candidates.append(Path.home() / "Library" / "Logs" / "LuminaControl")
    elif getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "logs")
    else:
        # src/lumina_control/logging_setup.py -> project root
        candidates.append(Path(__file__).resolve().parents[2] / "logs")

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "LuminaControl" / "logs")
    candidates.append(Path.home() / ".lumina_control" / "logs")

    for path in candidates:
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return path
        except OSError:
            continue

    # Last resort: temp dir
    fallback = Path(os.environ.get("TEMP", ".")) / "LuminaControlLogs"
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def get_log_file_path() -> Path:
    """Return the active log file path (initializing directory if needed)."""
    global _LOG_PATH
    if _LOG_PATH is None:
        _LOG_PATH = resolve_log_dir() / "lumina_control.log"
    return _LOG_PATH


def setup_logging(console_debug: bool = False) -> Path:
    """Configure root logger with rotating UTF-8 file output + global exception hooks."""
    log_path = get_log_file_path()
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)

    # Clear pre-existing handlers to avoid duplicate lines if re-initialized
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(threadName)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=2 * 1024 * 1024,  # 2 MB per file
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(fmt)
    file_handler.addFilter(_DesktopWmiNoiseFilter())
    root.addHandler(file_handler)

    # Console handler only when a real stdout stream exists (not in windowed PyInstaller without console)
    if sys.stderr is not None:
        stream_handler = logging.StreamHandler(sys.stderr)
        stream_handler.setLevel(logging.DEBUG if console_debug else logging.WARNING)
        stream_handler.setFormatter(fmt)
        stream_handler.addFilter(_DesktopWmiNoiseFilter())
        root.addHandler(stream_handler)

    _install_exception_hooks()

    logger = logging.getLogger("lumina_control.startup")
    logger.info(
        "=== Lumina Control v%s started | OS=%s %s | Python=%s | Frozen=%s | Log=%s ===",
        __version__,
        platform.system(),
        platform.version(),
        platform.python_version(),
        getattr(sys, "frozen", False),
        log_path,
    )
    return log_path


def _install_exception_hooks() -> None:
    crash_logger = logging.getLogger("lumina_control.crash")

    def _sys_excepthook(exc_type, exc_value, exc_tb) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        crash_logger.critical("Unhandled main-thread exception:\n%s", tb_text)
        # In GUI mode, inform user where to find the log file
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox

            if QApplication.instance() is not None:
                QMessageBox.critical(
                    None,
                    "Lumina Control 发生异常",
                    f"程序遇到未处理异常，完整错误已写入日志：\n{get_log_file_path()}\n\n{exc_type.__name__}: {exc_value}",
                )
        except Exception:
            pass

    def _thread_excepthook(args: threading.ExceptHookArgs) -> None:
        tb_text = "".join(
            traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)
        )
        crash_logger.critical(
            "Unhandled exception in thread %s:\n%s",
            args.thread.name if args.thread else "unknown",
            tb_text,
        )

    sys.excepthook = _sys_excepthook
    threading.excepthook = _thread_excepthook


def install_qt_message_handler() -> None:
    """Forward Qt internal warnings/errors into the Python logging file."""
    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler
    except Exception:
        return

    qt_logger = logging.getLogger("lumina_control.qt")

    def _qt_handler(mode, _context, message: str) -> None:
        if mode == QtMsgType.QtDebugMsg:
            qt_logger.debug("%s", message)
        elif mode == QtMsgType.QtInfoMsg:
            qt_logger.info("%s", message)
        elif mode == QtMsgType.QtWarningMsg:
            qt_logger.warning("%s", message)
        elif mode == QtMsgType.QtCriticalMsg:
            qt_logger.error("%s", message)
        elif mode == QtMsgType.QtFatalMsg:
            qt_logger.critical("%s", message)

    qInstallMessageHandler(_qt_handler)
