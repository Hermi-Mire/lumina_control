"""Regression tests for v0.8.0: backend-switch panel sync, Gamma LUT self-heal & coalesced writes."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from lumina_control.backends.gamma_backend import (
    GammaRampBackend,
    build_gamma_ramp,
    ramps_differ_significantly,
)
from lumina_control.backends.overlay_backend import OverlayBackend
from lumina_control.config import ConfigStore
from lumina_control.controller import DisplayManager
from lumina_control.models import BackendKind, MonitorInfo, RawWinDisplay, Rect


def test_ramps_differ_significantly_detects_os_reset() -> None:
    linear_default = build_gamma_ramp(100.0, kelvin=6500)
    dimmed_warm = build_gamma_ramp(55.0, kelvin=4200)
    nearly_same = build_gamma_ramp(55.1, kelvin=4200)

    assert ramps_differ_significantly(linear_default, dimmed_warm) is True
    assert ramps_differ_significantly(dimmed_warm, nearly_same) is False


def test_switch_backend_preserves_brightness_and_eyecare_warmth(tmp_path: Path) -> None:
    class MockGamma(GammaRampBackend):
        def __init__(self) -> None:
            self.calls: List[tuple[str, float, int]] = []
            self.applied: Dict[str, tuple[float, int]] = {}

        def supports(self, monitor: MonitorInfo) -> bool:
            return True

        def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
            return int(round(self.applied.get(monitor.device_name, (100.0, 6500))[0]))

        def apply(self, device_name: str, brightness: float, kelvin: int = 6500, *, force: bool = False) -> bool:
            self.calls.append((device_name, brightness, kelvin))
            self.applied[device_name] = (brightness, kelvin)
            return True

        def reset_monitor(self, device_name: str) -> None:
            self.applied[device_name] = (100.0, 6500)

        def restore(self) -> None:
            pass

    overlay_events: List[tuple[str, float]] = []
    mock_gamma = MockGamma()
    overlay = OverlayBackend(hook=lambda mid, _rect, val: overlay_events.append((mid, val)))

    mgr = DisplayManager(
        config_store=ConfigStore(tmp_path / "config.json"),
        win_enumerator=lambda: [
            RawWinDisplay(r"\\.\DISPLAY1", "Radeon RX550", "Q2490W1", "", "", "772", Rect(0, 0, 2560, 1440), True)
        ],
        sbc_querier=lambda: [],
        backends={BackendKind.GAMMA: mock_gamma, BackendKind.OVERLAY: overlay},
        enable_async_worker=False,
    )
    mons = mgr.refresh()
    mid = mons[0].monitor_id

    # Set 50% brightness + 50% eye-care (4600K) on Gamma
    mgr.set_brightness(mid, 50, async_dispatch=False)
    mgr.set_eye_care_strength(50, async_dispatch=False)
    assert mock_gamma.applied[r"\\.\DISPLAY1"] == (50.0, 4600)

    # Switch Gamma -> Overlay: must keep 50% brightness on Overlay AND keep 4600K warmth on Gamma!
    assert mgr.switch_backend(mid, BackendKind.OVERLAY) is True
    mon = mgr.get_monitor(mid)
    assert mon is not None
    assert mon.active_backend == BackendKind.OVERLAY
    assert mon.brightness == 50
    assert overlay_events[-1] == (mid, 50.0)
    assert mock_gamma.applied[r"\\.\DISPLAY1"] == (100.0, 4600)

    # Switch back Overlay -> Gamma: resets Overlay to 100%, applies 50% + 4600K atomically on Gamma
    assert mgr.switch_backend(mid, BackendKind.GAMMA) is True
    assert overlay_events[-1] == (mid, 100.0)
    assert mock_gamma.applied[r"\\.\DISPLAY1"] == (50.0, 4600)
    mgr.shutdown()


def test_gamma_self_heal_and_coalesced_state_write(tmp_path: Path) -> None:
    class HealableMockGamma(GammaRampBackend):
        def __init__(self) -> None:
            self.healed_calls: List[tuple[str, float, int]] = []
            self.write_count = 0

        def supports(self, monitor: MonitorInfo) -> bool:
            return True

        def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
            return 100

        def apply(self, device_name: str, brightness: float, kelvin: int = 6500, *, force: bool = False) -> bool:
            self.write_count += 1
            return True

        def verify_and_heal(self, device_name: str, expected_brightness: float, expected_kelvin: int) -> bool:
            self.healed_calls.append((device_name, expected_brightness, expected_kelvin))
            return True

        def restore(self) -> None:
            pass

    mock_gamma = HealableMockGamma()
    mgr = DisplayManager(
        config_store=ConfigStore(tmp_path / "config.json"),
        win_enumerator=lambda: [
            RawWinDisplay(r"\\.\DISPLAY1", "Radeon RX550", "Q2490W1", "", "", "772", Rect(0, 0, 2560, 1440), True)
        ],
        sbc_querier=lambda: [],
        backends={BackendKind.GAMMA: mock_gamma, BackendKind.OVERLAY: OverlayBackend()},
        enable_async_worker=False,
    )
    mons = mgr.refresh()
    mid = mons[0].monitor_id
    mgr.set_brightness(mid, 60, async_dispatch=False)
    mgr.set_eye_care_strength(50, async_dispatch=False)

    # Coalesced state-only eye-care prefix must NOT perform an extra Gamma write for Gamma-backed monitor
    before_writes = mock_gamma.write_count
    assert mgr._apply_output_now(f"__eye_care_state__:{mid}", 80.0) is True
    assert mock_gamma.write_count == before_writes
    assert mgr.get_monitor(mid).color_temp_k == 3460

    # Verify self-heal invokes verify_and_heal with exact calibrated brightness & kelvin when settled
    healed = mgr.verify_and_heal_gamma()
    assert healed == 1
    assert mock_gamma.healed_calls[-1] == (r"\\.\DISPLAY1", 60.0, 4600)

    # While a slow adaptive glide is in progress, verify_and_heal_gamma MUST skip to prevent flashing!
    mgr._transition.set_target(mid, 30.0, is_hardware=False, tau_override=3.5, max_rate_per_sec=1.2)
    assert mgr._transition.is_monitor_transitioning(mid) is True
    prev_len = len(mock_gamma.healed_calls)
    assert mgr.verify_and_heal_gamma() == 0
    assert len(mock_gamma.healed_calls) == prev_len
    mgr.shutdown()
