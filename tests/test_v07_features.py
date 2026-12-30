"""Tests for v0.7.0: imperceptible rate-limited adaptive glide & Chinese/English bilingual UI."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List

from lumina_control.adaptive.engine import evaluate_scientific_model
from lumina_control.adaptive.weather import WeatherLightSnapshot
from lumina_control.backends.base import BrightnessBackend
from lumina_control.config import AdaptiveSettings, AppConfig, ConfigStore
from lumina_control.controller import DisplayManager
from lumina_control.i18n import LANG_EN, LANG_ZH, L, get_language, set_language
from lumina_control.models import BackendKind, MonitorInfo, RawWinDisplay, Rect
from lumina_control.transition import SmoothTransitionEngine, step_exponential_ease
from lumina_control.ui.hotkey_edit import validate_hotkey_string


def test_imperceptible_adaptive_slew_rate_limits_step_size() -> None:
    # A sudden 30% adaptive drop with max_rate_per_sec=1.2 must move <= 1.2%/sec
    val = 80.0
    dt = 1.0 / 30.0  # 30Hz step
    for _ in range(30):  # 1 full second
        nxt = step_exponential_ease(val, 50.0, dt, tau=3.5, max_rate_per_sec=1.2, epsilon=0.04)
        assert abs(nxt - val) <= 1.2 * dt + 1e-6
        val = nxt

    # After 1 second of imperceptible glide, brightness moved ~1.2% (nowhere near jumping to 50%)
    assert 78.5 <= val <= 79.2

    # By contrast, manual interactive drag (no rate cap, tau=0.12s) catches up rapidly in 0.25s
    manual_val = 80.0
    for _ in range(15):  # 0.5s at 30Hz
        manual_val = step_exponential_ease(manual_val, 50.0, dt, tau=0.12, max_rate_per_sec=None)
    assert manual_val < 52.0


def test_adaptive_glide_async_engine_and_manual_interrupt(tmp_path: Path) -> None:
    writes: List[float] = []

    class RecordingSoftBackend(BrightnessBackend):
        kind = BackendKind.GAMMA

        def supports(self, monitor: MonitorInfo) -> bool:
            return True

        def get_brightness(self, monitor: MonitorInfo):
            return 80

        def set_brightness(self, monitor: MonitorInfo, value: float) -> bool:
            writes.append(value)
            return True

    store = ConfigStore(tmp_path / "config.json")
    store.config.transition.adaptive_fade_rate = 1.2
    mgr = DisplayManager(
        config_store=store,
        win_enumerator=lambda: [
            RawWinDisplay(r"\\.\DISPLAY1", "Radeon RX550", "Q2490W1", "", "", "1", Rect(0, 0, 1920, 1080), True)
        ],
        sbc_querier=lambda: [],
        backends={BackendKind.GAMMA: RecordingSoftBackend()},
        enable_async_worker=True,
    )
    try:
        mons = mgr.refresh()
        # Adaptive drop from 80% -> 40% should glide gently (~1.2%/s), NOT jump down in 0.25s
        mgr.set_all_brightness(40, async_dispatch=True, source="adaptive")
        time.sleep(0.30)
        assert len(writes) >= 2
        assert writes[-1] > 78.0  # Imperceptible glide: <2% drop in 0.3s
        # Check successive deltas are ultra-fine (<0.3% per write)
        for a, b in zip(writes, writes[1:]):
            assert abs(b - a) < 0.35

        # Manual user input immediately overrides slow glide and catches up swiftly
        mgr.set_brightness(mons[0].monitor_id, 20, async_dispatch=True, source="ui")
        time.sleep(0.55)
        assert writes[-1] < 24.0
    finally:
        mgr.shutdown()


def test_bilingual_localization_default_chinese_and_english_switch(tmp_path: Path) -> None:
    try:
        # Default language must be Simplified Chinese
        cfg = AppConfig()
        assert cfg.language == LANG_ZH
        set_language(LANG_ZH)
        assert get_language() == LANG_ZH
        assert L("中文", "English") == "中文"
        assert BackendKind.GAMMA.label == "Gamma 软调光"

        # Config round-trip with English + custom adaptive fade rate
        store = ConfigStore(tmp_path / "config.json")
        store.config.language = LANG_EN
        store.config.transition.adaptive_fade_rate = 0.8
        assert store.save()
        reloaded = ConfigStore(tmp_path / "config.json").config
        assert reloaded.language == LANG_EN
        assert abs(reloaded.transition.adaptive_fade_rate - 0.8) < 1e-6

        # Switch live to English and verify core strings + scientific summary + hotkey error
        set_language(LANG_EN)
        assert BackendKind.DDC_CI.label == "Hardware DDC/CI"
        assert BackendKind.OVERLAY.short_label == "Overlay"

        ok, err = validate_hotkey_string("A")
        assert not ok and "modifier" in err.lower()

        tz_cn = timezone(timedelta(hours=8))
        now = datetime(2026, 12, 30, 22, 0, tzinfo=tz_cn)
        s = AdaptiveSettings(control_eye_care=False)
        w = WeatherLightSnapshot(0.0, 20.0, False, 455.0, 1018.0, 0.0)
        dec = evaluate_scientific_model(now, s, weather=w, active_usage_minutes=15)
        assert "Source:" in dec.summary
        assert "Scientific color-temp sync disabled" in dec.summary
    finally:
        set_language(LANG_ZH)
