"""Tests for Stage 3 (NOAA solar, Silverstein + CIE S 026 + DES adaptive engine, custom schedule)
and Stage 4 (cross-GPU eye-care color temperature)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Optional

from lumina_control.adaptive.engine import (
    evaluate_schedule,
    evaluate_scientific_model,
    eye_care_strength_to_kelvin,
    kelvin_to_eye_care_strength,
)
from lumina_control.adaptive.solar import compute_solar_state, format_minutes_hhmm
from lumina_control.adaptive.usage_tracker import ScreenUsageTracker
from lumina_control.adaptive.weather import WeatherLightSnapshot
from lumina_control.backends.base import BrightnessBackend
from lumina_control.backends.gamma_backend import GammaRampBackend
from lumina_control.backends.overlay_backend import OverlayBackend
from lumina_control.config import AdaptiveSettings, ConfigStore, SchedulePoint
from lumina_control.controller import DisplayManager
from lumina_control.models import BackendKind, MonitorInfo, RawWinDisplay, Rect

TZ_CN = timezone(timedelta(hours=8))


def test_noaa_solar_beijing_winter_matches_real_sunrise_sunset() -> None:
    noon = datetime(2026, 12, 30, 12, 15, tzinfo=TZ_CN)
    st = compute_solar_state(noon, 39.9042, 116.4074)
    assert 24.0 < st.elevation_deg < 30.0
    assert st.estimated_clear_sky_ghi > 350.0
    # Real Beijing sunrise on Dec 30 is ~07:35, sunset ~16:58 (allow +-8 min for NOAA approx)
    assert st.sunrise_minutes is not None and abs(st.sunrise_minutes - (7 * 60 + 35)) <= 8
    assert st.sunset_minutes is not None and abs(st.sunset_minutes - (16 * 60 + 58)) <= 8
    assert ":" in format_minutes_hhmm(st.sunrise_minutes)

    midnight = datetime(2026, 12, 30, 0, 30, tzinfo=TZ_CN)
    st_night = compute_solar_state(midnight, 39.9042, 116.4074)
    assert st_night.elevation_deg < 0.0
    assert st_night.estimated_clear_sky_ghi == 0.0


def test_scientific_model_responds_to_ambient_circadian_and_fatigue() -> None:
    settings = AdaptiveSettings(
        latitude=39.9042,
        longitude=116.4074,
        min_brightness=20,
        max_brightness=95,
        day_eye_care=0,
        evening_eye_care=80,
        bedtime_hhmm="23:00",
        fatigue_onset_minutes=40,
        fatigue_max_dim_percent=10,
        fatigue_extra_eye_care=15,
        blend_ratio=100,
    )

    sunny_weather = WeatherLightSnapshot(
        shortwave_radiation_wm2=600.0,
        cloud_cover_pct=10.0,
        is_day=True,
        sunrise_minutes=7 * 60 + 35,
        sunset_minutes=16 * 60 + 58,
        fetched_ts=0.0,
    )
    cloudy_weather = WeatherLightSnapshot(
        shortwave_radiation_wm2=80.0,
        cloud_cover_pct=95.0,
        is_day=True,
        sunrise_minutes=7 * 60 + 35,
        sunset_minutes=16 * 60 + 58,
        fetched_ts=0.0,
    )
    night_weather = WeatherLightSnapshot(
        shortwave_radiation_wm2=0.0,
        cloud_cover_pct=20.0,
        is_day=False,
        sunrise_minutes=7 * 60 + 35,
        sunset_minutes=16 * 60 + 58,
        fetched_ts=0.0,
    )

    noon = datetime(2026, 12, 30, 12, 30, tzinfo=TZ_CN)
    late_evening = datetime(2026, 12, 30, 22, 15, tzinfo=TZ_CN)

    dec_sunny = evaluate_scientific_model(noon, settings, weather=sunny_weather, active_usage_minutes=10)
    dec_cloudy = evaluate_scientific_model(noon, settings, weather=cloudy_weather, active_usage_minutes=10)
    dec_fatigue = evaluate_scientific_model(noon, settings, weather=sunny_weather, active_usage_minutes=100)
    dec_night = evaluate_scientific_model(late_evening, settings, weather=night_weather, active_usage_minutes=10)

    # Sunny noon > cloudy noon > late night
    assert dec_sunny.target_brightness > dec_cloudy.target_brightness > dec_night.target_brightness
    # Circadian protection activates strongly before bedtime (Brown et al. 2022 / CIE S 026)
    assert dec_sunny.target_eye_care == 0
    assert dec_night.target_eye_care >= 75
    assert dec_night.target_kelvin <= 3700
    # Prolonged uninterrupted usage triggers gentle dimming + extra warmth
    assert dec_fatigue.target_brightness < dec_sunny.target_brightness
    assert dec_fatigue.target_eye_care > dec_sunny.target_eye_care


def test_baseline_dry_wet_blend_ratio_and_optional_color_temp() -> None:
    late_evening = datetime(2026, 12, 30, 22, 15, tzinfo=TZ_CN)
    night_weather = WeatherLightSnapshot(
        shortwave_radiation_wm2=0.0,
        cloud_cover_pct=15.0,
        is_day=False,
        sunrise_minutes=7 * 60 + 35,
        sunset_minutes=16 * 60 + 58,
        fetched_ts=0.0,
    )

    def _run(blend_ratio: int, control_eye_care: bool = True):
        s = AdaptiveSettings(
            latitude=39.9042,
            longitude=116.4074,
            min_brightness=15,
            max_brightness=95,
            base_brightness=70,
            base_eye_care=15,
            day_eye_care=0,
            evening_eye_care=85,
            bedtime_hhmm="23:00",
            blend_ratio=blend_ratio,
            control_eye_care=control_eye_care,
        )
        return evaluate_scientific_model(late_evening, s, weather=night_weather, active_usage_minutes=10)

    d0 = _run(0)
    d50 = _run(50)
    d100 = _run(100)
    d_no_ec = _run(100, control_eye_care=False)

    # 0% dry/wet blend stays strictly at user's hardware baseline
    assert d0.target_brightness == 70
    assert d0.target_eye_care == 15

    # 100% blend equals full scientific output
    assert d100.target_brightness == d100.raw_scientific_brightness
    assert d100.target_eye_care == d100.raw_scientific_eye_care
    assert d100.target_brightness < 70
    assert d100.target_eye_care > 70

    # 50% blend sits halfway between baseline and full scientific output
    expected_mid_b = int(round((70 + d100.raw_scientific_brightness) / 2.0))
    expected_mid_e = int(round((15 + d100.raw_scientific_eye_care) / 2.0))
    assert d50.target_brightness == expected_mid_b
    assert d50.target_eye_care == expected_mid_e

    # Disabling scientific color temperature keeps manual baseline eye-care even at 100% blend
    assert d_no_ec.target_brightness == d100.target_brightness
    assert d_no_ec.target_eye_care == 15
    assert "色温科学调节已关闭" in d_no_ec.summary


def test_custom_schedule_smooth_cyclic_interpolation() -> None:
    pts = [
        SchedulePoint("08:00", 80, 0),
        SchedulePoint("20:00", 40, 80),
    ]
    b_start, e_start = evaluate_schedule(datetime(2026, 12, 30, 8, 0, tzinfo=TZ_CN), pts)
    assert b_start == 80 and e_start == 0

    # Halfway between 08:00 and 20:00 is 14:00 -> cosine midpoint = exact average (60, 40)
    b_mid, e_mid = evaluate_schedule(datetime(2026, 12, 30, 14, 0, tzinfo=TZ_CN), pts)
    assert b_mid == 60 and e_mid == 40

    # Across midnight midpoint: 02:00 is halfway between 20:00 and 08:00 -> (60, 40)
    b_night_mid, e_night_mid = evaluate_schedule(datetime(2026, 12, 30, 2, 0, tzinfo=TZ_CN), pts)
    assert b_night_mid == 60 and e_night_mid == 40


def test_screen_usage_tracker_accumulates_resets_and_reminds() -> None:
    fake_now = [1000.0]
    fake_idle = [0.0]

    tracker = ScreenUsageTracker(
        idle_reset_seconds=180.0,
        idle_provider=lambda: fake_idle[0],
        clock=lambda: fake_now[0],
    )

    # 21 minutes of active work in 60s steps
    for _ in range(21):
        fake_now[0] += 60.0
        tracker.tick()

    assert tracker.active_minutes >= 20.9
    assert tracker.check_break_reminder(20) == 20
    # Second check at same milestone must not spam
    assert tracker.check_break_reminder(20) is None

    # User takes a 4-minute break -> continuous usage resets to 0
    fake_idle[0] = 240.0
    fake_now[0] += 60.0
    tracker.tick()
    assert tracker.active_minutes == 0.0


def test_eye_care_kelvin_roundtrip_and_cross_gpu_application(tmp_path: Path) -> None:
    assert eye_care_strength_to_kelvin(0) == 6500
    assert eye_care_strength_to_kelvin(100) == 2700
    assert kelvin_to_eye_care_strength(eye_care_strength_to_kelvin(60)) == 60

    class MockGamma(GammaRampBackend):
        def __init__(self) -> None:
            self.applied: Dict[str, tuple[float, int]] = {}
            self.reset_calls: list[str] = []

        def supports(self, monitor: MonitorInfo) -> bool:
            return True

        def get_brightness(self, monitor: MonitorInfo) -> Optional[int]:
            return int(round(self.applied.get(monitor.device_name, (100.0, 6500))[0]))

        def apply(self, device_name: str, brightness: float, kelvin: int = 6500) -> bool:
            self.applied[device_name] = (brightness, kelvin)
            return True

        def reset_monitor(self, device_name: str) -> None:
            self.reset_calls.append(device_name)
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
    # Set RX550 (Gamma monitor) brightness to 70%
    mgr.set_brightness(mons[1].monitor_id, 70, async_dispatch=False)
    # Set eye-care strength to 50% (4600K) across BOTH Intel (DDC/CI) and RX550 (Gamma)
    mgr.set_eye_care_strength(50, async_dispatch=False)

    # Intel DDC/CI monitor gets pure color filter (brightness=100, kelvin=4600)
    assert mock_gamma.applied[r"\\.\DISPLAY7"] == (100.0, 4600)
    # RX550 Gamma monitor merges brightness=70 + kelvin=4600 in one LUT
    assert mock_gamma.applied[r"\\.\DISPLAY1"] == (70.0, 4600)

    # Pausing eye-care immediately restores 6500K while keeping RX550 at 70% brightness!
    mgr.set_eye_care_paused(True, async_dispatch=False)
    assert mock_gamma.applied[r"\\.\DISPLAY7"] == (100.0, 6500)
    assert mock_gamma.applied[r"\\.\DISPLAY1"] == (70.0, 6500)
    mgr.shutdown()
