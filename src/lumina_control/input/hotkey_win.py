"""Windows native global hotkey provider using Win32 RegisterHotKey (zero extra deps)."""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from typing import Dict, List, Optional, Tuple

from ..config import HotkeySettings
from ..i18n import L
from .base import EventEmitter, InputEvent, InputEventKind, InputProvider

_logger = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
WM_USER_RELOAD = 0x0401

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008

HOTKEY_ID_UP = 1
HOTKEY_ID_DOWN = 2
HOTKEY_ID_TOGGLE = 3

_MODIFIER_MAP: Dict[str, int] = {
    "ALT": MOD_ALT,
    "CTRL": MOD_CONTROL,
    "CONTROL": MOD_CONTROL,
    "SHIFT": MOD_SHIFT,
    "WIN": MOD_WIN,
    "META": MOD_WIN,
    "SUPER": MOD_WIN,
}

_VK_MAP: Dict[str, int] = {
    "UP": 0x26,
    "DOWN": 0x28,
    "LEFT": 0x25,
    "RIGHT": 0x27,
    "PAGEUP": 0x21,
    "PGUP": 0x21,
    "PAGEDOWN": 0x22,
    "PGDN": 0x22,
    "HOME": 0x24,
    "END": 0x23,
    "PLUS": 0xBB,
    "=": 0xBB,
    "MINUS": 0xBD,
    "-": 0xBD,
    "[": 0xDB,
    "]": 0xDD,
    "SPACE": 0x20,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "ESC": 0x1B,
    "NUMPAD+": 0x6B,
    "NUMPAD-": 0x6D,
}
for _i in range(1, 13):
    _VK_MAP[f"F{_i}"] = 0x6F + _i
for _ch in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
    _VK_MAP[_ch] = ord(_ch)


def parse_hotkey_string(hotkey: str) -> Optional[Tuple[int, int]]:
    """Parse human-readable shortcut like 'Ctrl+Alt+Up' into (win32_modifiers, vk_code)."""
    if not hotkey or not hotkey.strip():
        return None
    parts = [p.strip().upper() for p in hotkey.split("+") if p.strip()]
    if not parts:
        return None

    mods = 0
    vk: Optional[int] = None
    for token in parts:
        if token in _MODIFIER_MAP:
            mods |= _MODIFIER_MAP[token]
        elif token in _VK_MAP:
            vk = _VK_MAP[token]
        else:
            return None

    if vk is None:
        return None
    return mods, vk


class WinHotkeyProvider(InputProvider):
    """Global keyboard shortcut listener supporting hold-to-repeat stepless dimming."""

    provider_id = "win_hotkeys"

    @property
    def display_name(self) -> str:
        return L("Windows 全局快捷键", "Windows Global Hotkeys")

    @property
    def description(self) -> str:
        return L(
            "通过系统原生 RegisterHotKey 实现全局亮度增减与面板呼出，支持长按连续调节",
            "Native Win32 RegisterHotKey shortcuts for stepless hold-to-repeat dimming and panel toggle",
        )

    def __init__(self, settings: HotkeySettings) -> None:
        self._settings = settings
        self._emit: Optional[EventEmitter] = None
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._ready = threading.Event()
        self._running = False
        self._failed_bindings: List[str] = []

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def failed_bindings(self) -> List[str]:
        return list(self._failed_bindings)

    def start(self, emit: EventEmitter) -> bool:
        self.stop()
        self._emit = emit
        if sys.platform != "win32":
            self._running = False
            return False
        if not self._settings.enabled:
            self._running = False
            return True

        self._ready.clear()
        self._thread = threading.Thread(
            target=self._message_loop, name="LuminaHotkeyThread", daemon=True
        )
        self._thread.start()
        self._ready.wait(timeout=1.5)
        return self._running

    def reload(self, settings: HotkeySettings) -> List[str]:
        self._settings = settings
        if self._emit is not None:
            self.start(self._emit)
        return self.failed_bindings

    def stop(self) -> None:
        if self._thread_id is not None:
            try:
                ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None
        self._thread_id = None
        self._running = False

    def _register_all(self) -> List[int]:
        user32 = ctypes.windll.user32
        registered: List[int] = []
        self._failed_bindings = []

        mapping = [
            (HOTKEY_ID_UP, self._settings.brightness_up, L("增加亮度", "Brightness Up")),
            (HOTKEY_ID_DOWN, self._settings.brightness_down, L("降低亮度", "Brightness Down")),
            (HOTKEY_ID_TOGGLE, self._settings.toggle_panel, L("显示/隐藏面板", "Toggle Panel")),
        ]
        for hk_id, text, label in mapping:
            if not text.strip():
                continue
            parsed = parse_hotkey_string(text)
            if parsed is None:
                self._failed_bindings.append(
                    L(f"{label} ({text}): 格式无效", f"{label} ({text}): Invalid format")
                )
                continue
            mods, vk = parsed
            # Note: intentionally do NOT pass MOD_NOREPEAT for Up/Down so holding keys gives smooth continuous repeat
            ok = bool(user32.RegisterHotKey(None, hk_id, mods, vk))
            if ok:
                registered.append(hk_id)
                _logger.info("Registered global hotkey %s -> %s", label, text)
            else:
                self._failed_bindings.append(
                    L(f"{label} ({text}): 已被其他程序占用", f"{label} ({text}): Already in use by another app")
                )
                _logger.warning("Failed to register hotkey %s (%s)", label, text)
        return registered

    def _message_loop(self) -> None:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = int(kernel32.GetCurrentThreadId())

        # Ensure thread message queue exists before registering
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)

        registered = self._register_all()
        self._running = True
        self._ready.set()

        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and self._emit is not None:
                    hk_id = int(msg.wParam)
                    step = max(1, int(self._settings.step_percent))
                    if hk_id == HOTKEY_ID_UP:
                        self._emit(
                            InputEvent(
                                kind=InputEventKind.ADJUST_DELTA,
                                value=+step,
                                source="hotkey",
                            )
                        )
                    elif hk_id == HOTKEY_ID_DOWN:
                        self._emit(
                            InputEvent(
                                kind=InputEventKind.ADJUST_DELTA,
                                value=-step,
                                source="hotkey",
                            )
                        )
                    elif hk_id == HOTKEY_ID_TOGGLE:
                        self._emit(
                            InputEvent(
                                kind=InputEventKind.TOGGLE_PANEL,
                                value=0,
                                source="hotkey",
                            )
                        )
        finally:
            for hk_id in registered:
                try:
                    user32.UnregisterHotKey(None, hk_id)
                except Exception:
                    pass
            self._running = False
