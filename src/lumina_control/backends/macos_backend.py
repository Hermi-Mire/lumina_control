"""Native macOS display enumeration, Apple Display backlight, and CoreGraphics Gamma LUT backends.

Zero extra Python dependencies: uses macOS system frameworks directly via ctypes:
- CoreGraphics.framework: display enumeration, bounds, vendor/model/serial, per-display Gamma tables.
- DisplayServices.framework (private, standard on Apple Silicon & Intel macOS) with CoreDisplay fallback:
  native hardware backlight control for MacBook built-in Retina, iMac, and Apple Studio/Pro displays.
"""

from __future__ import annotations

import ctypes
import json
import logging
import subprocess
import sys
from ctypes import POINTER, Structure, byref, c_bool, c_double, c_float, c_int, c_uint32, c_void_p
from typing import Dict, List, Optional, Tuple

from ..models import BackendKind, MonitorInfo, RawWinDisplay, Rect
from .base import BrightnessBackend
from .gamma_backend import MIN_GAMMA_SCALE, GammaRampBackend, kelvin_to_rgb_gains
from .sbc_backend import DISPLAY_DRIVER_LOCK

_logger = logging.getLogger(__name__)

_CG_PREFIX = "CGDisplay:"
_TABLE_SIZE = 256
_FLOAT_TABLE = c_float * _TABLE_SIZE


class _CGPoint(Structure):
    _fields_ = [("x", c_double), ("y", c_double)]


class _CGSize(Structure):
    _fields_ = [("width", c_double), ("height", c_double)]


class _CGRect(Structure):
    _fields_ = [("origin", _CGPoint), ("size", _CGSize)]


def parse_cg_display_id(device_name: str) -> Optional[int]:
    """Parse 'CGDisplay:<uint32>' device name back into a CGDirectDisplayID integer."""
    if not device_name or not device_name.startswith(_CG_PREFIX):
        return None
    try:
        return int(device_name[len(_CG_PREFIX) :])
    except ValueError:
        return None


def build_macos_gamma_tables(
    brightness: float, kelvin: int = 6500
) -> Tuple[List[float], List[float], List[float]]:
    """Build normalized [0.0..1.0] 256-entry RGB float LUTs for CoreGraphics."""
    clamped = max(0.0, min(100.0, float(brightness)))
    scale = MIN_GAMMA_SCALE + (1.0 - MIN_GAMMA_SCALE) * (clamped / 100.0)
    r_gain, g_gain, b_gain = kelvin_to_rgb_gains(kelvin)
    gains = (scale * r_gain, scale * g_gain, scale * b_gain)

    tables: List[List[float]] = []
    for gain in gains:
        tbl = [max(0.0, min(1.0, (i / 255.0) * gain)) for i in range(_TABLE_SIZE)]
        tables.append(tbl)
    return tables[0], tables[1], tables[2]


def _load_core_graphics():
    if sys.platform != "darwin":
        return None
    try:
        cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        cg.CGGetActiveDisplayList.argtypes = [c_uint32, POINTER(c_uint32), POINTER(c_uint32)]
        cg.CGGetActiveDisplayList.restype = c_int
        cg.CGMainDisplayID.argtypes = []
        cg.CGMainDisplayID.restype = c_uint32
        cg.CGDisplayBounds.argtypes = [c_uint32]
        cg.CGDisplayBounds.restype = _CGRect
        cg.CGDisplayIsBuiltin.argtypes = [c_uint32]
        cg.CGDisplayIsBuiltin.restype = c_bool
        cg.CGDisplayVendorNumber.argtypes = [c_uint32]
        cg.CGDisplayVendorNumber.restype = c_uint32
        cg.CGDisplayModelNumber.argtypes = [c_uint32]
        cg.CGDisplayModelNumber.restype = c_uint32
        cg.CGDisplaySerialNumber.argtypes = [c_uint32]
        cg.CGDisplaySerialNumber.restype = c_uint32
        cg.CGGetDisplayTransferByTable.argtypes = [
            c_uint32,
            c_uint32,
            POINTER(c_float),
            POINTER(c_float),
            POINTER(c_float),
            POINTER(c_uint32),
        ]
        cg.CGGetDisplayTransferByTable.restype = c_int
        cg.CGSetDisplayTransferByTable.argtypes = [
            c_uint32,
            c_uint32,
            POINTER(c_float),
            POINTER(c_float),
            POINTER(c_float),
        ]
        cg.CGSetDisplayTransferByTable.restype = c_int
        cg.CGDisplayRestoreColorSyncSettings.argtypes = []
        cg.CGDisplayRestoreColorSyncSettings.restype = None
        return cg
    except Exception as exc:
        _logger.warning("Failed to load macOS CoreGraphics framework: %r", exc)
        return None


