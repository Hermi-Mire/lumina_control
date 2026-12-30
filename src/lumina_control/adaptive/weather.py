"""Open-Meteo global weather/solar-radiation & city geocoding client (zero API key)."""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.parse
import urllib.request
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

from .solar import parse_iso_time_to_minutes

_logger = logging.getLogger(__name__)

# Natural daylight luminous efficacy constant (~110 lm/W; CIE / daylight photometry)
DAYLIGHT_LUMINOUS_EFFICACY_LM_PER_W = 110.0


@dataclass(frozen=True)
class WeatherLightSnapshot:
    """Real-time outdoor irradiance & astronomical data from Open-Meteo."""

    shortwave_radiation_wm2: float
    cloud_cover_pct: float
    is_day: bool
    sunrise_minutes: Optional[float]
    sunset_minutes: Optional[float]
    fetched_ts: float
    source_name: str = "Open-Meteo"

    @property
    def estimated_outdoor_lux(self) -> float:
        return max(0.0, self.shortwave_radiation_wm2 * DAYLIGHT_LUMINOUS_EFFICACY_LM_PER_W)


class AmbientLightProvider(ABC):
    """Extensible interface for future hardware ALS / webcam / USB lux meter plugins."""

    provider_id: str = "ambient_generic"
    display_name: str = "Ambient Light Sensor"

    @abstractmethod
    def read_indoor_lux(self) -> Optional[float]:
        """Return measured indoor ambient illuminance in lux, or None if unavailable."""


class OpenMeteoClient:
    """Zero-API-key global client for Open-Meteo weather/radiation & city geocoding."""

    FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
    GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"

    def __init__(self, cache_ttl_sec: float = 900.0, timeout_sec: float = 8.0) -> None:
        self._cache_ttl = cache_ttl_sec
        self._timeout = timeout_sec
        self._lock = threading.Lock()
        self._cached: Optional[WeatherLightSnapshot] = None
        self._cached_coords: Optional[tuple[float, float]] = None

    def get_snapshot(
        self,
        latitude: float,
        longitude: float,
        *,
        force_refresh: bool = False,
    ) -> Optional[WeatherLightSnapshot]:
        lat = max(-89.5, min(89.5, float(latitude)))
        lon = max(-180.0, min(180.0, float(longitude)))
        coords = (round(lat, 3), round(lon, 3))
        with self._lock:
            now = time.monotonic()
            if (
                not force_refresh
                and self._cached is not None
                and self._cached_coords == coords
                and (now - self._cached.fetched_ts) < self._cache_ttl
            ):
                return self._cached

            params = urllib.parse.urlencode(
                {
                    "latitude": f"{lat:.4f}",
                    "longitude": f"{lon:.4f}",
                    "current": "cloud_cover,shortwave_radiation,is_day",
                    "daily": "sunrise,sunset",
                    "timezone": "auto",
                    "forecast_days": 1,
                }
            )
            url = f"{self.FORECAST_URL}?{params}"
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "LuminaControl/0.8"})
                with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))

                cur = data.get("current") or {}
                daily = data.get("daily") or {}
                sr_list = daily.get("sunrise") or []
                ss_list = daily.get("sunset") or []

                snap = WeatherLightSnapshot(
                    shortwave_radiation_wm2=float(cur.get("shortwave_radiation") or 0.0),
                    cloud_cover_pct=float(cur.get("cloud_cover") or 0.0),
                    is_day=bool(int(cur.get("is_day") or 0)),
                    sunrise_minutes=parse_iso_time_to_minutes(sr_list[0]) if sr_list else None,
                    sunset_minutes=parse_iso_time_to_minutes(ss_list[0]) if ss_list else None,
                    fetched_ts=time.monotonic(),
                )
                self._cached = snap
                self._cached_coords = coords
                _logger.info(
                    "Open-Meteo fetched (%.4f, %.4f): GHI=%.1f W/m2, cloud=%.0f%%, is_day=%s",
                    lat,
                    lon,
                    snap.shortwave_radiation_wm2,
                    snap.cloud_cover_pct,
                    snap.is_day,
                )
                return snap
            except Exception as exc:
                _logger.warning("Open-Meteo fetch failed (falling back to offline NOAA): %r", exc)
                return self._cached

    def geocode_city(self, city_name: str) -> Optional[tuple[str, float, float]]:
        """Resolve a user-entered city name to public city-center (display_name, lat, lon)."""
        q = city_name.strip()
        if not q:
            return None
        params = urllib.parse.urlencode({"name": q, "count": 1, "language": "zh", "format": "json"})
        url = f"{self.GEOCODE_URL}?{params}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "LuminaControl/0.6"})
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            results = data.get("results") or []
            if not results:
                return None
            first = results[0]
            name = str(first.get("name") or q)
            admin = str(first.get("admin1") or "")
            country = str(first.get("country") or "")
            label = " · ".join(p for p in (name, admin, country) if p)
            return label, round(float(first["latitude"]), 4), round(float(first["longitude"]), 4)
        except Exception as exc:
            _logger.warning("Open-Meteo geocode failed for %r: %r", q, exc)
            return None
