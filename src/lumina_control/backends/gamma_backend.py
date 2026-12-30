"""Per-monitor Windows GDI Gamma Ramp backend (GPU-agnostic dimming + future CCT hook)."""

from __future__ import annotations

import ctypes
import logging
import math
from ctypes import wintypes
from typing import Dict, Optional

from ..models import BackendKind, MonitorInfo
from .base import BrightnessBackend

_logger = logging.getLogger(__name__)

_RAMP_SIZE = 256
_GAMMA_ARRAY = (wintypes.WORD * _RAMP_SIZE) * 3

# Keep minimum floor at 15% scale so the user can never accidentally black out the screen completely
MIN_GAMMA_SCALE = 0.15


def kelvin_to_rgb_gains(kelvin: int) -> tuple[float, float, float]:
    """Convert correlated color temperature (1000K-10000K) to normalized RGB gains in [0, 1].

    Uses Tanner Helland's blackbody approximation (Planckian locus).
    Reserved for Stage 4 eye-care color temperature control; returns (1, 1, 1) at 6500K.
    """
    temp = max(1000, min(10000, int(kelvin)))
    if temp == 6500:
        return (1.0, 1.0, 1.0)

    t = temp / 100.0
    if t <= 66.0:
        r = 255.0
        g = 99.4708025861 * math.log(t) - 161.1195681661
        if t <= 19.0:
            b = 0.0
        else:
            b = 138.5177312231 * math.log(t - 10.0) - 305.0447927307
    else:
        r = 329.698727446 * ((t - 60.0) ** -0.1332047592)
        g = 288.1221695283 * ((t - 60.0) ** -0.0755148492)
        b = 255.0

    r = max(0.0, min(255.0, r)) / 255.0
    g = max(0.0, min(255.0, g)) / 255.0
    b = max(0.0, min(255.0, b)) / 255.0
    return (r, g, b)


def build_gamma_ramp(brightness: float, kelvin: int = 6500) -> _GAMMA_ARRAY:
    """Build a 3x256 WORD Windows gamma ramp for the given float brightness [0..100] and CCT."""
    clamped = max(0.0, min(100.0, float(brightness)))
    scale = MIN_GAMMA_SCALE + (1.0 - MIN_GAMMA_SCALE) * (clamped / 100.0)
    r_gain, g_gain, b_gain = kelvin_to_rgb_gains(kelvin)
    gains = (scale * r_gain, scale * g_gain, scale * b_gain)

    ramp = _GAMMA_ARRAY()
    for ch, gain in enumerate(gains):
        for i in range(_RAMP_SIZE):
            val = int(round((i / 255.0) * 65535.0 * gain))
            ramp[ch][i] = max(0, min(65535, val))
    return ramp


class GammaRampBackend(BrightnessBackend):
    """GPU-independent per-monitor LUT dimming via gdi32.SetDeviceGammaRamp."""

    kind = BackendKind.GAMMA

    def __init__(self) -> None:
        self._gdi32 = ctypes.windll.gdi32
        self._gdi32.CreateDCW.argtypes = [
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            ctypes.c_void_p,
        ]
        self._gdi32.CreateDCW.restype = wintypes.HDC
        self._gdi32.DeleteDC.argtypes = [wintypes.HDC]
        self._gdi32.DeleteDC.restype = wintypes.BOOL
        self._gdi32.GetDeviceGammaRamp.argtypes = [wintypes.HDC, ctypes.c_void_p]
        self._gdi32.GetDeviceGammaRamp.restype = wintypes.BOOL
        self._gdi32.SetDeviceGammaRamp.argtypes = [wintypes.HDC, ctypes.c_void_p]
        self._gdi32.SetDeviceGammaRamp.restype = wintypes.BOOL

        self._original_ramps: Dict[str, _GAMMA_ARRAY] = {}
        self._brightness_cache: Dict[str, int] = {}
        self._kelvin_cache: Dict[str, int] = {}
        self._verified: Dict[str, bool] = {}

    def _create_dc(self, device_name: str) -> int:
        return int(self._gdi32.CreateDCW("DISPLAY", device_name, None, None) or 0)

    def supports(self, monitor: MonitorInfo) -> bool:
        if monitor.device_name in self._verified:
            return self._verified[monitor.device_name]

        hdc = self._create_dc(monitor.device_name)
        if not hdc:
            self._verified[monitor.device_name] = False
            return False

        try:
            current = _GAMMA_ARRAY()
            if not self._gdi32.GetDeviceGammaRamp(hdc, ctypes.byref(current)):
                self._verified[monitor.device_name] = False
                return False

            # Save baseline ramp before writing anything
            if monitor.device_name not in self._original_ramps:
                backup = _GAMMA_ARRAY()
                ctypes.memmove(backup, current, ctypes.sizeof(current))
                self._original_ramps[monitor.device_name] = backup

            # Verify driver actually accepts SetDeviceGammaRamp by writing identical ramp (zero flicker)
            ok = bool(self._gdi32.SetDeviceGammaRamp(hdc, ctypes.byref(current)))
            self._verified[monitor.device_name] = ok
            return ok
        except Exception as exc:
            _logger.debug("Gamma probe failed for %s: %r", monitor.device_name, exc)
            self._verified[monitor.device_name] = False
            return False
        finally:
            self._gdi32.DeleteDC(hdc)

    def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
        if not self.supports(monitor):
            return None
        return int(round(self._brightness_cache.get(monitor.device_name, 100.0)))

    def set_brightness(self, monitor: MonitorInfo, value: float) -> bool:
        return self.apply(monitor.device_name, brightness=value, kelvin=monitor.color_temp_k)

    def apply(self, device_name: str, brightness: float, kelvin: int = 6500) -> bool:
        hdc = self._create_dc(device_name)
        if not hdc:
            return False
        try:
            if device_name not in self._original_ramps:
                backup = _GAMMA_ARRAY()
                if self._gdi32.GetDeviceGammaRamp(hdc, ctypes.byref(backup)):
                    self._original_ramps[device_name] = backup

            clamped = max(0.0, min(100.0, float(brightness)))
            ramp = build_gamma_ramp(clamped, kelvin=kelvin)
            ok = bool(self._gdi32.SetDeviceGammaRamp(hdc, ctypes.byref(ramp)))
            if ok:
                self._brightness_cache[device_name] = clamped
                self._kelvin_cache[device_name] = kelvin
            return ok
        finally:
            self._gdi32.DeleteDC(hdc)

    def reset_monitor(self, device_name: str) -> None:
        """Restore a single monitor to its original hardware gamma ramp."""
        orig = self._original_ramps.get(device_name)
        if orig is None:
            return
        hdc = self._create_dc(device_name)
        if not hdc:
            return
        try:
            self._gdi32.SetDeviceGammaRamp(hdc, ctypes.byref(orig))
            self._brightness_cache[device_name] = 100
            self._kelvin_cache[device_name] = 6500
        finally:
            self._gdi32.DeleteDC(hdc)

    def restore(self) -> None:
        for device_name in list(self._original_ramps.keys()):
            try:
                self.reset_monitor(device_name)
            except Exception as exc:
                _logger.debug("Failed to restore gamma on %s: %r", device_name, exc)