def _query_macos_display_names() -> Dict[int, Tuple[str, str]]:
    """Query friendly monitor name & GPU name per display ID via system_profiler (best-effort)."""
    result: Dict[int, Tuple[str, str]] = {}
    if sys.platform != "darwin":
        return result
    try:
        out = subprocess.check_output(
            ["system_profiler", "SPDisplaysDataType", "-json"],
            timeout=4.0,
            stderr=subprocess.DEVNULL,
        )
        data = json.loads(out.decode("utf-8", errors="replace"))
        for gpu in data.get("SPDisplaysDataType") or []:
            gpu_name = str(gpu.get("sppci_model") or gpu.get("_name") or "Apple GPU").strip()
            for disp in gpu.get("spdisplays_ndrvs") or []:
                raw_id = disp.get("_spdisplays_displayID")
                name = str(disp.get("_name") or "").strip()
                if raw_id is not None and name:
                    try:
                        did = int(str(raw_id), 16) if str(raw_id).startswith("0x") else int(raw_id)
                        result[did] = (name, gpu_name)
                    except ValueError:
                        pass
    except Exception as exc:
        _logger.debug("system_profiler display name lookup skipped: %r", exc)
    return result


def enumerate_macos_displays() -> List[RawWinDisplay]:
    """Enumerate active macOS displays using CoreGraphics."""
    cg = _load_core_graphics()
    if cg is None:
        return []

    max_displays = 16
    ids = (c_uint32 * max_displays)()
    count = c_uint32(0)
    if cg.CGGetActiveDisplayList(max_displays, ids, byref(count)) != 0 or count.value == 0:
        return []

    main_id = int(cg.CGMainDisplayID())
    sp_names = _query_macos_display_names()
    displays: List[RawWinDisplay] = []

    for idx in range(int(count.value)):
        did = int(ids[idx])
        bounds = cg.CGDisplayBounds(did)
        is_builtin = bool(cg.CGDisplayIsBuiltin(did))
        vendor = int(cg.CGDisplayVendorNumber(did))
        model = int(cg.CGDisplayModelNumber(did))
        serial = int(cg.CGDisplaySerialNumber(did))

        sp_entry = sp_names.get(did)
        if sp_entry:
            mon_name, gpu_name = sp_entry
        else:
            mon_name = "Built-in Retina Display" if is_builtin else f"External Display #{did}"
            gpu_name = "Apple Silicon / macOS GPU"

        rect = Rect(
            left=int(round(bounds.origin.x)),
            top=int(round(bounds.origin.y)),
            right=int(round(bounds.origin.x + bounds.size.width)),
            bottom=int(round(bounds.origin.y + bounds.size.height)),
        )
        uid_str = f"{vendor:04x}:{model:04x}:{serial:08x}" if serial else f"{vendor:04x}:{model:04x}:{did}"
        displays.append(
            RawWinDisplay(
                device_name=f"{_CG_PREFIX}{did}",
                gpu_name=gpu_name,
                monitor_string=mon_name,
                device_id=f"MAC#{uid_str}",
                instance_id=uid_str,
                uid=uid_str,
                rect=rect,
                is_primary=(did == main_id),
                state_flags=1 if is_builtin else 0,
                adapter_index=idx,
            )
        )

    displays.sort(key=lambda d: (not d.is_primary, d.rect.left, d.rect.top, d.device_name))
    return displays


