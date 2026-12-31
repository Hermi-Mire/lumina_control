"""Per-monitor Windows GDI Gamma Ramp backend (GPU-agnostic dimming + future CCT hook)."""

from __future__ import annotations

import ctypes
import logging
import math
import sys
from typing import Dict, Optional

from ..models import BackendKind, MonitorInfo
from .base import BrightnessBackend
from .sbc_backend import DISPLAY_DRIVER_LOCK

_logger = logging.getLogger(__name__)

_RAMP_SIZE = 256
# c_uint16 == Win32 WORD (cross-platform safe without importing ctypes.wintypes)
_GAMMA_ARRAY = (ctypes.c_uint16 * _RAMP_SIZE) * 3

# Keep minimum floor at 15% scale so the user can never accidentally black out the screen completely
MIN_GAMMA_SCALE = 0.15


def kelvin_to_rgb_gains(kelvin: int) -> tuple[float, float, float]:
    """Convert correlated color temperature (1000K-10000K) to normalized RGB gains in [0, 1].

    Uses Tanner Helland's blackbody approximation (Planckian locus).
    Returns (1, 1, 1) at 6500K.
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


def ramps_differ_significantly(a: _GAMMA_ARRAY, b: _GAMMA_ARRAY, tolerance: int = 260) -> bool:
    """Check whether two 16-bit gamma ramps diverge meaningfully (e.g. after OS/GPU LUT reset)."""
    # Sample high-end entries (index 255, 192, 128) across R/G/B — fast & resilient to minor rounding
    for ch in range(3):
        for idx in (128, 192, 255):
            if abs(int(a[ch][idx]) - int(b[ch][idx])) > tolerance:
                return True
    return False


class GammaRampBackend(BrightnessBackend):
    """GPU-independent per-monitor LUT dimming via gdi32.SetDeviceGammaRamp with dedup & self-heal."""

    kind = BackendKind.GAMMA

    def __init__(self) -> None:
        self._gdi32 = None
        if sys.platform == "win32":
            from ctypes import wintypes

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
        self._last_applied_ramps: Dict[str, _GAMMA_ARRAY] = {}
        self._last_ramp_bytes: Dict[str, bytes] = {}
        self._brightness_cache: Dict[str, float] = {}
        self._kelvin_cache: Dict[str, int] = {}
        self._verified: Dict[str, bool] = {}

    def _create_dc(self, device_name: str) -> int:
        if self._gdi32 is None:
            return 0
        return int(self._gdi32.CreateDCW("DISPLAY", device_name, None, None) or 0)

    def supports(self, monitor: MonitorInfo) -> bool:
        if monitor.device_name in self._verified:
            return self._verified[monitor.device_name]

        with DISPLAY_DRIVER_LOCK:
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

    def apply(
        self,
        device_name: str,
        brightness: float,
        kelvin: int = 6500,
        *,
        force: bool = False,
    ) -> bool:
        clamped = max(0.0, min(100.0, float(brightness)))
        ramp = build_gamma_ramp(clamped, kelvin=kelvin)
        ramp_bytes = bytes(ramp)

        with DISPLAY_DRIVER_LOCK:
            # Skip redundant SetDeviceGammaRamp calls when the resulting 16-bit LUT is byte-identical
            if not force and self._last_ramp_bytes.get(device_name) == ramp_bytes:
                self._brightness_cache[device_name] = clamped
                self._kelvin_cache[device_name] = kelvin
                return True

            hdc = self._create_dc(device_name)
            if not hdc:
                return False
            try:
                if device_name not in self._original_ramps:
                    backup = _GAMMA_ARRAY()
                    if self._gdi32.GetDeviceGammaRamp(hdc, ctypes.byref(backup)):
                        self._original_ramps[device_name] = backup

                ok = bool(self._gdi32.SetDeviceGammaRamp(hdc, ctypes.byref(ramp)))
                if ok:
                    self._brightness_cache[device_name] = clamped
                    self._kelvin_cache[device_name] = kelvin
                    self._last_applied_ramps[device_name] = ramp
                    self._last_ramp_bytes[device_name] = ramp_bytes
                return ok
            finally:
                self._gdi32.DeleteDC(hdc)

    def verify_and_heal(self, device_name: str, expected_brightness: float, expected_kelvin: int) -> bool:
        """Read-only check whether OS/GPU driver reset this monitor's LUT; re-apply only if wiped.

        Returns True if a reset was detected and healed, False otherwise.
        """
        if not self._verified.get(device_name, False):
            return False
        # Nothing custom applied (neutral 100% + 6500K) -> no healing needed
        if expected_brightness >= 99.5 and expected_kelvin >= 6500:
            return False

        expected = build_gamma_ramp(expected_brightness, kelvin=expected_kelvin)
        with DISPLAY_DRIVER_LOCK:
            hdc = self._create_dc(device_name)
            if not hdc:
                return False
            try:
                current = _GAMMA_ARRAY()
                if not self._gdi32.GetDeviceGammaRamp(hdc, ctypes.byref(current)):
                    return False
                if not ramps_differ_significantly(current, expected):
                    return False
            finally:
                self._gdi32.DeleteDC(hdc)

        _logger.warning(
            "Detected OS/GPU Gamma LUT reset on %s; auto-restoring brightness=%.1f%% kelvin=%dK",
            device_name,
            expected_brightness,
            expected_kelvin,
        )
        self.apply(device_name, brightness=expected_brightness, kelvin=expected_kelvin, force=True)
        return True

    def reset_monitor(self, device_name: str) -> None:
        """Restore a single monitor to its original hardware gamma ramp."""
        with DISPLAY_DRIVER_LOCK:
            orig = self._original_ramps.get(device_name)
            if orig is None:
                return
            hdc = self._create_dc(device_name)
            if not hdc:
                return
            try:
                self._gdi32.SetDeviceGammaRamp(hdc, ctypes.byref(orig))
                self._brightness_cache[device_name] = 100.0
                self._kelvin_cache[device_name] = 6500
                self._last_applied_ramps.pop(device_name, None)
                self._last_ramp_bytes.pop(device_name, None)
            finally:
                self._gdi32.DeleteDC(hdc)

    def restore(self) -> None:
        for device_name in list(self._original_ramps.keys()):
            try:
                self.reset_monitor(device_name)
            except Exception as exc:
                _logger.debug("Failed to restore gamma on %s: %r", device_name, exc)
