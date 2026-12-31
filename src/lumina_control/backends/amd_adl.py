"""AMD ADL DDCBlockAccess backend to bypass broken Windows dxva2 DDC/CI on RX500 cards.

Uses the official AMD Display Library (ADL2) sequence from AMD's GPUOpen
DDCBlockAccess sample:
1. ADL2_Main_Control_Create
2. ADL2_Adapter_AdapterInfo_Get -> map Win32 DeviceName (e.g. \\\\.\\DISPLAY1) to iAdapterIndex
3. ADL2_Display_DisplayInfo_Get -> find connected & mapped display's iDisplayLogicalIndex
4. ADL2_Display_DDCBlockAccess_Get -> send/receive VESA MCCS VCP 0x10 (luminance) packets
"""

from __future__ import annotations

import ctypes
import logging
import sys
import time
from ctypes import POINTER, Structure, byref, c_char, c_char_p, c_int, c_ubyte, c_void_p
from typing import Dict, List, Optional

from ..models import BackendKind, MonitorInfo
from .base import BrightnessBackend

_logger = logging.getLogger(__name__)

ADL_OK = 0
ADL_MAX_PATH = 256
ADL_DISPLAY_DISPLAYINFO_DISPLAYCONNECTED = 0x00000001
ADL_DISPLAY_DISPLAYINFO_DISPLAYMAPPED = 0x00000002

DDC_CI_WRITE_ADDR = 0x6E
DDC_CI_READ_ADDR = 0x6F
DDC_CI_HOST_ADDR = 0x51
VCP_LUMINANCE_CODE = 0x10


class _AdapterInfo(Structure):
    _fields_ = [
        ("iSize", c_int),
        ("iAdapterIndex", c_int),
        ("strUDID", c_char * ADL_MAX_PATH),
        ("iBusNumber", c_int),
        ("iDeviceNumber", c_int),
        ("iFunctionNumber", c_int),
        ("iVendorID", c_int),
        ("strAdapterName", c_char * ADL_MAX_PATH),
        ("strDisplayName", c_char * ADL_MAX_PATH),
        ("iPresent", c_int),
        ("iExist", c_int),
        ("strDriverPath", c_char * ADL_MAX_PATH),
        ("strDriverPathExt", c_char * ADL_MAX_PATH),
        ("strPNPString", c_char * ADL_MAX_PATH),
        ("iOSDisplayIndex", c_int),
    ]


class _ADLDisplayID(Structure):
    _fields_ = [
        ("iDisplayLogicalIndex", c_int),
        ("iDisplayPhysicalIndex", c_int),
        ("iDisplayLogicalAdapterIndex", c_int),
        ("iDisplayPhysicalAdapterIndex", c_int),
    ]


class _ADLDisplayInfo(Structure):
    _fields_ = [
        ("displayID", _ADLDisplayID),
        ("iDisplayControllerIndex", c_int),
        ("strDisplayName", c_char * ADL_MAX_PATH),
        ("strDisplayManufacturerName", c_char * ADL_MAX_PATH),
        ("iDisplayType", c_int),
        ("iDisplayOutputType", c_int),
        ("iDisplayConnector", c_int),
        ("iDisplayInfoMask", c_int),
        ("iDisplayInfoValue", c_int),
    ]


_ADL_MAIN_MALLOC_CALLBACK = ctypes.CFUNCTYPE(c_void_p, c_int)


def build_vcp_get_packet(vcp_code: int = VCP_LUMINANCE_CODE) -> bytes:
    """Build full 6-byte DDCBlockAccess Get VCP Feature packet including leading 0x6E."""
    # AMD DDCBlockAccessDlg.cpp: {0x6E, 0x51, 0x82, 0x01, vcp_code, chk}
    body = bytes([DDC_CI_WRITE_ADDR, DDC_CI_HOST_ADDR, 0x82, 0x01, vcp_code & 0xFF])
    chk = 0
    for b in body:
        chk ^= b
    return body + bytes([chk])


def build_vcp_set_packet(value: int, vcp_code: int = VCP_LUMINANCE_CODE) -> bytes:
    """Build full 8-byte DDCBlockAccess Set VCP Feature packet including leading 0x6E."""
    # AMD DDCBlockAccessDlg.cpp: {0x6E, 0x51, 0x84, 0x03, vcp_code, hi, lo, chk}
    clamped = max(0, min(65535, int(value)))
    hi = (clamped >> 8) & 0xFF
    lo = clamped & 0xFF
    body = bytes([DDC_CI_WRITE_ADDR, DDC_CI_HOST_ADDR, 0x84, 0x03, vcp_code & 0xFF, hi, lo])
    chk = 0
    for b in body:
        chk ^= b
    return body + bytes([chk])