class MacBuiltInBackend(BrightnessBackend):
    """Native macOS hardware brightness backend for Built-in Retina, iMac, and Apple Displays."""

    kind = BackendKind.MAC_BUILTIN

    def __init__(self) -> None:
        self._ds = None
        self._cd = None
        self._verified: Dict[str, bool] = {}
        if sys.platform != "darwin":
            return

        # Prefer DisplayServices (works on Apple Silicon M1–M4 + Intel macOS)
        try:
            ds = ctypes.CDLL(
                "/System/Library/PrivateFrameworks/DisplayServices.framework/DisplayServices"
            )
            ds.DisplayServicesGetBrightness.argtypes = [c_uint32, POINTER(c_float)]
            ds.DisplayServicesGetBrightness.restype = c_int
            ds.DisplayServicesSetBrightness.argtypes = [c_uint32, c_float]
            ds.DisplayServicesSetBrightness.restype = c_int
            try:
                ds.DisplayServicesCanChangeBrightness.argtypes = [c_uint32]
                ds.DisplayServicesCanChangeBrightness.restype = c_bool
            except AttributeError:
                pass
            self._ds = ds
            _logger.info("Loaded macOS DisplayServices framework for native hardware backlight.")
        except Exception as exc:
            _logger.debug("DisplayServices unavailable: %r", exc)

        # Fallback: CoreDisplay framework
        if self._ds is None:
            try:
                cd = ctypes.CDLL("/System/Library/Frameworks/CoreDisplay.framework/CoreDisplay")
                cd.CoreDisplay_Display_GetUserBrightness.argtypes = [c_uint32]
                cd.CoreDisplay_Display_GetUserBrightness.restype = c_double
                cd.CoreDisplay_Display_SetUserBrightness.argtypes = [c_uint32, c_double]
                cd.CoreDisplay_Display_SetUserBrightness.restype = None
                self._cd = cd
                _logger.info("Loaded macOS CoreDisplay framework for native hardware backlight.")
            except Exception as exc:
                _logger.debug("CoreDisplay unavailable: %r", exc)

    def supports(self, monitor: MonitorInfo) -> bool:
        if sys.platform != "darwin":
            return False
        if monitor.monitor_id in self._verified:
            return self._verified[monitor.monitor_id]

        did = parse_cg_display_id(monitor.device_name)
        if did is None:
            self._verified[monitor.monitor_id] = False
            return False

        ok = False
        with DISPLAY_DRIVER_LOCK:
            if self._ds is not None:
                try:
                    can_fn = getattr(self._ds, "DisplayServicesCanChangeBrightness", None)
                    if can_fn is not None and not bool(can_fn(did)):
                        ok = False
                    else:
                        val = c_float(0.0)
                        ok = self._ds.DisplayServicesGetBrightness(did, byref(val)) == 0
                except Exception:
                    ok = False
            elif self._cd is not None:
                try:
                    v = float(self._cd.CoreDisplay_Display_GetUserBrightness(did))
                    ok = 0.0 <= v <= 1.0
                except Exception:
                    ok = False

        self._verified[monitor.monitor_id] = ok
        return ok

    def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
        did = parse_cg_display_id(monitor.device_name)
        if did is None:
            return None
        with DISPLAY_DRIVER_LOCK:
            if self._ds is not None:
                val = c_float(0.0)
                if self._ds.DisplayServicesGetBrightness(did, byref(val)) == 0:
                    return max(0, min(100, int(round(val.value * 100.0))))
            elif self._cd is not None:
                try:
                    v = float(self._cd.CoreDisplay_Display_GetUserBrightness(did))
                    return max(0, min(100, int(round(v * 100.0))))
                except Exception:
                    pass
        return None

    def set_brightness(self, monitor: MonitorInfo, value: float) -> bool:
        did = parse_cg_display_id(monitor.device_name)
        if did is None:
            return False
        norm = max(0.0, min(1.0, float(value) / 100.0))
        with DISPLAY_DRIVER_LOCK:
            if self._ds is not None:
                return self._ds.DisplayServicesSetBrightness(did, c_float(norm)) == 0
            if self._cd is not None:
                try:
                    self._cd.CoreDisplay_Display_SetUserBrightness(did, c_double(norm))
                    return True
                except Exception:
                    return False
        return False


