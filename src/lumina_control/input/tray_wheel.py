"""Windows system-tray icon mouse-wheel dimming provider."""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from typing import Callable, Optional, Tuple

from ..config import HotkeySettings
from ..i18n import L
from .base import EventEmitter, InputEvent, InputEventKind, InputProvider

_logger = logging.getLogger(__name__)

WH_MOUSE_LL = 14
WM_MOUSEWHEEL = 0x020A
WM_QUIT = 0x0012

# Callback returning (left, top, right, bottom) of tray icon in screen pixels, or None
TrayRectProvider = Callable[[], Optional[Tuple[int, int, int, int]]]


class WinTrayWheelProvider(InputProvider):
    """Scroll directly over the system tray icon to adjust brightness without opening the panel."""

    provider_id = "win_tray_wheel"

    @property
    def display_name(self) -> str:
        return L("托盘图标鼠标滚轮", "System Tray Scroll Wheel")

    @property
    def description(self) -> str:
        return L(
            "将鼠标悬停在右下角托盘图标上滚动滚轮，即可直接无级调节屏幕亮度",
            "Hover over the taskbar tray icon and scroll the mouse wheel for instant dimming",
        )

    def __init__(self, settings: HotkeySettings, rect_provider: TrayRectProvider) -> None:
        self._settings = settings
        self._rect_provider = rect_provider
        self._emit: Optional[EventEmitter] = None
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._running = False
        self._hook_proc_ref = None  # Keep ctypes callback alive

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self, emit: EventEmitter) -> bool:
        self.stop()
        self._emit = emit
        if sys.platform != "win32":
            self._running = False
            return False
        if not self._settings.tray_wheel_enabled:
            self._running = False
            return True

        self._thread = threading.Thread(
            target=self._hook_loop, name="LuminaTrayWheelThread", daemon=True
        )
        self._thread.start()
        return True

    def reload(self, settings: HotkeySettings) -> None:
        self._settings = settings
        if self._emit is not None:
            self.start(self._emit)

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

    def _hook_loop(self) -> None:
        from ctypes import wintypes

        class _MSLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [
                ("pt", wintypes.POINT),
                ("mouseData", wintypes.DWORD),
                ("flags", wintypes.DWORD),
                ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_void_p),
            ]

        _LRESULT = ctypes.c_ssize_t
        _HOOKPROC = ctypes.WINFUNCTYPE(_LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = int(kernel32.GetCurrentThreadId())

        user32.SetWindowsHookExW.argtypes = [
            ctypes.c_int,
            _HOOKPROC,
            wintypes.HINSTANCE,
            wintypes.DWORD,
        ]
        user32.SetWindowsHookExW.restype = wintypes.HHOOK
        user32.CallNextHookEx.argtypes = [
            wintypes.HHOOK,
            ctypes.c_int,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.CallNextHookEx.restype = _LRESULT
        user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        user32.UnhookWindowsHookEx.restype = wintypes.BOOL

        hook_handle = None

        def _low_level_mouse_proc(n_code: int, w_param: int, l_param: int) -> int:
            if n_code >= 0 and w_param == WM_MOUSEWHEEL and self._emit is not None:
                try:
                    info = ctypes.cast(l_param, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
                    rect = self._rect_provider()
                    if rect is not None:
                        left, top, right, bottom = rect
                        # 10px tolerance covers Win11 taskbar icon button padding cleanly
                        if (left - 10) <= info.pt.x <= (right + 10) and (top - 10) <= info.pt.y <= (bottom + 10):
                            wheel_delta = ctypes.c_short((info.mouseData >> 16) & 0xFFFF).value
                            step = max(1, int(self._settings.tray_wheel_step))
                            delta = step if wheel_delta > 0 else -step
                            _logger.debug(
                                "Tray wheel hit at (%d,%d) in %s -> delta=%+d",
                                info.pt.x,
                                info.pt.y,
                                rect,
                                delta,
                            )
                            self._emit(
                                InputEvent(
                                    kind=InputEventKind.ADJUST_DELTA,
                                    value=delta,
                                    source="tray_wheel",
                                )
                            )
                            return 1  # Swallow scroll so underlying window does not jump
                except Exception:
                    pass
            return int(user32.CallNextHookEx(hook_handle, n_code, w_param, l_param))

        self._hook_proc_ref = _HOOKPROC(_low_level_mouse_proc)
        hook_handle = user32.SetWindowsHookExW(WH_MOUSE_LL, self._hook_proc_ref, None, 0)
        if not hook_handle:
            _logger.warning("Failed to install WH_MOUSE_LL hook for tray wheel")
            self._running = False
            return

        self._running = True
        msg = wintypes.MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            user32.UnhookWindowsHookEx(hook_handle)
            self._running = False
