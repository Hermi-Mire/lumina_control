"""Core data models for displays, GPU bindings, and brightness control backends."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from .config import MonitorCalibration
from .i18n import L


class BackendKind(str, Enum):
    """Supported brightness control backends ordered from hardware to software."""

    WMI = "wmi"
    MAC_BUILTIN = "mac_builtin"
    DDC_CI = "ddc_ci"
    AMD_ADL = "amd_adl"
    GAMMA = "gamma"
    OVERLAY = "overlay"

    @property
    def label(self) -> str:
        labels = {
            BackendKind.WMI: L("硬件 WMI", "Hardware WMI"),
            BackendKind.MAC_BUILTIN: L("Apple 原生背光", "Apple Display"),
            BackendKind.DDC_CI: L("硬件 DDC/CI", "Hardware DDC/CI"),
            BackendKind.AMD_ADL: L("AMD ADL 硬件", "Hardware AMD ADL"),
            BackendKind.GAMMA: L("Gamma 软调光", "Gamma Software"),
            BackendKind.OVERLAY: L("遮罩软调光", "Overlay Software"),
        }
        return labels[self]

    @property
    def short_label(self) -> str:
        labels = {
            BackendKind.WMI: "WMI",
            BackendKind.MAC_BUILTIN: "Apple",
            BackendKind.DDC_CI: "DDC/CI",
            BackendKind.AMD_ADL: "ADL",
            BackendKind.GAMMA: "Gamma",
            BackendKind.OVERLAY: L("遮罩", "Overlay"),
        }
        return labels[self]

    @property
    def is_hardware(self) -> bool:
        return self in {
            BackendKind.WMI,
            BackendKind.MAC_BUILTIN,
            BackendKind.DDC_CI,
            BackendKind.AMD_ADL,
        }


@dataclass(frozen=True)
class Rect:
    """Virtual desktop bounding rectangle for a monitor (in physical pixels)."""

    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return max(0, self.right - self.left)

    @property
    def height(self) -> int:
        return max(0, self.bottom - self.top)


@dataclass
class RawWinDisplay:
    """Raw Windows display descriptor collected via Win32 Display APIs."""

    device_name: str  # e.g. r"\\.\DISPLAY1"
    gpu_name: str  # e.g. "Radeon RX550/550 Series" or "Intel(R) UHD Graphics 730"
    monitor_string: str  # e.g. "Generic PnP Monitor"
    device_id: str  # e.g. r"\\?\DISPLAY#AOC2490#5&...&UID772#{...}"
    instance_id: str  # e.g. "5&...&UID772"
    uid: Optional[str]  # e.g. "772"
    rect: Rect
    is_primary: bool
    state_flags: int = 0
    adapter_index: int = 0


@dataclass
class MonitorInfo:
    """Unified monitor entity merging Win32 GPU topology with control backends."""

    monitor_id: str  # Session-unique ID across identical monitor models
    stable_key: str  # Persistent key for config.json (serial -> UID -> device_name)
    display_name: str  # Final user-facing name (custom name or disambiguated EDID/model)
    raw_name: str  # EDID/model name before disambiguation & custom rename
    gpu_name: str
    device_name: str  # Win32 GDI device name, e.g. \\.\DISPLAY1
    rect: Rect
    is_primary: bool = False
    serial: Optional[str] = None
    uid: Optional[str] = None
    instance_id: str = ""
    manufacturer: Optional[str] = None
    edid_name: Optional[str] = None
    custom_name: str = ""
    hidden: bool = False
    active_backend: BackendKind = BackendKind.GAMMA
    available_backends: list[BackendKind] = field(default_factory=list)
    brightness: int = 100  # Logical UI brightness [0..100]
    eye_care_strength: int = 0  # Per-monitor eye-care warmth intensity [0..100]
    calibration: MonitorCalibration = field(default_factory=MonitorCalibration)
    color_temp_k: int = 6500  # Current effective CCT in Kelvin
    diagnostic_notes: list[str] = field(default_factory=list)
