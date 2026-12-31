"""Portable JSON configuration persistence for monitors, transitions, hotkeys, adaptive & eye-care."""

from __future__ import annotations

import json
import logging
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

_logger = logging.getLogger(__name__)


@dataclass
class MonitorCalibration:
    """Per-monitor brightness curve calibration to balance heterogeneous displays."""

    min_output: float = 0.0
    max_output: float = 100.0
    mid_output: float = 50.0

    def map_input_to_output(self, logical_value: float) -> float:
        x = max(0.0, min(100.0, float(logical_value)))
        lo = max(0.0, min(100.0, float(self.min_output)))
        hi = max(lo, min(100.0, float(self.max_output)))
        mid = max(lo, min(hi, float(self.mid_output)))

        if x <= 50.0:
            t = x / 50.0
            return lo + (mid - lo) * t
        t = (x - 50.0) / 50.0
        return mid + (hi - mid) * t

    def map_output_to_input(self, output_value: float) -> float:
        y = max(0.0, min(100.0, float(output_value)))
        lo = max(0.0, min(100.0, float(self.min_output)))
        hi = max(lo, min(100.0, float(self.max_output)))
        mid = max(lo, min(hi, float(self.mid_output)))

        if y <= lo:
            return 0.0
        if y >= hi:
            return 100.0
        if y <= mid:
            span = mid - lo
            return 50.0 * ((y - lo) / span) if span > 1e-6 else 50.0
        span = hi - mid
        return 50.0 + 50.0 * ((y - mid) / span) if span > 1e-6 else 50.0


@dataclass
class MonitorSettings:
    """User preferences saved per stable monitor key."""

    custom_name: str = ""
    hidden: bool = False
    preferred_backend: str = ""
    eye_care_strength: Optional[int] = None  # None => follow global eye-care strength
    calibration: MonitorCalibration = field(default_factory=MonitorCalibration)


@dataclass
class HotkeySettings:
    """Global keyboard shortcut and tray wheel preferences."""

    enabled: bool = True
    brightness_up: str = "Ctrl+Alt+Up"
    brightness_down: str = "Ctrl+Alt+Down"
    toggle_panel: str = "Ctrl+Alt+B"
    step_percent: int = 5
    tray_wheel_enabled: bool = True
    tray_wheel_step: int = 5
    show_osd: bool = True


@dataclass
class TransitionSettings:
    """Non-linear smooth brightness transition tuning."""

    enabled: bool = True
    time_constant_sec: float = 0.12
    ddc_interval_ms: int = 38
    # Max slew rate (%/sec) during automatic/scientific adjustments so changes feel imperceptible
    adaptive_fade_rate: float = 1.2


@dataclass
class SchedulePoint:
    """A single time keyframe for custom brightness & eye-care schedules."""

    time_hhmm: str  # "08:00"
    brightness: int  # 0..100
    eye_care: int  # 0..100 (0=6500K, 100=2700K)


def default_schedule_points() -> List[SchedulePoint]:
    return [
        SchedulePoint("07:30", 75, 10),
        SchedulePoint("10:00", 88, 0),
        SchedulePoint("17:30", 65, 25),
        SchedulePoint("20:00", 48, 60),
        SchedulePoint("22:30", 30, 82),
    ]


@dataclass
class AdaptiveSettings:
    """Stage 3 & 4 scientific adaptive brightness, custom schedule, and eye-care settings."""

    # Mode: "manual" | "scientific" | "schedule"
    mode: str = "manual"
    control_brightness: bool = True
    control_eye_care: bool = True

    # Application intensity % (100 = full scientific swing; lower = gentler modulation around neutral midpoint)
    # Per-monitor hardware brightness differences are handled by each monitor's 3-point Balance Calibration Curve.
    blend_ratio: int = 100

    # City-based location (no device GPS or IP tracking; user enters city once or skips)
    first_run_city_prompted: bool = False
    city_name: str = "北京"
    latitude: float = 39.9042
    longitude: float = 116.4074
    use_open_meteo: bool = True
    # Room daylight factor: "bright_window" (0.035), "normal_indoor" (0.015), "dim_curtain" (0.006)
    room_lighting_profile: str = "normal_indoor"
    indoor_base_lux: float = 40.0
    # Reserved smart-home webhook bridge (empty = disabled)
    smart_home_webhook_url: str = ""

    # Scientific brightness bounds (Silverstein power function + ISO 9241-303)
    min_brightness: int = 22
    max_brightness: int = 92
    silverstein_exponent: float = 0.35

    # Circadian rhythm (Brown et al. 2022 PLOS Biology / CIE S 026)
    bedtime_hhmm: str = "23:00"
    day_eye_care: int = 0  # 0% = 6500K
    evening_eye_care: int = 78  # ~3540K (<=10 lx melanopic EDI target)

    # Continuous screen usage / Digital Eye Strain (20-20-20 + gentle fatigue mitigation)
    enable_fatigue_mitigation: bool = True
    fatigue_onset_minutes: int = 40
    fatigue_max_dim_percent: int = 10
    fatigue_extra_eye_care: int = 15
    enable_break_reminder: bool = False
    break_interval_minutes: int = 20

    # Manual override grace period (minutes) so auto mode never fights manual tweaks
    manual_override_minutes: int = 30

    # Custom schedule keyframes
    schedule: List[SchedulePoint] = field(default_factory=default_schedule_points)


