"""Cross-platform login autostart management (Windows HKCU Run & macOS LaunchAgent)."""

from __future__ import annotations

import logging
import plistlib
import sys
from pathlib import Path
from typing import List

_logger = logging.getLogger(__name__)

_RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_APP_VALUE_NAME = "LuminaControl"
_MAC_LAUNCH_LABEL = "io.lumina.control"


def _mac_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{_MAC_LAUNCH_LABEL}.plist"


def build_startup_args() -> List[str]:
    """Return executable + argument list for silent login startup."""
    if getattr(sys, "frozen", False):
        exe = str(Path(sys.executable).resolve())
        return [exe, "--hidden"]
    py = Path(sys.executable).resolve()
    if sys.platform == "win32":
        pyw = py.with_name("pythonw.exe")
        runner = pyw if pyw.exists() else py
    else:
        runner = py
    return [str(runner), "-m", "lumina_control", "--hidden"]


def build_startup_command() -> str:
    """Build the command line registered for silent login startup."""
    args = build_startup_args()
    if len(args) == 2:
        return f'"{args[0]}" {args[1]}'
    return f'"{args[0]}" ' + " ".join(args[1:])


def is_autostart_enabled() -> bool:
    """Return True if LuminaControl is registered to start at user login."""
    if sys.platform == "darwin":
        return _mac_plist_path().exists()
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, _APP_VALUE_NAME)
            return bool(str(val).strip())
    except FileNotFoundError:
        return False
    except Exception as exc:
        _logger.debug("Failed to query autostart registry: %r", exc)
        return False


def set_autostart_enabled(enabled: bool) -> bool:
    """Enable or disable automatic login startup (HKCU on Windows, LaunchAgent on macOS)."""
    if sys.platform == "darwin":
        plist_path = _mac_plist_path()
        try:
            if enabled:
                plist_path.parent.mkdir(parents=True, exist_ok=True)
                payload = {
                    "Label": _MAC_LAUNCH_LABEL,
                    "ProgramArguments": build_startup_args(),
                    "RunAtLoad": True,
                    "KeepAlive": False,
                }
                with plist_path.open("wb") as fh:
                    plistlib.dump(payload, fh)
                _logger.info("Enabled macOS LaunchAgent autostart: %s", plist_path)
            else:
                plist_path.unlink(missing_ok=True)
                _logger.info("Disabled macOS LaunchAgent autostart.")
            return True
        except Exception as exc:
            _logger.warning("Failed to update macOS autostart (%s): %r", enabled, exc)
            return False

    if sys.platform != "win32":
        return False

    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, _RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE
        ) as key:
            if enabled:
                cmd = build_startup_command()
                winreg.SetValueEx(key, _APP_VALUE_NAME, 0, winreg.REG_SZ, cmd)
                _logger.info("Enabled Windows autostart: %s", cmd)
            else:
                try:
                    winreg.DeleteValue(key, _APP_VALUE_NAME)
                    _logger.info("Disabled Windows autostart.")
                except FileNotFoundError:
                    pass
        return True
    except Exception as exc:
        _logger.warning("Failed to update Windows autostart (%s): %r", enabled, exc)
        return False
