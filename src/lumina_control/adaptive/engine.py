"""Research-grounded adaptive brightness & circadian eye-care engine.

Scientific foundations:
1. Ambient Illuminance -> Target Brightness:
   - Silverstein & Merrifield (1988), "The ABC's of Automatic Brightness Control", SPIE:
     Power-function luminance adaptation L = k * E^c (c ~ 0.35), aligned with Stevens' Power Law.
   - ISO 9241-303:2011: Workstation display luminance balanced to ambient office illuminance (~500 lx).
2. Circadian Rhythm & Evening Eye-Care Warmth:
   - Brown et al. (2022), PLOS Biology ("Recommendations for daytime, evening, and nighttime
     indoor light exposure..."), grounded in CIE S 026:2018 & ISO/TR 9241-610:2022:
     Daytime >= 250 lx melanopic EDI (6500K bright); >= 3 hours before bedtime <= 10 lx melanopic EDI
     (dimmed + warm 3400K-2700K to avoid 460-490nm ipRGC melatonin suppression).
3. Continuous Screen Usage & Digital Eye Strain (DES):
   - Sheppard & Wolffsohn (2018), BMJ Open Ophthalmology; AOA 20-20-20 rule:
     Gentle luminance reduction & extra warmth after prolonged uninterrupted screen exposure,
     automatically reset when user rests.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, List, Optional

from ..config import AdaptiveSettings, SchedulePoint
from ..i18n import L
from .solar import (
    SolarState,
    compute_solar_state,
    format_minutes_hhmm,
    parse_hhmm_to_minutes,
)
from .usage_tracker import ScreenUsageTracker
from .weather import (
    AmbientLightProvider,
    DAYLIGHT_LUMINOUS_EFFICACY_LM_PER_W,
    OpenMeteoClient,
    WeatherLightSnapshot,
)

_logger = logging.getLogger(__name__)

# Standard office reference illuminance per ISO 9241-303
ISO_OFFICE_REF_LUX = 500.0

ROOM_TRANSMITTANCE_FACTORS: dict[str, float] = {
    "bright_window": 0.035,  # Next to sunny window
    "normal_indoor": 0.015,  # Typical office/study room
    "dim_curtain": 0.006,  # North-facing / curtains drawn
}

# Mapping between eye-care strength [0..100] and correlated color temperature [6500K..2700K]
MIN_KELVIN = 2700
MAX_KELVIN = 6500


def eye_care_strength_to_kelvin(strength: float) -> int:
    """Convert eye-care intensity [0..100] to Kelvin [6500K..2700K]."""
    s = max(0.0, min(100.0, float(strength))) / 100.0
    return int(round(MAX_KELVIN - s * (MAX_KELVIN - MIN_KELVIN)))


def kelvin_to_eye_care_strength(kelvin: float) -> int:
    """Inverse mapping from Kelvin [6500K..2700K] to eye-care intensity [0..100]."""
    k = max(float(MIN_KELVIN), min(float(MAX_KELVIN), float(kelvin)))
    return int(round(((MAX_KELVIN - k) / (MAX_KELVIN - MIN_KELVIN)) * 100.0))


def _cosine_ease(t: float) -> float:
    x = max(0.0, min(1.0, t))
    return 0.5 - 0.5 * math.cos(math.pi * x)


@dataclass(frozen=True)
class AdaptiveDecision:
    """Explainable output produced by a single evaluation of the adaptive engine."""

    mode: str
    target_brightness: int
    target_eye_care: int
    target_kelvin: int
    raw_scientific_brightness: int
    raw_scientific_eye_care: int
    blend_ratio_pct: int
    estimated_indoor_lux: float
    outdoor_ghi_wm2: float
    cloud_cover_pct: Optional[float]
    sunrise_hhmm: str
    sunset_hhmm: str
    circadian_evening_factor: float  # 0.0 (day) -> 1.0 (deep evening/night)
    active_usage_minutes: float
    fatigue_dim_delta: int
    light_source: str  # "Hardware Sensor" | "Open-Meteo" | "Offline NOAA" | "Custom Schedule"
    summary: str


def evaluate_schedule(now: datetime, points: List[SchedulePoint]) -> tuple[int, int]:
    """Smoothly interpolate (brightness, eye_care) across a 24-hour cyclic schedule."""
    parsed: list[tuple[float, int, int]] = []
    for p in points:
        mins = parse_hhmm_to_minutes(p.time_hhmm)
        if mins is not None:
            parsed.append((mins, max(0, min(100, p.brightness)), max(0, min(100, p.eye_care))))
    if not parsed:
        return 75, 0
    parsed.sort(key=lambda item: item[0])
    if len(parsed) == 1:
        return parsed[0][1], parsed[0][2]

    now_min = now.hour * 60.0 + now.minute + now.second / 60.0

    # Find bracketing keyframes with wrap-around across midnight
    prev_item = parsed[-1]
    next_item = parsed[0]
    for i, item in enumerate(parsed):
        if item[0] > now_min:
            next_item = item
            prev_item = parsed[i - 1]
            break

    t0, b0, e0 = prev_item
    t1, b1, e1 = next_item

    span = (t1 - t0) % 1440.0
    elapsed = (now_min - t0) % 1440.0
    ratio = _cosine_ease(elapsed / span) if span > 1e-3 else 0.0

    b = int(round(b0 + (b1 - b0) * ratio))
    e = int(round(e0 + (e1 - e0) * ratio))
    return max(0, min(100, b)), max(0, min(100, e))


def compute_circadian_evening_factor(
    now_minutes: float,
    sunrise_minutes: Optional[float],
    sunset_minutes: Optional[float],
    bedtime_minutes: float,
) -> float:
    """Compute circadian evening progression in [0.0 (day) .. 1.0 (pre-sleep/night)].

    Aligned with Brown et al. (2022) PLOS Biology / CIE S 026:
    - Morning ramp-down of warmth finishes 45 min after sunrise.
    - Evening ramp-up starts at the earlier of (sunset - 30 min) or (bedtime - 180 min)
      and reaches full evening protection by (bedtime - 60 min).
    """
    sr = sunrise_minutes if sunrise_minutes is not None else 420.0  # 07:00 default
    ss = sunset_minutes if sunset_minutes is not None else 1080.0  # 18:00 default

    # Night before sunrise
    if now_minutes < sr - 30.0:
        return 1.0
    # Dawn transition: [sr - 30, sr + 45] -> 1.0 down to 0.0
    if now_minutes < sr + 45.0:
        return 1.0 - _cosine_ease((now_minutes - (sr - 30.0)) / 75.0)

    evening_start = min(ss - 30.0, bedtime_minutes - 180.0)
    evening_full = max(evening_start + 60.0, bedtime_minutes - 60.0)

    # Pure daytime
    if now_minutes < evening_start:
        return 0.0
    # Evening transition
    if now_minutes < evening_full:
        return _cosine_ease((now_minutes - evening_start) / (evening_full - evening_start))
    # Late evening / pre-sleep
    return 1.0


def evaluate_scientific_model(
    now: datetime,
    settings: AdaptiveSettings,
    *,
    weather: Optional[WeatherLightSnapshot] = None,
    sensor_lux: Optional[float] = None,
    active_usage_minutes: float = 0.0,
) -> AdaptiveDecision:
    """Compute scientifically grounded target brightness & eye-care warmth."""
    solar: SolarState = compute_solar_state(now, settings.latitude, settings.longitude)
    sunrise_min = (
        weather.sunrise_minutes
        if (weather and weather.sunrise_minutes is not None)
        else solar.sunrise_minutes
    )
    sunset_min = (
        weather.sunset_minutes
        if (weather and weather.sunset_minutes is not None)
        else solar.sunset_minutes
    )

    # 1. Estimate indoor ambient illuminance (lux)
    room_k = ROOM_TRANSMITTANCE_FACTORS.get(settings.room_lighting_profile, 0.015)
    if sensor_lux is not None and sensor_lux >= 0.0:
        indoor_lux = float(sensor_lux)
        ghi = weather.shortwave_radiation_wm2 if weather else solar.estimated_clear_sky_ghi
        cloud = weather.cloud_cover_pct if weather else None
        source = L("硬件光照传感器", "Hardware ALS")
    elif weather is not None and settings.use_open_meteo:
        ghi = weather.shortwave_radiation_wm2
        cloud = weather.cloud_cover_pct
        outdoor_lux = weather.estimated_outdoor_lux
        indoor_lux = settings.indoor_base_lux + outdoor_lux * room_k
        source = L(
            f"Open-Meteo 实时气象（云量 {cloud:.0f}%）",
            f"Open-Meteo Live Weather (Cloud {cloud:.0f}%)",
        )
    else:
        ghi = solar.estimated_clear_sky_ghi
        cloud = None
        outdoor_lux = ghi * DAYLIGHT_LUMINOUS_EFFICACY_LM_PER_W
        indoor_lux = settings.indoor_base_lux + outdoor_lux * room_k
        source = L("离线 NOAA 天文模型", "Offline NOAA Solar Model")

    # 2. Silverstein power function (L = L_min + (L_max - L_min) * (E / E_ref)^c)
    norm_e = max(0.0, min(1.0, indoor_lux / ISO_OFFICE_REF_LUX))
    power_ratio = norm_e ** settings.silverstein_exponent
    b_min = min(settings.min_brightness, settings.max_brightness)
    b_max = max(settings.min_brightness, settings.max_brightness)
    ambient_brightness = b_min + (b_max - b_min) * power_ratio

    # 3. Circadian evening suppression (Brown et al. 2022 / CIE S 026)
    now_min = now.hour * 60.0 + now.minute + now.second / 60.0
    bed_min = parse_hhmm_to_minutes(settings.bedtime_hhmm)
    if bed_min is None:
        bed_min = 23.0 * 60.0
    evening_factor = compute_circadian_evening_factor(now_min, sunrise_min, sunset_min, bed_min)

    # Cap evening brightness smoothly toward a comfortable low-glare ceiling
    evening_cap = b_min + (b_max - b_min) * 0.35
    circadian_brightness = ambient_brightness * (1.0 - evening_factor) + min(
        ambient_brightness, evening_cap
    ) * evening_factor

    target_eye_care = (
        settings.day_eye_care
        + (settings.evening_eye_care - settings.day_eye_care) * evening_factor
    )

    # 4. Continuous screen usage fatigue mitigation (DES / 20-20-20)
    fatigue_dim = 0
    if settings.enable_fatigue_mitigation and active_usage_minutes > settings.fatigue_onset_minutes:
        excess = active_usage_minutes - settings.fatigue_onset_minutes
        fatigue_ratio = min(1.0, excess / 60.0)
        fatigue_dim = int(round(settings.fatigue_max_dim_percent * fatigue_ratio))
        target_eye_care += settings.fatigue_extra_eye_care * fatigue_ratio

    raw_sci_brightness = max(b_min, min(b_max, int(round(circadian_brightness - fatigue_dim))))
    raw_sci_eye_care = max(0, min(100, int(round(target_eye_care))))

    # 5. Scientific application strength (0% = neutral midpoint, 100% = full scientific curve).
    #    Per-monitor hardware brightness differences are calibrated via each monitor's 3-point Balance Curve.
    blend_pct = max(0, min(100, int(settings.blend_ratio)))
    wet = blend_pct / 100.0
    neutral_b = (b_min + b_max) / 2.0
    blended_b = neutral_b + wet * (raw_sci_brightness - neutral_b)
    final_brightness = max(b_min, min(b_max, int(round(blended_b))))

    if settings.control_eye_care:
        blended_e = settings.day_eye_care + wet * (raw_sci_eye_care - settings.day_eye_care)
        final_eye_care = max(0, min(100, int(round(blended_e))))
    else:
        final_eye_care = max(0, min(100, int(settings.day_eye_care)))
    final_kelvin = eye_care_strength_to_kelvin(final_eye_care)

    sr_str = format_minutes_hhmm(sunrise_min)
    ss_str = format_minutes_hhmm(sunset_min)
    ec_summary = (
        L(
            f"护眼 {final_eye_care}% ({final_kelvin}K)",
            f"Eye Care {final_eye_care}% ({final_kelvin}K)",
        )
        if settings.control_eye_care
        else L(
            "色温科学调节已关闭（保持手动）",
            "Scientific color-temp sync disabled (keeping manual warmth)",
        )
    )
    blend_note = (
        ""
        if blend_pct == 100
        else L(f"（科学参考 {raw_sci_brightness}% · 强度 {blend_pct}%）", f" (Sci {raw_sci_brightness}% · Strength {blend_pct}%)")
    )
    summary = L(
        f"来源: {source} | 估算室内照度 {indoor_lux:.0f} lx (太阳辐射 {ghi:.0f} W/m²)\n"
        f"日出 {sr_str} · 日落 {ss_str} | 节律夜间权重 {evening_factor*100:.0f}% | 连续用眼 {active_usage_minutes:.0f} 分钟\n"
        f"目标亮度 {final_brightness}%{blend_note} | {ec_summary}",
        f"Source: {source} | Est. Indoor {indoor_lux:.0f} lx (Solar {ghi:.0f} W/m²)\n"
        f"Sunrise {sr_str} · Sunset {ss_str} | Circadian Evening {evening_factor*100:.0f}% | Screen Time {active_usage_minutes:.0f} min\n"
        f"Target Brightness {final_brightness}%{blend_note} | {ec_summary}",
    )

    return AdaptiveDecision(
        mode="scientific",
        target_brightness=final_brightness,
        target_eye_care=final_eye_care,
        target_kelvin=final_kelvin,
        raw_scientific_brightness=raw_sci_brightness,
        raw_scientific_eye_care=raw_sci_eye_care,
        blend_ratio_pct=blend_pct,
        estimated_indoor_lux=indoor_lux,
        outdoor_ghi_wm2=ghi,
        cloud_cover_pct=cloud,
        sunrise_hhmm=sr_str,
        sunset_hhmm=ss_str,
        circadian_evening_factor=evening_factor,
        active_usage_minutes=active_usage_minutes,
        fatigue_dim_delta=fatigue_dim,
        light_source=source,
        summary=summary,
    )


class AdaptiveScheduler:
    """Periodic background coordinator for adaptive lighting, custom schedules, and 20-20-20 reminders."""

    def __init__(
        self,
        get_settings: Callable[[], AdaptiveSettings],
        on_apply: Callable[[AdaptiveDecision, bool, bool], None],
        *,
        on_break_reminder: Optional[Callable[[int], None]] = None,
        weather_client: Optional[OpenMeteoClient] = None,
        usage_tracker: Optional[ScreenUsageTracker] = None,
        ambient_sensor: Optional[AmbientLightProvider] = None,
        tick_interval_sec: float = 30.0,
    ) -> None:
        self._get_settings = get_settings
        self._on_apply = on_apply
        self._on_break_reminder = on_break_reminder
        self.weather_client = weather_client or OpenMeteoClient()
        self.usage_tracker = usage_tracker or ScreenUsageTracker()
        self.ambient_sensor = ambient_sensor
        self._tick_interval = max(5.0, float(tick_interval_sec))

        self._brightness_override_until: float = 0.0
        self._eye_care_override_until: float = 0.0
        self._last_decision: Optional[AdaptiveDecision] = None
        self._last_applied_brightness: Optional[int] = None
        self._last_applied_eye_care: Optional[int] = None

        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def last_decision(self) -> Optional[AdaptiveDecision]:
        return self._last_decision

    def notify_manual_brightness(self) -> None:
        mins = self._get_settings().manual_override_minutes
        self._brightness_override_until = time.monotonic() + mins * 60.0
        self._last_applied_brightness = None

    def notify_manual_eye_care(self) -> None:
        mins = self._get_settings().manual_override_minutes
        self._eye_care_override_until = time.monotonic() + mins * 60.0
        self._last_applied_eye_care = None

    def clear_manual_overrides(self) -> None:
        self._brightness_override_until = 0.0
        self._eye_care_override_until = 0.0
        self._last_applied_brightness = None
        self._last_applied_eye_care = None
        self.trigger_now()

    def override_remaining_minutes(self) -> int:
        now = time.monotonic()
        rem = max(self._brightness_override_until - now, self._eye_care_override_until - now)
        return max(0, int(math.ceil(rem / 60.0)))

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop, name="LuminaAdaptiveThread", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def trigger_now(self) -> None:
        self._wake_event.set()

    def evaluate_once(self, *, force_weather: bool = False) -> AdaptiveDecision:
        settings = self._get_settings()
        now = datetime.now().astimezone()
        usage_mins = self.usage_tracker.tick()

        if settings.enable_break_reminder and self._on_break_reminder is not None:
            milestone = self.usage_tracker.check_break_reminder(settings.break_interval_minutes)
            if milestone is not None:
                try:
                    self._on_break_reminder(milestone)
                except Exception:
                    pass

        if settings.mode == "schedule":
            b, e = evaluate_schedule(now, settings.schedule)
            kelvin = eye_care_strength_to_kelvin(e)
            decision = AdaptiveDecision(
                mode="schedule",
                target_brightness=b,
                target_eye_care=e,
                target_kelvin=kelvin,
                raw_scientific_brightness=b,
                raw_scientific_eye_care=e,
                blend_ratio_pct=100,
                estimated_indoor_lux=0.0,
                outdoor_ghi_wm2=0.0,
                cloud_cover_pct=None,
                sunrise_hhmm="--:--",
                sunset_hhmm="--:--",
                circadian_evening_factor=0.0,
                active_usage_minutes=usage_mins,
                fatigue_dim_delta=0,
                light_source=L("自定义时间计划", "Custom Schedule"),
                summary=L(
                    f"模式: 自定义时间计划（平滑插值）| 连续用眼 {usage_mins:.0f} 分钟\n"
                    f"当前目标: 亮度 {b}% · 护眼强度 {e}% ({kelvin}K)",
                    f"Mode: Custom Schedule (Cosine Interpolation) | Screen Time {usage_mins:.0f} min\n"
                    f"Target: Brightness {b}% · Eye Care {e}% ({kelvin}K)",
                ),
            )
        else:
            sensor_lux = (
                self.ambient_sensor.read_indoor_lux()
                if self.ambient_sensor is not None
                else None
            )
            weather = (
                self.weather_client.get_snapshot(
                    settings.latitude, settings.longitude, force_refresh=force_weather
                )
                if settings.use_open_meteo
                else None
            )
            decision = evaluate_scientific_model(
                now,
                settings,
                weather=weather,
                sensor_lux=sensor_lux,
                active_usage_minutes=usage_mins,
            )

        self._last_decision = decision
        return decision

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                settings = self._get_settings()
                decision = self.evaluate_once()
                if settings.mode in ("scientific", "schedule"):
                    now_m = time.monotonic()
                    can_b = settings.control_brightness and (now_m >= self._brightness_override_until)
                    can_e = settings.control_eye_care and (now_m >= self._eye_care_override_until)
                    # Deduplicate identical targets so we don't spam GPU drivers every 30s
                    apply_b = can_b and (decision.target_brightness != self._last_applied_brightness)
                    apply_e = can_e and (decision.target_eye_care != self._last_applied_eye_care)
                    if apply_b or apply_e:
                        if apply_b:
                            self._last_applied_brightness = decision.target_brightness
                        if apply_e:
                            self._last_applied_eye_care = decision.target_eye_care
                        self._on_apply(decision, apply_b, apply_e)
                else:
                    self._last_applied_brightness = None
                    self._last_applied_eye_care = None
            except Exception as exc:
                _logger.warning("Adaptive scheduler tick error: %r", exc)

            self._wake_event.wait(timeout=self._tick_interval)
            self._wake_event.clear()
