"""Tests for v0.5.0/v0.6.0: southern hemisphere city solar, per-monitor eye-care, feedback zip & plugins."""

from __future__ import annotations

import json
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Optional

from lumina_control.adaptive.solar import compute_solar_state
from lumina_control.autostart import build_startup_command
from lumina_control.backends.base import BrightnessBackend
from lumina_control.backends.gamma_backend import GammaRampBackend
from lumina_control.backends.overlay_backend import OverlayBackend
from lumina_control.config import ConfigStore
from lumina_control.controller import DisplayManager
from lumina_control.extensions import VisionWellnessStub, WebhookSmartHomeProvider
from lumina_control.feedback import (
    build_github_issue_url,
    create_feedback_bundle,
    sanitize_config_for_feedback,
)
from lumina_control.models import BackendKind, MonitorInfo, RawWinDisplay, Rect


def test_southern_hemisphere_australia_city_solar() -> None:
    # Sydney city center coordinates (4 decimals, no device GPS)
    lat, lon = -33.8688, 151.2093

    # Sydney in late December (AEDT UTC+11): midsummer long day (~14.4 hours)
    tz_syd = timezone(timedelta(hours=11))
    noon_syd = datetime(2026, 12, 30, 12, 30, tzinfo=tz_syd)
    st = compute_solar_state(noon_syd, lat, lon)
    assert st.elevation_deg > 70.0
    assert st.sunrise_minutes is not None and st.sunset_minutes is not None
    day_length_hours = (st.sunset_minutes - st.sunrise_minutes) / 60.0
    assert 13.5 < day_length_hours < 15.0


def test_per_monitor_independent_eye_care_and_pause_resume(tmp_path: Path) -> None:
    class MockGamma(GammaRampBackend):
        def __init__(self) -> None:
            self.applied: Dict[str, tuple[float, int]] = {}

        def supports(self, monitor: MonitorInfo) -> bool:
            return True

        def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
            return int(round(self.applied.get(monitor.device_name, (100.0, 6500))[0]))

        def apply(self, device_name: str, brightness: float, kelvin: int = 6500) -> bool:
            self.applied[device_name] = (brightness, kelvin)
            return True

        def reset_monitor(self, device_name: str) -> None:
            self.applied[device_name] = (100.0, 6500)

        def restore(self) -> None:
            pass

    class MockDdc(BrightnessBackend):
        kind = BackendKind.DDC_CI

        def supports(self, monitor: MonitorInfo) -> bool:
            return monitor.device_name == r"\\.\DISPLAY7"

        def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
            return 60 if self.supports(monitor) else None

        def set_brightness(self, monitor: MonitorInfo, value: float) -> bool:
            return True

    win_displays = [
        RawWinDisplay(r"\\.\DISPLAY7", "Intel UHD 730", "Q2490W1", "", "", "16433", Rect(0, 0, 1440, 2560), True),
        RawWinDisplay(r"\\.\DISPLAY1", "Radeon RX550", "Q2490W1", "", "", "772", Rect(-2560, 642, 0, 2082), False),
    ]
    mock_gamma = MockGamma()
    mgr = DisplayManager(
        config_store=ConfigStore(tmp_path / "config.json"),
        win_enumerator=lambda: win_displays,
        sbc_querier=lambda: [],
        backends={
            BackendKind.DDC_CI: MockDdc(),
            BackendKind.GAMMA: mock_gamma,
            BackendKind.OVERLAY: OverlayBackend(),
        },
        enable_async_worker=False,
    )
    mons = mgr.refresh()
    intel_id, rx_id = mons[0].monitor_id, mons[1].monitor_id

    # Set independent eye-care intensities: Intel=20% (5740K), RX550=80% (3460K)
    mgr.set_monitor_eye_care(intel_id, 20, async_dispatch=False)
    mgr.set_monitor_eye_care(rx_id, 80, async_dispatch=False)
    assert mock_gamma.applied[r"\\.\DISPLAY7"] == (100.0, 5740)
    assert mock_gamma.applied[r"\\.\DISPLAY1"] == (100.0, 3460)
    assert mgr.eye_care_strength == 50  # average of 20 and 80

    # Pause -> both 6500K; Resume -> each restores its own independent warmth
    mgr.set_eye_care_paused(True, async_dispatch=False)
    assert mock_gamma.applied[r"\\.\DISPLAY7"][1] == 6500
    assert mock_gamma.applied[r"\\.\DISPLAY1"][1] == 6500

    mgr.set_eye_care_paused(False, async_dispatch=False)
    assert mock_gamma.applied[r"\\.\DISPLAY7"][1] == 5740
    assert mock_gamma.applied[r"\\.\DISPLAY1"][1] == 3460
    mgr.shutdown()


def test_feedback_bundle_sanitizes_privacy_and_builds_issue_url(tmp_path: Path, monkeypatch) -> None:
    from lumina_control import logging_setup

    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    log_file = log_dir / "lumina_control.log"
    log_file.write_text("sample debug line\n", encoding="utf-8")
    monkeypatch.setattr(logging_setup, "_LOG_PATH", log_file)

    store = ConfigStore(tmp_path / "config.json")
    store.config.adaptive.latitude = 39.9042
    store.config.adaptive.longitude = 116.4074
    store.config.adaptive.smart_home_webhook_url = "https://secret.local/webhook/token123"
    mgr = DisplayManager(
        config_store=store,
        win_enumerator=lambda: [],
        sbc_querier=lambda: [],
        backends={BackendKind.OVERLAY: OverlayBackend()},
        enable_async_worker=False,
    )
    mgr.refresh()

    sanitized = sanitize_config_for_feedback(mgr.config.to_dict())
    assert sanitized["adaptive"]["latitude"] == 39.9042
    assert sanitized["adaptive"]["longitude"] == 116.4074
    assert sanitized["adaptive"]["smart_home_webhook_url"] == "<REDACTED>"

    bundle = create_feedback_bundle(mgr)
    assert bundle.exists()
    with zipfile.ZipFile(bundle, "r") as zf:
        names = set(zf.namelist())
        assert "diagnose_latest.txt" in names
        assert "config_sanitized.json" in names
        assert "lumina_control.log" in names
        cfg_data = json.loads(zf.read("config_sanitized.json").decode("utf-8"))
        assert cfg_data["adaptive"]["smart_home_webhook_url"] == "<REDACTED>"

    url = build_github_issue_url(mgr, bundle)
    assert "issues/new?" in url
    assert bundle.name in url
    mgr.shutdown()


def test_extensions_and_autostart_command() -> None:
    cmd = build_startup_command()
    assert "--hidden" in cmd

    sh = WebhookSmartHomeProvider("")
    assert sh.is_enabled() is False
    vw = VisionWellnessStub()
    assert vw.is_running is False
