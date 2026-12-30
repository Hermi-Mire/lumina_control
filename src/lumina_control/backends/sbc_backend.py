"""Hardware WMI and DDC/CI (VCP) backends powered by screen-brightness-control."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from ..models import BackendKind, MonitorInfo
from .base import BrightnessBackend

_logger = logging.getLogger(__name__)


@dataclass
class SbcBinding:
    """Binding between a MonitorInfo and an SBC method/index pair."""

    method_name: str  # "wmi" or "vcp"
    index: int
    raw_info: dict[str, Any]


def query_sbc_monitors() -> List[dict[str, Any]]:
    """Safely query screen_brightness_control monitor metadata with duplicates kept."""
    try:
        import screen_brightness_control as sbc

        return list(sbc.list_monitors_info(allow_duplicates=True))
    except Exception as exc:
        _logger.warning("screen_brightness_control.list_monitors_info failed: %r", exc)
        return []


def _extract_method_name(raw_info: dict[str, Any]) -> str:
    method = raw_info.get("method")
    if isinstance(method, str):
        return method.lower()
    if method is not None and hasattr(method, "__name__"):
        return str(method.__name__).lower()
    return ""


class SbcBackendBase(BrightnessBackend):
    """Base adapter delegating to screen_brightness_control for a specific method."""

    sbc_method_name: str  # "wmi" or "vcp"

    def __init__(self, probe_max_tries: int = 3, runtime_max_tries: int = 8) -> None:
        self._probe_max_tries = probe_max_tries
        self._runtime_max_tries = runtime_max_tries
        self._bindings: Dict[str, SbcBinding] = {}
        self._verified: Dict[str, bool] = {}

    def register_binding(self, monitor_id: str, raw_info: dict[str, Any]) -> None:
        method_name = _extract_method_name(raw_info)
        if method_name != self.sbc_method_name:
            return
        index = raw_info.get("index")
        if not isinstance(index, int):
            return
        self._bindings[monitor_id] = SbcBinding(
            method_name=method_name,
            index=index,
            raw_info=raw_info,
        )
        self._verified.pop(monitor_id, None)

    def clear_bindings(self) -> None:
        self._bindings.clear()
        self._verified.clear()

    def _call_get(self, binding: SbcBinding, max_tries: int) -> Optional[int]:
        import screen_brightness_control as sbc

        kwargs: dict[str, Any] = {
            "display": binding.index,
            "method": binding.method_name,
            "allow_duplicates": True,
        }
        try:
            # VCP accepts max_tries via windows.VCP.get_brightness; WMI does not.
            if binding.method_name == "vcp":
                values = sbc.windows.VCP.get_brightness(
                    display=binding.index, max_tries=max_tries
                )
            else:
                values = sbc.get_brightness(**kwargs)
        except Exception as exc:
            _logger.debug(
                "SBC %s get_brightness(index=%s) failed: %r",
                binding.method_name,
                binding.index,
                exc,
            )
            return None

        if not values:
            return None
        val = values[0]
        if val is None:
            return None
        return max(0, min(100, int(round(val))))

    def _call_set(self, binding: SbcBinding, value: int, max_tries: int) -> bool:
        import screen_brightness_control as sbc

        clamped = max(0, min(100, int(round(value))))
        try:
            if binding.method_name == "vcp":
                sbc.windows.VCP.set_brightness(
                    clamped, display=binding.index, max_tries=max_tries
                )
                return True
            sbc.set_brightness(
                clamped,
                display=binding.index,
                method=binding.method_name,
                allow_duplicates=True,
                no_return=True,
            )
            return True
        except Exception as exc:
            _logger.warning(
                "SBC %s set_brightness(index=%s, value=%s) failed: %r",
                binding.method_name,
                binding.index,
                clamped,
                exc,
            )
            return False

    def supports(self, monitor: MonitorInfo) -> bool:
        binding = self._bindings.get(monitor.monitor_id)
        if binding is None:
            return False
        if monitor.monitor_id in self._verified:
            return self._verified[monitor.monitor_id]
        val = self._call_get(binding, max_tries=self._probe_max_tries)
        ok = val is not None
        self._verified[monitor.monitor_id] = ok
        return ok

    def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
        binding = self._bindings.get(monitor.monitor_id)
        if binding is None:
            return None
        return self._call_get(binding, max_tries=self._runtime_max_tries)

    def set_brightness(self, monitor: MonitorInfo, value: int) -> bool:
        binding = self._bindings.get(monitor.monitor_id)
        if binding is None:
            return False
        return self._call_set(binding, value, max_tries=self._runtime_max_tries)


class WmiBackend(SbcBackendBase):
    """Windows WMI backlight backend (primarily built-in laptop panels)."""

    kind = BackendKind.WMI
    sbc_method_name = "wmi"


class DdcCiBackend(SbcBackendBase):
    """Windows dxva2 DDC/CI VCP backend (external desktop monitors)."""

    kind = BackendKind.DDC_CI
    sbc_method_name = "vcp"