class MacGammaBackend(GammaRampBackend):
    """Per-display macOS CoreGraphics Gamma LUT backend (dimming + 6500K-2700K eye care)."""

    kind = BackendKind.GAMMA

    def __init__(self) -> None:
        self._cg = _load_core_graphics()
        self._original_tables: Dict[str, Tuple[_FLOAT_TABLE, _FLOAT_TABLE, _FLOAT_TABLE, int]] = {}
        self._last_key: Dict[str, Tuple[int, int]] = {}
        self._brightness_cache: Dict[str, float] = {}
        self._kelvin_cache: Dict[str, int] = {}
        self._verified: Dict[str, bool] = {}

    def supports(self, monitor: MonitorInfo) -> bool:
        if self._cg is None:
            return False
        if monitor.device_name in self._verified:
            return self._verified[monitor.device_name]
        did = parse_cg_display_id(monitor.device_name)
        if did is None:
            self._verified[monitor.device_name] = False
            return False

        with DISPLAY_DRIVER_LOCK:
            r, g, b = _FLOAT_TABLE(), _FLOAT_TABLE(), _FLOAT_TABLE()
            sample_count = c_uint32(0)
            rc = self._cg.CGGetDisplayTransferByTable(
                did, _TABLE_SIZE, r, g, b, byref(sample_count)
            )
            ok = rc == 0 and sample_count.value > 0
            if ok and monitor.device_name not in self._original_tables:
                self._original_tables[monitor.device_name] = (r, g, b, int(sample_count.value))
            self._verified[monitor.device_name] = ok
            return ok

    def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
        if not self.supports(monitor):
            return None
        return int(round(self._brightness_cache.get(monitor.device_name, 100.0)))

    def apply(
        self,
        device_name: str,
        brightness: float,
        kelvin: int = 6500,
        *,
        force: bool = False,
    ) -> bool:
        if self._cg is None:
            return False
        did = parse_cg_display_id(device_name)
        if did is None:
            return False

        clamped = max(0.0, min(100.0, float(brightness)))
        dedup_key = (int(round(clamped * 20)), int(kelvin))
        with DISPLAY_DRIVER_LOCK:
            if not force and self._last_key.get(device_name) == dedup_key:
                self._brightness_cache[device_name] = clamped
                self._kelvin_cache[device_name] = kelvin
                return True

            r_list, g_list, b_list = build_macos_gamma_tables(clamped, kelvin=kelvin)
            r_arr = _FLOAT_TABLE(*r_list)
            g_arr = _FLOAT_TABLE(*g_list)
            b_arr = _FLOAT_TABLE(*b_list)
            rc = self._cg.CGSetDisplayTransferByTable(did, _TABLE_SIZE, r_arr, g_arr, b_arr)
            if rc == 0:
                self._brightness_cache[device_name] = clamped
                self._kelvin_cache[device_name] = kelvin
                self._last_key[device_name] = dedup_key
                return True
            return False

    def verify_and_heal(self, device_name: str, expected_brightness: float, expected_kelvin: int) -> bool:
        if self._cg is None or not self._verified.get(device_name, False):
            return False
        if expected_brightness >= 99.5 and expected_kelvin >= 6500:
            return False
        did = parse_cg_display_id(device_name)
        if did is None:
            return False

        r_exp, g_exp, b_exp = build_macos_gamma_tables(expected_brightness, kelvin=expected_kelvin)
        with DISPLAY_DRIVER_LOCK:
            r_cur, g_cur, b_cur = _FLOAT_TABLE(), _FLOAT_TABLE(), _FLOAT_TABLE()
            cnt = c_uint32(0)
            rc = self._cg.CGGetDisplayTransferByTable(did, _TABLE_SIZE, r_cur, g_cur, b_cur, byref(cnt))
            if rc != 0 or cnt.value == 0:
                return False
            last = min(int(cnt.value) - 1, _TABLE_SIZE - 1)
            diverged = (
                abs(r_cur[last] - r_exp[-1]) > 0.015
                or abs(g_cur[last] - g_exp[-1]) > 0.015
                or abs(b_cur[last] - b_exp[-1]) > 0.015
            )
            if not diverged:
                return False

        _logger.warning(
            "Detected macOS ColorSync/Gamma reset on %s; auto-restoring brightness=%.1f%% kelvin=%dK",
            device_name,
            expected_brightness,
            expected_kelvin,
        )
        self.apply(device_name, brightness=expected_brightness, kelvin=expected_kelvin, force=True)
        return True

    def reset_monitor(self, device_name: str) -> None:
        if self._cg is None:
            return
        did = parse_cg_display_id(device_name)
        if did is None:
            return
        with DISPLAY_DRIVER_LOCK:
            orig = self._original_tables.get(device_name)
            if orig is not None:
                r, g, b, cnt = orig
                self._cg.CGSetDisplayTransferByTable(did, cnt, r, g, b)
            self._brightness_cache[device_name] = 100.0
            self._kelvin_cache[device_name] = 6500
            self._last_key.pop(device_name, None)

    def restore(self) -> None:
        if self._cg is None:
            return
        with DISPLAY_DRIVER_LOCK:
            try:
                self._cg.CGDisplayRestoreColorSyncSettings()
            except Exception as exc:
                _logger.debug("CGDisplayRestoreColorSyncSettings failed: %r", exc)
            self._last_key.clear()
            self._brightness_cache.clear()
            self._kelvin_cache.clear()
