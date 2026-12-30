"""Tests for Stage 2 features: EDID name parsing, config/calibration, smooth easing, hotkeys & plugins."""

from __future__ import annotations

from pathlib import Path

from lumina_control.backends.edid_parser import parse_edid_monitor_name
from lumina_control.config import AppConfig, ConfigStore, MonitorCalibration
from lumina_control.input.base import (
    EventEmitter,
    InputEvent,
    InputEventKind,
    InputManager,
    InputProvider,
)
from lumina_control.input.hotkey_win import MOD_ALT, MOD_CONTROL, MOD_SHIFT, parse_hotkey_string
from lumina_control.transition import step_exponential_ease


def test_parse_edid_monitor_name_extracts_real_model() -> None:
    edid_hex = (
        "00ffffffffffff0005e39024250100002521010380351e782add75a5554e9d270b5054bfef00"
        "d1c0b30095008180814081c001010101565e00a0a0a02950302035000f282100001e000000fd"
        "00324c1e721e000a202020202020000000fc00513234393057310a2020202020000000ff0041"
        "5039303333375a303032393301b2"
    )
    assert parse_edid_monitor_name(edid_hex) == "Q2490W1"
    assert parse_edid_monitor_name("invalid-hex") is None
    assert parse_edid_monitor_name(None) is None


def test_monitor_calibration_forward_and_inverse() -> None:
    cal = MonitorCalibration(min_output=10.0, mid_output=35.0, max_output=90.0)
    assert cal.map_input_to_output(0) == 10.0
    assert cal.map_input_to_output(50) == 35.0
    assert cal.map_input_to_output(100) == 90.0
    assert abs(cal.map_input_to_output(25) - 22.5) < 1e-6
    assert abs(cal.map_input_to_output(75) - 62.5) < 1e-6

    for x in (0, 25, 50, 75, 100):
        y = cal.map_input_to_output(x)
        assert abs(cal.map_output_to_input(y) - x) < 1e-5


def test_config_store_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    store = ConfigStore(path)
    store.config.linked_sync = False
    store.config.transition.time_constant_sec = 0.18
    store.config.hotkeys.brightness_up = "Ctrl+Shift+PageUp"
    ms = store.config.get_monitor_settings("serial:AP90332Z00137")
    ms.custom_name = "左屏"
    ms.calibration = MonitorCalibration(min_output=5, mid_output=42, max_output=95)
    assert store.save() is True

    reloaded = ConfigStore(path)
    assert isinstance(reloaded.config, AppConfig)
    assert reloaded.config.linked_sync is False
    assert abs(reloaded.config.transition.time_constant_sec - 0.18) < 1e-6
    assert reloaded.config.hotkeys.brightness_up == "Ctrl+Shift+PageUp"
    ms2 = reloaded.config.get_monitor_settings("serial:AP90332Z00137")
    assert ms2.custom_name == "左屏"
    assert ms2.calibration.mid_output == 42


def test_exponential_ease_out_is_responsive_then_smooth() -> None:
    # From 0 -> 100 with tau=0.12 and dt=0.05: first step must be larger than second step
    v1 = step_exponential_ease(0.0, 100.0, dt=0.05, tau=0.12)
    v2 = step_exponential_ease(v1, 100.0, dt=0.05, tau=0.12)
    step1 = v1 - 0.0
    step2 = v2 - v1
    assert step1 > step2 > 0
    assert v1 > 25.0  # Snappy initial response

    # Snaps cleanly when very close
    assert step_exponential_ease(99.95, 100.0, dt=0.016, tau=0.12) == 100.0


def test_parse_hotkey_string() -> None:
    assert parse_hotkey_string("Ctrl+Alt+Up") == (MOD_CONTROL | MOD_ALT, 0x26)
    assert parse_hotkey_string("Ctrl+Shift+B") == (MOD_CONTROL | MOD_SHIFT, ord("B"))
    assert parse_hotkey_string("Alt+F12") == (MOD_ALT, 0x7B)
    assert parse_hotkey_string("InvalidKeyName") is None
    assert parse_hotkey_string("") is None


def test_input_manager_extensible_provider_plugin() -> None:
    received: list[InputEvent] = []

    class DummyKnobProvider(InputProvider):
        provider_id = "dummy_knob"
        display_name = "Dummy USB Knob"
        description = "Test plugin"

        def __init__(self) -> None:
            self._running = False
            self._emit: EventEmitter | None = None

        def start(self, emit: EventEmitter) -> bool:
            self._emit = emit
            self._running = True
            return True

        def stop(self) -> None:
            self._running = False

        @property
        def is_running(self) -> bool:
            return self._running

        def simulate_turn(self, delta: int) -> None:
            if self._emit is not None:
                self._emit(InputEvent(InputEventKind.ADJUST_DELTA, delta, source="usb_knob"))

    mgr = InputManager(on_event=received.append)
    knob = DummyKnobProvider()
    mgr.register(knob, auto_start=True)
    assert knob.is_running is True

    knob.simulate_turn(+3)
    assert len(received) == 1
    assert received[0].kind == InputEventKind.ADJUST_DELTA
    assert received[0].value == 3
    assert received[0].source == "usb_knob"

    mgr.stop_all()
    assert knob.is_running is False
