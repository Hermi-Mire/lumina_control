"""Offline NOAA astronomical solar elevation & sunrise/sunset calculator (zero dependencies)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional


@dataclass(frozen=True)
class SolarState:
    """Computed solar geometry for a specific local datetime and coordinates."""

    elevation_deg: float  # Sun altitude angle in degrees (>0 above horizon)
    sunrise_minutes: Optional[float]  # Minutes since local midnight
    sunset_minutes: Optional[float]  # Minutes since local midnight
    estimated_clear_sky_ghi: float  # Approximate clear-sky solar irradiance (W/m^2)


def _day_of_year(dt: datetime) -> int:
    return dt.timetuple().tm_yday


def _tz_offset_hours(dt: datetime) -> float:
    off = dt.utcoffset()
    if off is not None:
        return off.total_seconds() / 3600.0
    # Fallback to local system timezone offset
    local_now = datetime.now().astimezone()
    local_off = local_now.utcoffset()
    return local_off.total_seconds() / 3600.0 if local_off else 8.0


def compute_solar_state(
    dt: datetime,
    latitude: float,
    longitude: float,
) -> SolarState:
    """Compute NOAA approximate solar elevation angle and sunrise/sunset times.

    Works 100% offline as a reliable fallback when Open-Meteo is unreachable.
    """
    lat = max(-89.5, min(89.5, float(latitude)))
    lon = max(-180.0, min(180.0, float(longitude)))
    tz = _tz_offset_hours(dt)

    doy = _day_of_year(dt)
    local_minutes = dt.hour * 60.0 + dt.minute + dt.second / 60.0

    # Fractional year gamma (radians)
    gamma = (2.0 * math.pi / 365.0) * (doy - 1.0 + (dt.hour - 12.0) / 24.0)

    # Equation of time (minutes)
    eqtime = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )

    # Solar declination angle (radians)
    decl = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2 * gamma)
        + 0.000907 * math.sin(2 * gamma)
        - 0.002697 * math.cos(3 * gamma)
        + 0.00148 * math.sin(3 * gamma)
    )

    time_offset = eqtime + 4.0 * lon - 60.0 * tz
    true_solar_time = local_minutes + time_offset
    hour_angle_deg = (true_solar_time / 4.0) - 180.0
    ha = math.radians(hour_angle_deg)
    lat_rad = math.radians(lat)

    sin_elev = math.sin(lat_rad) * math.sin(decl) + math.cos(lat_rad) * math.cos(decl) * math.cos(ha)
    sin_elev = max(-1.0, min(1.0, sin_elev))
    elev_deg = math.degrees(math.asin(sin_elev))

    # Sunrise / sunset (zenith = 90.833 deg accounting for atmospheric refraction)
    cos_ha_sr = (
        math.cos(math.radians(90.833)) / (math.cos(lat_rad) * math.cos(decl))
        - math.tan(lat_rad) * math.tan(decl)
    )
    sunrise_min: Optional[float] = None
    sunset_min: Optional[float] = None
    if -1.0 <= cos_ha_sr <= 1.0:
        ha_sr_deg = math.degrees(math.acos(cos_ha_sr))
        sunrise_min = 720.0 - 4.0 * (lon + ha_sr_deg) - eqtime + 60.0 * tz
        sunset_min = 720.0 - 4.0 * (lon - ha_sr_deg) - eqtime + 60.0 * tz
        sunrise_min %= 1440.0
        sunset_min %= 1440.0

    # Haurwitz-like clear-sky GHI approximation (W/m^2) when sun is above horizon
    if elev_deg > 0.0:
        sin_e = math.sin(math.radians(elev_deg))
        ghi = 1098.0 * sin_e * math.exp(-0.059 / max(0.05, sin_e))
    else:
        ghi = 0.0

    return SolarState(
        elevation_deg=elev_deg,
        sunrise_minutes=sunrise_min,
        sunset_minutes=sunset_min,
        estimated_clear_sky_ghi=max(0.0, ghi),
    )


def format_minutes_hhmm(minutes: Optional[float]) -> str:
    if minutes is None:
        return "--:--"
    total = int(round(minutes)) % 1440
    h, m = divmod(total, 60)
    return f"{h:02d}:{m:02d}"


def parse_hhmm_to_minutes(text: str) -> Optional[float]:
    parts = text.strip().split(":")
    if len(parts) != 2:
        return None
    try:
        h = int(parts[0])
        m = int(parts[1])
    except ValueError:
        return None
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return float(h * 60 + m)


def parse_iso_time_to_minutes(iso_str: str) -> Optional[float]:
    """Extract local minutes since midnight from '2026-12-30T07:35'."""
    if not iso_str or "T" not in iso_str:
        return None
    time_part = iso_str.split("T", 1)[1][:5]
    return parse_hhmm_to_minutes(time_part)
