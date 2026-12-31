"""Tests for macOS CoreGraphics / DisplayServices backend math, display manager integration & autostart."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

from lumina_control.autostart import build_startup_args
from lumina_control.backends.base import BrightnessBackend
from lumina_control.backends.gamma_backend import MIN_GAMMA_SCALE, GammaRampBackend
from lumina_control.backends.macos_backend import build_macos_gamma_tables, parse_cg_display_id
from lumina_control.backends.overlay_backend import OverlayBackend
from lumina_control.config import ConfigStore
from lumina_control.controller import DisplayManager
from lumina_control.i18n import LANG_EN, LANG_ZH, set_language
from lumina_control.models import BackendKind, MonitorInfo, RawWinDisplay, Rect


def test_parse_cg_display_id_and_macos_gamma_tables() -> None:
    assert parse_cg_display_id("CGDisplay:1") == 1
    assert parse_cg_display_id("CGDisplay:69733248") == 69733248
    assert parse_cg_display_id(r"\\.\DISPLAY1") is None
    assert parse_cg_display_id("") is None

    r, g, b = build_macos_gamma_tables(100.0, kelvin=6500)
    assert len(r) == 256 and len(g) == 256 and len(b) == 256
    assert r[0] == 0.0 and abs(r[255] - 1.0) < 1e-6 and abs(b[255] - 1.0) < 1e-6

    r0, g0, b0 = build_macos_gamma_tables(0.0, kelvin=6500)
    assert abs(r0[255] - MIN_GAMMA_SCALE) < 1e-6

    rw, gw, bw = build_macos_gamma_tables(80.0, kelvin=3400)
    assert bw[255] < gw[255] < rw[255]


def test_mac_builtin_backend_labels_and_dual_display_manager(tmp_path: Path) -> None:
    try:
        set_language(LANG_ZH)
        assert BackendKind.MAC_BUILTIN.is_hardware is True
        assert BackendKind.MAC_BUILTIN.short_label == "Apple"
        assert BackendKind.MAC_BUILTIN.label == "Apple 原生背光"

        set_language(LANG_EN)
        assert BackendKind.MAC_BUILTIN.label == "Apple Display"
    finally:
        set_language(LANG_ZH)

    class MockMacBuiltIn(BrightnessBackend):
        kind = BackendKind.MAC_BUILTIN

        def __init__(self) -> None:
            self.levels: Dict[str, float] = {"CGDisplay:1": 75.0}

        def supports(self, monitor: MonitorInfo) -> bool:
            return monitor.device_name == "CGDisplay:1"

        def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
            return int(round(self.levels[monitor.device_name])) if self.supports(monitor) else None

        def set_brightness(self, monitor: MonitorInfo, value: float) -> bool:
            self.levels[monitor.device_name] = float(value)
            return True

    class MockMacGamma(GammaRampBackend):
        def __init__(self) -> None:
            self.applied: Dict[str, tuple[float, int]] = {}

        def supports(self, monitor: MonitorInfo) -> bool:
            return True

        def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
            return int(round(self.applied.get(monitor.device_name, (100.0, 6500))[0]))

        def apply(self, device_name: str, brightness: float, kelvin: int = 6500, *, force: bool = False) -> bool:
            self.applied[device_name] = (brightness, kelvin)
            return True

        def reset_monitor(self, device_name: str) -> None:
            self.applied[device_name] = (100.0, 6500)

        def restore(self) -> None:
            pass

    mac_displays = [
        RawWinDisplay("CGDisplay:1", "Apple M3 GPU", "Built-in Retina Display", "MAC#1", "1", "1", Rect(0, 0, 1512, 982), True, 1, 0),
        RawWinDisplay("CGDisplay:2", "Apple M3 GPU", "DELL U2723QE", "MAC#2", "2", "2", Rect(1512, 0, 4072, 1440), False, 0, 1),
    ]
    builtin = MockMacBuiltIn()
    gamma = MockMacGamma()
    mgr = DisplayManager(
        config_store=ConfigStore(tmp_path / "config.json"),
        win_enumerator=lambda: mac_displays,
        sbc_querier=lambda: [],
        backends={
            BackendKind.MAC_BUILTIN: builtin,
            BackendKind.GAMMA: gamma,
            BackendKind.OVERLAY: OverlayBackend(),
        },
        enable_async_worker=False,
    )
    mons = mgr.refresh()
    assert len(mons) == 2
    assert mons[0].active_backend == BackendKind.MAC_BUILTIN
    assert mons[1].active_backend == BackendKind.GAMMA

    mgr.set_all_brightness(60, async_dispatch=False)
    assert builtin.levels["CGDisplay:1"] == 60.0
    assert gamma.applied["CGDisplay:2"][0] == 60.0

    mgr.set_eye_care_strength(50, async_dispatch=False)
    assert gamma.applied["CGDisplay:1"] == (100.0, 4600)
    assert gamma.applied["CGDisplay:2"] == (60.0, 4600)
    mgr.shutdown()


def test_startup_args_include_hidden_flag() -> None:
    args = build_startup_args()
    assert "--hidden" in args