@dataclass
class EyeCareSettings:
    """Stage 4 manual/current eye-care warmth state."""

    strength: int = 0  # 0..100 (maps 6500K..2700K)
    paused: bool = False


@dataclass
class AppConfig:
    """Top-level persistent application configuration."""

    language: str = "zh_CN"  # "zh_CN" (default) | "en_US"
    linked_sync: bool = True
    pin_panel: bool = False
    transition: TransitionSettings = field(default_factory=TransitionSettings)
    hotkeys: HotkeySettings = field(default_factory=HotkeySettings)
    adaptive: AdaptiveSettings = field(default_factory=AdaptiveSettings)
    eye_care: EyeCareSettings = field(default_factory=EyeCareSettings)
    monitors: Dict[str, MonitorSettings] = field(default_factory=dict)

    def get_monitor_settings(self, stable_key: str) -> MonitorSettings:
        if stable_key not in self.monitors:
            self.monitors[stable_key] = MonitorSettings()
        return self.monitors[stable_key]

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "AppConfig":
        cfg = cls()
        if not isinstance(data, dict):
            return cfg
        raw_lang = str(data.get("language", "zh_CN")).strip()
        cfg.language = "en_US" if raw_lang.lower().startswith("en") else "zh_CN"
        cfg.linked_sync = bool(data.get("linked_sync", True))
        cfg.pin_panel = bool(data.get("pin_panel", False))

        tr = data.get("transition") or {}
        if isinstance(tr, dict):
            cfg.transition = TransitionSettings(
                enabled=bool(tr.get("enabled", True)),
                time_constant_sec=max(0.02, min(0.5, float(tr.get("time_constant_sec", 0.12)))),
                ddc_interval_ms=max(15, min(200, int(tr.get("ddc_interval_ms", 38)))),
                adaptive_fade_rate=max(0.3, min(15.0, float(tr.get("adaptive_fade_rate", 1.2)))),
            )

        hk = data.get("hotkeys") or {}
        if isinstance(hk, dict):
            cfg.hotkeys = HotkeySettings(
                enabled=bool(hk.get("enabled", True)),
                brightness_up=str(hk.get("brightness_up", "Ctrl+Alt+Up")),
                brightness_down=str(hk.get("brightness_down", "Ctrl+Alt+Down")),
                toggle_panel=str(hk.get("toggle_panel", "Ctrl+Alt+B")),
                step_percent=max(1, min(25, int(hk.get("step_percent", 5)))),
                tray_wheel_enabled=bool(hk.get("tray_wheel_enabled", True)),
                tray_wheel_step=max(1, min(25, int(hk.get("tray_wheel_step", 5)))),
                show_osd=bool(hk.get("show_osd", True)),
            )

        ad = data.get("adaptive") or {}
        if isinstance(ad, dict):
            mode = str(ad.get("mode", "manual"))
            if mode not in ("manual", "scientific", "schedule"):
                mode = "manual"
            sched_raw = ad.get("schedule")
            sched: List[SchedulePoint] = []
            if isinstance(sched_raw, list):
                for item in sched_raw:
                    if isinstance(item, dict) and item.get("time_hhmm"):
                        sched.append(
                            SchedulePoint(
                                time_hhmm=str(item["time_hhmm"]),
                                brightness=max(0, min(100, int(item.get("brightness", 70)))),
                                eye_care=max(0, min(100, int(item.get("eye_care", 0)))),
                            )
                        )
            cfg.adaptive = AdaptiveSettings(
                mode=mode,
                control_brightness=bool(ad.get("control_brightness", True)),
                control_eye_care=bool(ad.get("control_eye_care", True)),
                blend_ratio=max(0, min(100, int(ad.get("blend_ratio", 100)))),
                first_run_city_prompted=bool(ad.get("first_run_city_prompted", False)),
                city_name=str(ad.get("city_name", "北京")),
                latitude=round(max(-89.5, min(89.5, float(ad.get("latitude", 39.9042)))), 4),
                longitude=round(max(-180.0, min(180.0, float(ad.get("longitude", 116.4074)))), 4),
                use_open_meteo=bool(ad.get("use_open_meteo", True)),
                room_lighting_profile=str(ad.get("room_lighting_profile", "normal_indoor")),
                indoor_base_lux=max(5.0, min(300.0, float(ad.get("indoor_base_lux", 40.0)))),
                smart_home_webhook_url=str(ad.get("smart_home_webhook_url", "")),
                min_brightness=max(5, min(80, int(ad.get("min_brightness", 22)))),
                max_brightness=max(30, min(100, int(ad.get("max_brightness", 92)))),
                silverstein_exponent=max(0.15, min(0.8, float(ad.get("silverstein_exponent", 0.35)))),
                bedtime_hhmm=str(ad.get("bedtime_hhmm", "23:00")),
                day_eye_care=max(0, min(100, int(ad.get("day_eye_care", 0)))),
                evening_eye_care=max(0, min(100, int(ad.get("evening_eye_care", 78)))),
                enable_fatigue_mitigation=bool(ad.get("enable_fatigue_mitigation", True)),
                fatigue_onset_minutes=max(10, min(180, int(ad.get("fatigue_onset_minutes", 40)))),
                fatigue_max_dim_percent=max(0, min(30, int(ad.get("fatigue_max_dim_percent", 10)))),
                fatigue_extra_eye_care=max(0, min(40, int(ad.get("fatigue_extra_eye_care", 15)))),
                enable_break_reminder=bool(ad.get("enable_break_reminder", False)),
                break_interval_minutes=max(10, min(120, int(ad.get("break_interval_minutes", 20)))),
                manual_override_minutes=max(1, min(240, int(ad.get("manual_override_minutes", 30)))),
                schedule=sched if sched else default_schedule_points(),
            )

        ec = data.get("eye_care") or {}
        if isinstance(ec, dict):
            cfg.eye_care = EyeCareSettings(
                strength=max(0, min(100, int(ec.get("strength", 0)))),
                paused=bool(ec.get("paused", False)),
            )

        mons = data.get("monitors") or {}
        if isinstance(mons, dict):
            for key, raw_ms in mons.items():
                if not isinstance(raw_ms, dict):
                    continue
                cal_raw = raw_ms.get("calibration") or {}
                cal = MonitorCalibration(
                    min_output=float(cal_raw.get("min_output", 0.0)),
                    max_output=float(cal_raw.get("max_output", 100.0)),
                    mid_output=float(cal_raw.get("mid_output", 50.0)),
                )
                ec_raw = raw_ms.get("eye_care_strength")
                ec_val = (
                    max(0, min(100, int(ec_raw)))
                    if ec_raw is not None
                    else None
                )
                cfg.monitors[str(key)] = MonitorSettings(
                    custom_name=str(raw_ms.get("custom_name", "")),
                    hidden=bool(raw_ms.get("hidden", False)),
                    preferred_backend=str(raw_ms.get("preferred_backend", "")),
                    eye_care_strength=ec_val,
                    calibration=cal,
                )
        return cfg


