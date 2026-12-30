"""Extensible input provider abstraction for hotkeys, tray wheel, and future peripherals."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Callable, List, Optional

_logger = logging.getLogger(__name__)


class InputEventKind(str, Enum):
    ADJUST_DELTA = "adjust_delta"
    SET_ABSOLUTE = "set_absolute"
    TOGGLE_PANEL = "toggle_panel"


@dataclass(frozen=True)
class InputEvent:
    """Normalized command emitted by any input provider (keyboard, mouse wheel, HID knob, etc.)."""

    kind: InputEventKind
    value: int = 0
    source: str = "unknown"
    monitor_id: Optional[str] = None


EventEmitter = Callable[[InputEvent], None]


class InputProvider(ABC):
    """Plugin interface for external controllers (hotkeys, USB HID knobs, MIDI, etc.).

    Third-party contributors or future modules can implement this interface and
    register an instance with `InputManager.register(provider)`.
    """

    provider_id: str = "generic"
    display_name: str = "Generic Input Provider"
    description: str = ""

    @abstractmethod
    def start(self, emit: EventEmitter) -> bool:
        """Start listening and invoke `emit(InputEvent)` on user input."""

    @abstractmethod
    def stop(self) -> None:
        """Stop listening and release OS/hardware handles."""

    @property
    @abstractmethod
    def is_running(self) -> bool:
        """Return True while the provider is actively listening."""


class InputManager:
    """Registry and lifecycle coordinator for all active input providers."""

    def __init__(self, on_event: EventEmitter) -> None:
        self._on_event = on_event
        self._providers: List[InputProvider] = []

    def register(self, provider: InputProvider, *, auto_start: bool = False) -> None:
        self._providers.append(provider)
        if auto_start:
            self._safe_start(provider)

    def start_all(self) -> None:
        for p in self._providers:
            self._safe_start(p)

    def stop_all(self) -> None:
        for p in reversed(self._providers):
            try:
                p.stop()
            except Exception as exc:
                _logger.warning("Failed to stop input provider %s: %r", p.provider_id, exc)

    def list_providers(self) -> List[InputProvider]:
        return list(self._providers)

    def _safe_start(self, provider: InputProvider) -> bool:
        try:
            return provider.start(self._on_event)
        except Exception as exc:
            _logger.warning("Failed to start input provider %s: %r", provider.provider_id, exc)
            return False
