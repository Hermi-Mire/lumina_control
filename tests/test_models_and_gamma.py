"""Tests for Windows DeviceID UID parsing and Gamma Ramp / CCT mathematics."""

from __future__ import annotations

from lumina_control.backends.gamma_backend import (
    MIN_GAMMA_SCALE,
    build_gamma_ramp,
    kelvin_to_rgb_gains,
)
from lumina_control.backends.win_enum import extract_instance_and_uid


def test_extract_instance_and_uid() -> None:
    dev_id = r"\\?\DISPLAY#DELD0E6#1&15ecd195&0&UID256#{e6f07b5f-ee97-4a90-b076-33f57bf4eaa7}"
    inst, uid = extract_instance_and_uid(dev_id)
    assert inst == "1&15ecd195&0&UID256"
    assert uid == "256"


def test_gamma_ramp_preserves_safe_floor_and_full_scale() -> None:
    ramp_full = build_gamma_ramp(100, kelvin=6500)
    assert ramp_full[0][0] == 0
    assert ramp_full[0][255] == 65535
    assert ramp_full[1][255] == 65535
    assert ramp_full[2][255] == 65535

    ramp_zero = build_gamma_ramp(0, kelvin=6500)
    expected_floor = int(round(65535 * MIN_GAMMA_SCALE))
    assert abs(ramp_zero[0][255] - expected_floor) <= 1
    assert ramp_zero[0][255] > 0  # Never blacks out screen completely


def test_kelvin_to_rgb_gains_warm_reduces_blue() -> None:
    assert kelvin_to_rgb_gains(6500) == (1.0, 1.0, 1.0)
    r, g, b = kelvin_to_rgb_gains(3400)
    assert r == 1.0
    assert 0.5 < g < 0.9
    assert b < g < r
