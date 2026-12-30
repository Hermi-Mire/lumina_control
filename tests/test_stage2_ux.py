"""Tests for spatial monitor navigation, hotkey validation/conflict detection, and branding ICO."""

from __future__ import annotations

from pathlib import Path

from lumina_control.models import MonitorInfo, Rect
from lumina_control.spatial import find_spatial_neighbor
from lumina_control.ui.hotkey_edit import find_hotkey_conflicts, validate_hotkey_string


def _mon(mid: str, left: int, top: int, right: int, bottom: int) -> MonitorInfo:
    return MonitorInfo(
        monitor_id=mid,
        stable_key=mid,
        display_name=mid,
        raw_name=mid,
        gpu_name="GPU",
        device_name=mid,
        rect=Rect(left, top, right, bottom),
    )


def test_spatial_navigation_matches_user_dual_monitor_layout() -> None:
    # Right vertical primary monitor (Intel) + Left horizontal monitor (RX550)
    right_mon = _mon("intel_right", 0, 0, 1440, 2560)
    left_mon = _mon("rx550_left", -2560, 642, 0, 2082)
    mons = [right_mon, left_mon]

    assert find_spatial_neighbor(mons, None, "left") == "rx550_left"
    assert find_spatial_neighbor(mons, None, "right") == "intel_right"
    assert find_spatial_neighbor(mons, "intel_right", "left") == "rx550_left"
    assert find_spatial_neighbor(mons, "rx550_left", "right") == "intel_right"
    assert find_spatial_neighbor(mons, "rx550_left", "left") is None


def test_hotkey_validation_and_conflict_detection() -> None:
    assert validate_hotkey_string("")[0] is True
    assert validate_hotkey_string("Ctrl+Alt+Up")[0] is True
    assert validate_hotkey_string("F8")[0] is True
    # Bare letter or Shift+letter must be rejected
    assert validate_hotkey_string("A")[0] is False
    assert validate_hotkey_string("Shift+A")[0] is False

    # Duplicate hotkeys must flag both slots
    conflicts = find_hotkey_conflicts(
        {
            "增加亮度": "Ctrl+Alt+Up",
            "降低亮度": "Ctrl+Alt+Up",
            "显示/隐藏面板": "Ctrl+Alt+B",
        }
    )
    assert "增加亮度" in conflicts
    assert "降低亮度" in conflicts
    assert "显示/隐藏面板" not in conflicts


def test_export_windows_ico_creates_valid_header(tmp_path: Path) -> None:
    import sys
    from PySide6.QtWidgets import QApplication
    from lumina_control.ui.branding import export_windows_ico

    app = QApplication.instance() or QApplication(sys.argv)
    assert app is not None
    ico = export_windows_ico(tmp_path / "app.ico")
    data = ico.read_bytes()
    # ICO magic header: 00 00 01 00 + frame count >= 5
    assert data[:4] == b"\x00\x00\x01\x00"
    assert len(data) > 2000
