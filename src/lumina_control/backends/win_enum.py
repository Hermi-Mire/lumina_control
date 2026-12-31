"""Windows multi-GPU display topology enumeration using Win32 user32 APIs."""

from __future__ import annotations

import ctypes
import re
import sys
from typing import List, Optional

from ..models import RawWinDisplay, Rect

DISPLAY_DEVICE_ATTACHED_TO_DESKTOP = 0x00000001
DISPLAY_DEVICE_PRIMARY_DEVICE = 0x00000004
EDD_GET_DEVICE_INTERFACE_NAME = 0x00000001
MONITORINFOF_PRIMARY = 0x00000001

_UID_RE = re.compile(r"UID(\d+)", re.IGNORECASE)


def extract_instance_and_uid(device_id: str) -> tuple[str, Optional[str]]:
    """Extract Windows PnP instance segment and numeric UID from a DeviceID."""
    parts = device_id.split("#") if device_id else []
    instance_id = parts[2] if len(parts) > 2 else ""
    match = _UID_RE.search(instance_id or device_id)
    uid = match.group(1) if match else None
    return instance_id, uid


def _enum_monitor_rects() -> dict[str, tuple[Rect, bool]]:
    """Map GDI device names (e.g. \\\\.\\DISPLAY1) to desktop Rect and primary flag."""
    if sys.platform != "win32":
        return {}
    from ctypes import wintypes

    class _MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
            ("szDevice", wintypes.WCHAR * 32),
        ]

    _MONITORENUMPROC = ctypes.WINFUNCTYPE(
        wintypes.BOOL,
        wintypes.HMONITOR,
        wintypes.HDC,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPARAM,
    )

    user32 = ctypes.windll.user32
    result: dict[str, tuple[Rect, bool]] = {}

    def _callback(hmonitor, _hdc, _lprect, _lparam) -> bool:
        info = _MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
            r = info.rcMonitor
            result[info.szDevice] = (
                Rect(left=r.left, top=r.top, right=r.right, bottom=r.bottom),
                bool(info.dwFlags & MONITORINFOF_PRIMARY),
            )
        return True

    cb = _MONITORENUMPROC(_callback)
    user32.EnumDisplayMonitors(0, 0, cb, 0)
    return result


def enumerate_windows_displays() -> List[RawWinDisplay]:
    """Enumerate all active desktop monitors along with their driving GPU adapter."""
    if sys.platform != "win32":
        return []
    from ctypes import wintypes

    class _DISPLAY_DEVICEW(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("DeviceName", wintypes.WCHAR * 32),
            ("DeviceString", wintypes.WCHAR * 128),
            ("StateFlags", wintypes.DWORD),
            ("DeviceID", wintypes.WCHAR * 128),
            ("DeviceKey", wintypes.WCHAR * 128),
        ]

    user32 = ctypes.windll.user32
    monitor_rects = _enum_monitor_rects()
    displays: List[RawWinDisplay] = []

    adapter_idx = 0
    while True:
        adapter = _DISPLAY_DEVICEW()
        adapter.cb = ctypes.sizeof(adapter)
        if not user32.EnumDisplayDevicesW(None, adapter_idx, ctypes.byref(adapter), 0):
            break

        if adapter.StateFlags & DISPLAY_DEVICE_ATTACHED_TO_DESKTOP:
            device_name = adapter.DeviceName
            rect, is_primary = monitor_rects.get(
                device_name,
                (Rect(0, 0, 1920, 1080), bool(adapter.StateFlags & DISPLAY_DEVICE_PRIMARY_DEVICE)),
            )

            found_child = False
            mon_idx = 0
            while True:
                mon = _DISPLAY_DEVICEW()
                mon.cb = ctypes.sizeof(mon)
                if not user32.EnumDisplayDevicesW(
                    device_name, mon_idx, ctypes.byref(mon), EDD_GET_DEVICE_INTERFACE_NAME
                ):
                    break
                if mon.StateFlags & DISPLAY_DEVICE_ATTACHED_TO_DESKTOP:
                    found_child = True
                    instance_id, uid = extract_instance_and_uid(mon.DeviceID)
                    displays.append(
                        RawWinDisplay(
                            device_name=device_name,
                            gpu_name=adapter.DeviceString.strip() or "Unknown GPU",
                            monitor_string=mon.DeviceString.strip() or "Generic Monitor",
                            device_id=mon.DeviceID,
                            instance_id=instance_id,
                            uid=uid,
                            rect=rect,
                            is_primary=is_primary,
                            state_flags=mon.StateFlags,
                            adapter_index=adapter_idx,
                        )
                    )
                mon_idx += 1

            # Fallback for virtual adapters that expose an active desktop output without child PnP monitor
            if not found_child:
                displays.append(
                    RawWinDisplay(
                        device_name=device_name,
                        gpu_name=adapter.DeviceString.strip() or "Unknown GPU",
                        monitor_string=adapter.DeviceString.strip() or device_name,
                        device_id=adapter.DeviceID,
                        instance_id=device_name,
                        uid=None,
                        rect=rect,
                        is_primary=is_primary,
                        state_flags=adapter.StateFlags,
                        adapter_index=adapter_idx,
                    )
                )

        adapter_idx += 1

    # Put primary display first, then sort left-to-right for intuitive UI order
    displays.sort(key=lambda d: (not d.is_primary, d.rect.left, d.rect.top, d.device_name))
    return displays
