"""Tests for multi-GPU discovery, EDID naming, calibration, failover, and smooth sync."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Dict, Optional

from lumina_control.backends.base import BrightnessBackend
from lumina_control.backends.overlay_backend import OverlayBackend
from lumina_control.config import ConfigStore, MonitorCalibration
from lumina_control.controller import DisplayManager, match_sbc_info
from lumina_control.models import BackendKind, MonitorInfo, RawWinDisplay, Rect

# Real EDID captured from the user's AOC Q2490W1 monitors
_AOC_EDID_1 = (
    "00ffffffffffff0005e39024250100002521010380351e782add75a5554e9d270b5054bfef00"
    "d1c0b30095008180814081c001010101565e00a0a0a02950302035000f282100001e000000fd"
    "00324c1e721e000a202020202020000000fc00513234393057310a2020202020000000ff0041"
    "5039303333375a303032393301b2"
)
_AOC_EDID_2 = (
    "00ffffffffffff0005e39024890000002021010380351e782add75a5554e9d270b5054bfef00"
    "d1c0b30095008180814081c001010101565e00a0a0a02950302035000f282100001e000000fd"
    "00324c1e721e000a202020202020000000fc00513234393057310a2020202020000000ff0041"
    "5039303333325a3030313337015c"
)


class FakeBackend(BrightnessBackend):
    def __init__(
        self,
        kind: BackendKind,
        supported_devices: set[str],
        initial_values: Optional[Dict[str, float]] = None,
        fail_on_set: Optional[set[str]] = None,
    ) -> None:
        self.kind = kind
        self.supported_devices = supported_devices
        self.values: Dict[str, float] = dict(initial_values or {})
        self.fail_on_set = set(fail_on_set or set())
        self.set_calls: list[tuple[str, float]] = []
        self.restored = False

    def supports(self, monitor: MonitorInfo) -> bool:
        return monitor.device_name in self.supported_devices

    def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
        if not self.supports(monitor):
            return None
        return int(round(self.values.get(monitor.device_name, 100.0)))

    def set_brightness(self, monitor: MonitorInfo, value: float) -> bool:
        self.set_calls.append((monitor.device_name, value))
        if monitor.device_name in self.fail_on_set:
            return False
        self.values[monitor.device_name] = value
        return True

    def restore(self) -> None:
        self.restored = True


def _make_dual_aoc_setup():
    """Reproduce Issue #44 setup: two identical AOC Q2490W1 monitors on RX550 + Intel UHD 730."""
    win_displays = [
        RawWinDisplay(
            device_name=r"\\.\DISPLAY1",
            gpu_name="Radeon RX550/550 Series",
            monitor_string="Generic PnP Monitor",
            device_id=r"\\?\DISPLAY#AOC2490#5&1111&0&UID772#{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}",
            instance_id="5&1111&0&UID772",
            uid="772",
            rect=Rect(0, 0, 2560, 1440),
            is_primary=True,
        ),
        RawWinDisplay(
            device_name=r"\\.\DISPLAY2",
            gpu_name="Intel(R) UHD Graphics 730",
            monitor_string="Generic PnP Monitor",
            device_id=r"\\?\DISPLAY#AOC2490#5&2222&0&UID20529#{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}",
            instance_id="5&2222&0&UID20529",
            uid="20529",
            rect=Rect(2560, 0, 5120, 1440),
            is_primary=False,
        ),
    ]
    sbc_infos = [
        {
            "name": "AOC Generic Monitor",
            "serial": "AP90337Z00293",
            "uid": "772",
            "edid": _AOC_EDID_1,
            "manufacturer": "AOC",
            "method": "vcp",
            "index": 0,
        },
        {
            "name": "AOC Generic Monitor",
            "serial": "AP90332Z00137",
            "uid": "20529",
            "edid": _AOC_EDID_2,
            "manufacturer": "AOC",
            "method": "vcp",
            "index": 1,
        },
    ]
    return win_displays, sbc_infos


def test_match_sbc_info_distinguishes_identical_models_by_uid() -> None:
    win_displays, sbc_infos = _make_dual_aoc_setup()
    matched = match_sbc_info(win_displays, sbc_infos)
    assert matched[r"\\.\DISPLAY1"]["serial"] == "AP90337Z00293"
    assert matched[r"\\.\DISPLAY2"]["serial"] == "AP90332Z00137"


