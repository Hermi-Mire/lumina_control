"""Placeholder peripheral plugin interface for future USB HID knobs / dials (PR-friendly)."""

from __future__ import annotations

from ..i18n import L
from .base import EventEmitter, InputProvider


class ExternalPeripheralStub(InputProvider):
    """Reserved extension slot for USB HID rotary knobs, StreamDeck, or MIDI controllers.

    Contributors wishing to add hardware dial support can subclass `InputProvider`,
    open their device (e.g. via `hidapi` or Win32 Raw Input), emit
    `InputEvent(InputEventKind.ADJUST_DELTA, value=delta, source="usb_knob")`,
    and register the provider in `InputManager`.
    """

    provider_id = "external_peripherals_stub"

    @property
    def display_name(self) -> str:
        return L("外设旋钮扩展接口（预留）", "External Knob / HID Interface (Reserved)")

    @property
    def description(self) -> str:
        return L(
            "已预留 InputProvider 插件接口，支持后续通过 PR 接入 USB HID 旋钮、键盘多媒体旋钮或 MIDI 控制器",
            "Reserved InputProvider plugin interface for USB HID dials, media knobs, or MIDI controllers via PR",
        )

    def __init__(self) -> None:
        self._running = False

    def start(self, emit: EventEmitter) -> bool:
        # Intentionally inactive by default; keeps core app lightweight with zero HID deps.
        self._running = False
        return True

    def stop(self) -> None:
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running