def parse_vcp_reply_packet(data: bytes, expected_vcp: int = VCP_LUMINANCE_CODE) -> Optional[tuple[int, int]]:
    """Parse 11/12-byte DDC/CI VCP Feature Reply -> (current_value, max_value) or None."""
    if len(data) < 10:
        return None
    # Typical reply: [0x6E, 0x88, 0x02, rc, vcp, type, mh, ml, sh, sl, chk]
    # Some drivers strip leading 0x6E and start at 0x88.
    if data[0] == 0x88:
        data = bytes([DDC_CI_WRITE_ADDR]) + data
    elif data[0] != DDC_CI_WRITE_ADDR:
        return None

    if len(data) < 11:
        return None
    if data[1] != 0x88 or data[2] != 0x02:
        return None
    result_code = data[3]
    vcp_code = data[4]
    if result_code != 0 or vcp_code != (expected_vcp & 0xFF):
        return None

    # Validate checksum (XOR of host read address 0x50 + bytes[0..9] == bytes[10])
    chk = 0x50
    for b in data[:10]:
        chk ^= b
    if chk != data[10]:
        return None

    max_val = (data[6] << 8) | data[7]
    cur_val = (data[8] << 8) | data[9]
    return cur_val, max_val


class AmdAdlBackend(BrightnessBackend):
    """Hardware DDC/CI backend using AMD's atiadlxx.dll ADL2_Display_DDCBlockAccess_Get."""

    kind = BackendKind.AMD_ADL

    def __init__(self) -> None:
        self._dll = None
        self._ctx = c_void_p()
        self._initialized = False
        self._alloc_buffers: list[ctypes.Array] = []
        self._malloc_cb = _ADL_MAIN_MALLOC_CALLBACK(self._adl_malloc)
        self._device_to_adapter: Dict[str, int] = {}
        # Resolved (adapter_index, display_logical_index) per monitor_id
        self._resolved_target: Dict[str, tuple[int, int]] = {}
        self._max_values: Dict[str, int] = {}
        self._verified: Dict[str, bool] = {}
        self._try_init()

    def _adl_malloc(self, size: int) -> int:
        buf = (c_ubyte * max(1, size))()
        self._alloc_buffers.append(buf)
        return ctypes.addressof(buf)

    def _try_init(self) -> None:
        if sys.platform != "win32":
            return
        for dll_name in ("atiadlxx.dll", "atiadlxy.dll"):
            try:
                self._dll = ctypes.WinDLL(dll_name)
                _logger.info("Loaded AMD ADL library: %s", dll_name)
                break
            except OSError:
                continue
        if self._dll is None:
            _logger.debug("AMD ADL DLL not present on this machine (atiadlxx/atiadlxy)")
            return

        try:
            create_fn = self._dll.ADL2_Main_Control_Create
            create_fn.argtypes = [_ADL_MAIN_MALLOC_CALLBACK, c_int, POINTER(c_void_p)]
            create_fn.restype = c_int
            rc = create_fn(self._malloc_cb, 1, byref(self._ctx))
            if rc != ADL_OK:
                _logger.warning("ADL2_Main_Control_Create failed with rc=%s", rc)
                return

            num_fn = self._dll.ADL2_Adapter_NumberOfAdapters_Get
            num_fn.argtypes = [c_void_p, POINTER(c_int)]
            num_fn.restype = c_int
            num_adapters = c_int(0)
            rc = num_fn(self._ctx, byref(num_adapters))
            if rc != ADL_OK or num_adapters.value <= 0:
                _logger.warning(
                    "ADL2_Adapter_NumberOfAdapters_Get rc=%s count=%s",
                    rc,
                    num_adapters.value,
                )
                return

            info_fn = self._dll.ADL2_Adapter_AdapterInfo_Get
            info_fn.argtypes = [c_void_p, POINTER(_AdapterInfo), c_int]
            info_fn.restype = c_int
            arr = (_AdapterInfo * num_adapters.value)()
            rc = info_fn(self._ctx, arr, ctypes.sizeof(arr))
            if rc != ADL_OK:
                _logger.warning("ADL2_Adapter_AdapterInfo_Get failed with rc=%s", rc)
                return

            for item in arr:
                disp_name = item.strDisplayName.decode("mbcs", errors="ignore").strip()
                adapter_name = item.strAdapterName.decode("mbcs", errors="ignore").strip()
                if disp_name and item.iPresent:
                    self._device_to_adapter[disp_name.upper()] = item.iAdapterIndex
                    _logger.info(
                        "AMD ADL mapped %s -> adapterIndex=%s (%s)",
                        disp_name,
                        item.iAdapterIndex,
                        adapter_name,
                    )

            self._initialized = True
        except Exception as exc:
            _logger.warning("AMD ADL init failed: %r", exc)
            self._initialized = False

    def _get_connected_display_indices(self, adapter_index: int) -> List[int]:
        """Query ADL2_Display_DisplayInfo_Get for connected & mapped display logical indices."""
        if not self._initialized or self._dll is None:
            return []
        try:
            fn = self._dll.ADL2_Display_DisplayInfo_Get
            fn.argtypes = [
                c_void_p,
                c_int,
                POINTER(c_int),
                POINTER(POINTER(_ADLDisplayInfo)),
                c_int,
            ]
            fn.restype = c_int

            num_displays = c_int(0)
            info_ptr = POINTER(_ADLDisplayInfo)()
            rc = fn(self._ctx, adapter_index, byref(num_displays), byref(info_ptr), 0)
            if rc != ADL_OK or num_displays.value <= 0 or not info_ptr:
                _logger.info(
                    "ADL2_Display_DisplayInfo_Get(adapter=%s) rc=%s num=%s",
                    adapter_index,
                    rc,
                    num_displays.value,
                )
                return []

            required = (
                ADL_DISPLAY_DISPLAYINFO_DISPLAYCONNECTED
                | ADL_DISPLAY_DISPLAYINFO_DISPLAYMAPPED
            )
            candidates: List[int] = []
            for j in range(num_displays.value):
                entry = info_ptr[j]
                val = entry.iDisplayInfoValue
                d_idx = entry.displayID.iDisplayLogicalIndex
                log_adp = entry.displayID.iDisplayLogicalAdapterIndex
                d_name = entry.strDisplayName.decode("mbcs", errors="ignore").strip()
                if (val & required) == required:
                    _logger.info(
                        "AMD ADL active display on adapter=%s: logicalIndex=%s logicalAdapter=%s name=%r flags=%#x",
                        adapter_index,
                        d_idx,
                        log_adp,
                        d_name,
                        val,
                    )
                    if d_idx not in candidates:
                        candidates.append(d_idx)
            return candidates
        except Exception as exc:
            _logger.warning("ADL2_Display_DisplayInfo_Get error: %r", exc)
            return []

    def _ddc_block_access(
        self,
        adapter_index: int,
        display_index: int,
        send_payload: bytes,
        recv_len: int = 0,
    ) -> Optional[bytes]:
        if not self._initialized or self._dll is None:
            return None
        try:
            fn = self._dll.ADL2_Display_DDCBlockAccess_Get
            fn.argtypes = [
                c_void_p,
                c_int,
                c_int,
                c_int,
                c_int,
                c_int,
                c_char_p,
                POINTER(c_int),
                c_char_p,
            ]
            fn.restype = c_int

            send_buf = ctypes.create_string_buffer(send_payload, len(send_payload))
            if recv_len <= 0:
                out_len = c_int(0)
                rc = fn(
                    self._ctx,
                    adapter_index,
                    display_index,
                    0,
                    0,
                    len(send_payload),
                    send_buf,
                    byref(out_len),
                    None,
                )
                if rc != ADL_OK:
                    _logger.info(
                        "AMD ADL DDCBlockAccess write failed (adapter=%s, display=%s) rc=%s",
                        adapter_index,
                        display_index,
                        rc,
                    )
                    return None
                return b""

            recv_buf = ctypes.create_string_buffer(recv_len)
            out_len = c_int(recv_len)
            rc = fn(
                self._ctx,
                adapter_index,
                display_index,
                0,
                0,
                len(send_payload),
                send_buf,
                byref(out_len),
                recv_buf,
            )
            if rc != ADL_OK:
                _logger.info(
                    "AMD ADL DDCBlockAccess read failed (adapter=%s, display=%s) rc=%s",
                    adapter_index,
                    display_index,
                    rc,
                )
                return None
            raw = recv_buf.raw[: max(0, min(recv_len, out_len.value or recv_len))]
            _logger.debug(
                "AMD ADL DDCBlockAccess reply (adapter=%s, display=%s, len=%s): %s",
                adapter_index,
                display_index,
                out_len.value,
                raw.hex(" "),
            )
            return raw
        except Exception as exc:
            _logger.warning("AMD ADL DDCBlockAccess error: %r", exc)
            return None

    def _query_target(self, adapter_index: int, display_index: int) -> Optional[tuple[int, int]]:
        for attempt in range(3):
            w_ok = self._ddc_block_access(
                adapter_index, display_index, build_vcp_get_packet(), recv_len=0
            )
            if w_ok is None:
                time.sleep(0.03)
                continue
            time.sleep(0.045)
            reply = self._ddc_block_access(
                adapter_index,
                display_index,
                bytes([DDC_CI_READ_ADDR]),
                recv_len=12,
            )
            if reply:
                parsed = parse_vcp_reply_packet(reply)
                if parsed is not None and parsed[1] > 0:
                    return parsed
            time.sleep(0.04)
        return None

    def supports(self, monitor: MonitorInfo) -> bool:
        if not self._initialized:
            return False
        if "amd" not in monitor.gpu_name.lower() and "radeon" not in monitor.gpu_name.lower():
            return False
        if monitor.monitor_id in self._verified:
            return self._verified[monitor.monitor_id]

        adapter_idx = self._device_to_adapter.get(monitor.device_name.upper())
        if adapter_idx is None:
            _logger.info("AMD ADL: no adapterIndex mapped for %s", monitor.device_name)
            self._verified[monitor.monitor_id] = False
            return False

        display_indices = self._get_connected_display_indices(adapter_idx)
        if not display_indices:
            # Fallback: try logical display index 0..3 if DisplayInfo_Get returned empty
            display_indices = [0]

        for d_idx in display_indices:
            res = self._query_target(adapter_idx, d_idx)
            if res is not None:
                cur_val, max_val = res
                self._resolved_target[monitor.monitor_id] = (adapter_idx, d_idx)
                self._max_values[monitor.monitor_id] = max_val
                self._verified[monitor.monitor_id] = True
                _logger.info(
                    "AMD ADL DDC/CI SUCCEEDED on %s (adapter=%s, display=%s): brightness=%s/%s",
                    monitor.device_name,
                    adapter_idx,
                    d_idx,
                    cur_val,
                    max_val,
                )
                return True

        self._verified[monitor.monitor_id] = False
        return False

    def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
        target = self._resolved_target.get(monitor.monitor_id)
        if target is None:
            if not self.supports(monitor):
                return None
            target = self._resolved_target.get(monitor.monitor_id)
            if target is None:
                return None
        res = self._query_target(target[0], target[1])
        if res is None:
            return None
        cur_val, max_val = res
        self._max_values[monitor.monitor_id] = max_val
        return max(0, min(100, int(round((cur_val / max_val) * 100))))

    def set_brightness(self, monitor: MonitorInfo, value: int) -> bool:
        target = self._resolved_target.get(monitor.monitor_id)
        if target is None:
            return False
        max_val = self._max_values.get(monitor.monitor_id, 100)
        clamped = max(0, min(100, int(round(value))))
        raw_val = int(round((clamped / 100.0) * max_val))
        pkt = build_vcp_set_packet(raw_val)
        for _ in range(3):
            res = self._ddc_block_access(target[0], target[1], pkt, recv_len=0)
            if res is not None:
                return True
            time.sleep(0.03)
        return False

    def release_if_unused(self) -> None:
        """Destroy ADL2 context immediately if no active monitor uses AMD ADL.

        Keeping an unused ADL session open on legacy Polaris/RX500 drivers can
        interfere with Windows DWM/WDDM power management or TDR stability.
        """
        if not self._resolved_target and self._initialized:
            _logger.info("No monitors use AMD ADL; releasing atiadlxx.dll context cleanly.")
            self.restore()

    def restore(self) -> None:
        if self._initialized and self._dll is not None and self._ctx:
            try:
                destroy_fn = self._dll.ADL2_Main_Control_Destroy
                destroy_fn.argtypes = [c_void_p]
                destroy_fn.restype = c_int
                destroy_fn(self._ctx)
            except Exception:
                pass
            self._initialized = False
        self._alloc_buffers.clear()