def test_mixed_gpu_edid_naming_failover_and_linked_sync(tmp_path: Path) -> None:
    win_displays, sbc_infos = _make_dual_aoc_setup()

    ddc = FakeBackend(
        BackendKind.DDC_CI,
        supported_devices={r"\\.\DISPLAY2"},
        initial_values={r"\\.\DISPLAY2": 70.0},
    )
    amd_adl = FakeBackend(BackendKind.AMD_ADL, supported_devices=set())
    gamma = FakeBackend(
        BackendKind.GAMMA,
        supported_devices={r"\\.\DISPLAY1", r"\\.\DISPLAY2"},
        initial_values={r"\\.\DISPLAY1": 80.0, r"\\.\DISPLAY2": 100.0},
    )
    overlay = OverlayBackend()

    manager = DisplayManager(
        config_store=ConfigStore(tmp_path / "config.json"),
        win_enumerator=lambda: win_displays,
        sbc_querier=lambda: sbc_infos,
        backends={
            BackendKind.WMI: FakeBackend(BackendKind.WMI, set()),
            BackendKind.DDC_CI: ddc,
            BackendKind.AMD_ADL: amd_adl,
            BackendKind.GAMMA: gamma,
            BackendKind.OVERLAY: overlay,
        },
        enable_async_worker=False,
    )

    mons = manager.refresh()
    assert len(mons) == 2

    rx550_mon, intel_mon = mons[0], mons[1]
    assert rx550_mon.edid_name == "Q2490W1"
    assert intel_mon.edid_name == "Q2490W1"
    assert "Q2490W1 #1" in rx550_mon.display_name and "0293" in rx550_mon.display_name
    assert "Q2490W1 #2" in intel_mon.display_name and "0137" in intel_mon.display_name

    # RX550 falls back to Gamma; Intel uses hardware DDC/CI
    assert rx550_mon.active_backend == BackendKind.GAMMA
    assert intel_mon.active_backend == BackendKind.DDC_CI
    assert rx550_mon.brightness == 80
    assert intel_mon.brightness == 70

    # Custom rename & balance calibration
    manager.update_monitor_preferences(
        rx550_mon.monitor_id,
        custom_name="左横屏 (RX550)",
        calibration=MonitorCalibration(min_output=10.0, mid_output=40.0, max_output=90.0),
    )
    assert rx550_mon.display_name == "左横屏 (RX550)"

    # Linked delta (+10) shifts both displays via their respective backends
    updated = manager.apply_linked_delta(10, async_dispatch=False)
    assert updated[rx550_mon.monitor_id] == 90
    assert updated[intel_mon.monitor_id] == 80
    # Logical 90% on calibrated curve [min=10, mid=40, max=90] -> 40 + (90-40)*(40/50) = 80.0
    assert abs(gamma.values[r"\\.\DISPLAY1"] - 80.0) < 0.01
    assert abs(ddc.values[r"\\.\DISPLAY2"] - 80.0) < 0.01

    manager.shutdown()
    assert gamma.restored is True


def test_runtime_hardware_failover_to_gamma(tmp_path: Path) -> None:
    win_displays, sbc_infos = _make_dual_aoc_setup()
    ddc = FakeBackend(
        BackendKind.DDC_CI,
        supported_devices={r"\\.\DISPLAY2"},
        initial_values={r"\\.\DISPLAY2": 70.0},
        fail_on_set={r"\\.\DISPLAY2"},
    )
    gamma = FakeBackend(
        BackendKind.GAMMA,
        supported_devices={r"\\.\DISPLAY1", r"\\.\DISPLAY2"},
    )
    manager = DisplayManager(
        config_store=ConfigStore(tmp_path / "config.json"),
        win_enumerator=lambda: win_displays,
        sbc_querier=lambda: sbc_infos,
        backends={
            BackendKind.DDC_CI: ddc,
            BackendKind.GAMMA: gamma,
            BackendKind.OVERLAY: OverlayBackend(),
        },
        enable_async_worker=False,
    )
    mons = manager.refresh()
    intel_mon = mons[1]
    assert intel_mon.active_backend == BackendKind.DDC_CI

    ok = manager.set_brightness(intel_mon.monitor_id, 45, async_dispatch=False)
    assert ok is True
    assert intel_mon.active_backend == BackendKind.GAMMA
    assert abs(gamma.values[r"\\.\DISPLAY2"] - 45.0) < 0.01
    manager.shutdown()


def test_smooth_async_transition_reaches_target_smoothly(tmp_path: Path) -> None:
    win_displays, sbc_infos = _make_dual_aoc_setup()
    gamma = FakeBackend(
        BackendKind.GAMMA,
        supported_devices={r"\\.\DISPLAY1", r"\\.\DISPLAY2"},
        initial_values={r"\\.\DISPLAY1": 100.0},
    )
    store = ConfigStore(tmp_path / "config.json")
    store.config.transition.time_constant_sec = 0.04  # Fast for unit test
    manager = DisplayManager(
        config_store=store,
        win_enumerator=lambda: win_displays,
        sbc_querier=lambda: sbc_infos,
        backends={
            BackendKind.GAMMA: gamma,
            BackendKind.OVERLAY: OverlayBackend(),
        },
        enable_async_worker=True,
    )
    mons = manager.refresh()
    mid = mons[0].monitor_id

    manager.set_brightness(mid, 20, async_dispatch=True)
    time.sleep(0.35)

    assert abs(gamma.values[r"\\.\DISPLAY1"] - 20.0) < 0.2
    # Should have emitted multiple intermediate floating-point frames (non-linear smooth ramp)
    assert len(gamma.set_calls) >= 4
    # Strictly descending toward 20
    vals = [v for _, v in gamma.set_calls]
    assert vals[0] > vals[-1]
    manager.shutdown()
