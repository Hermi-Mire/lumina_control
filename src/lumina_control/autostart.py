"""Windows current-user startup (HKCU\\...\\Run) management without admin privileges."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

_logger = logging.getLogger(__name__)

_RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
_APP_VALUE_NAME = "LuminaControl"


def build_startup_command() -> str:
    """Build the command line registered for silent login startup."""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        return f'"{exe}" --hidden'
    # Source checkout: prefer pythonw.exe if present to avoid console window
    py = Path(sys.executable).resolve()
    pyw = py.with_name("pythonw.exe")
    runner = pyw if pyw.exists() else py
    return f'"{runner}" -m lumina_control --hidden'


def is_autostart_enabled() -> bool:
    """Return True if LuminaControl is registered in current user's Run key."""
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
    """Enable or disable automatic startup on Windows login (HKCU, no UAC needed)."""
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