def resolve_config_path() -> Path:
    """Resolve portable config.json next to exe/repo, falling back to OS AppSupport/LocalAppData."""
    candidates: list[Path] = []
    if sys.platform == "darwin":
        if not getattr(sys, "frozen", False):
            candidates.append(Path(__file__).resolve().parents[2] / "config.json")
        candidates.append(
            Path.home() / "Library" / "Application Support" / "LuminaControl" / "config.json"
        )
    elif getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "config.json")
    else:
        candidates.append(Path(__file__).resolve().parents[2] / "config.json")

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "LuminaControl" / "config.json")
    candidates.append(Path.home() / ".lumina_control" / "config.json")

    for path in candidates:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                return path
            probe = path.parent / ".cfg_write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return path
        except OSError:
            continue

    return candidates[-1]


class ConfigStore:
    """Load/save wrapper around AppConfig."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or resolve_config_path()
        self.config = self.load()

    def load(self) -> AppConfig:
        if not self.path.exists():
            return AppConfig()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return AppConfig.from_dict(raw)
        except Exception as exc:
            _logger.warning("Failed to load config %s: %r", self.path, exc)
            return AppConfig()

    def save(self) -> bool:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(self.config.to_dict(), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            tmp.replace(self.path)
            return True
        except OSError as exc:
            _logger.warning("Failed to save config %s: %r", self.path, exc)
            return False
