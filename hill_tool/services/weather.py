"""Async Open-Meteo weather client and realistic UK scenario simulator.

Fetches hourly surface and pressure-level atmospheric forecasts for multiple
hills in batched HTTP calls, caches results with TTL expiry, and offers built-in
UK meteorological scenarios so users can test or demo the app offline.
"""

from __future__ import annotations

import asyncio
import math
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any

import httpx

from hill_tool.config import AppConfig
from hill_tool.core.cache import TTLCache
from hill_tool.core.models import (
    ForecastSeries,
    Hill,
    PressureLevelSample,
    WeatherSnapshot,
)

# Open-Meteo supports multi-coordinate queries; chunking keeps URL lengths safe.
_MAX_COORDS_PER_BATCH = 30

# Hourly variables requested from Open-Meteo (free tier, no API key required).
_HOURLY_VARIABLES: tuple[str, ...] = (
    "temperature_2m",
    "dew_point_2m",
    "relative_humidity_2m",
    "pressure_msl",
    "cloud_cover",
    "cloud_cover_low",
    "cloud_cover_mid",
    "cloud_cover_high",
    "wind_speed_10m",
    "wind_speed_80m",
    "wind_direction_10m",
    "precipitation",
    "precipitation_probability",
    "visibility",
    "freezing_level_height",
    # Pressure-level samples enable genuine upper-air thermal inversion checks.
    "temperature_950hPa",
    "temperature_925hPa",
    "temperature_850hPa",
    "geopotential_height_950hPa",
    "geopotential_height_925hPa",
    "geopotential_height_850hPa",
    "relative_humidity_925hPa",
    "relative_humidity_850hPa",
    "wind_speed_925hPa",
    "wind_speed_850hPa",
)

_PRESSURE_LEVELS: tuple[int, ...] = (950, 925, 850)


class WeatherScenario(str, Enum):
    """Data source selector supporting live forecasts and offline UK presets."""

    LIVE = "Live Open-Meteo Forecast"
    CLASSIC_INVERSION = "Demo: Classic Anticyclonic Inversion"
    ATLANTIC_CLAG = "Demo: Atlantic Clag & Gales"
    CRISP_CLEAR = "Demo: Crisp High-Pressure Clear"
    MARGINAL_BROKEN = "Demo: Showery Broken Cloud"


def _safe_float(values: list[Any] | None, index: int, default: float | None = None) -> float | None:
    """Safely extract a float at ``index`` from an Open-Meteo array."""
    if not values or index >= len(values):
        return default
    raw = values[index]
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def parse_open_meteo_location(
    hill: Hill,
    payload: dict[str, Any],
    source: str = "open-meteo",
) -> ForecastSeries:
    """Parse a single-location Open-Meteo JSON block into a ``ForecastSeries``.

    Args:
        hill: Target ``Hill`` corresponding to this Open-Meteo response entry.
        payload: Parsed JSON dictionary for one coordinate from Open-Meteo.
        source: Source label attached to the returned ``ForecastSeries``.

    Returns:
        A ``ForecastSeries`` populated with hourly ``WeatherSnapshot`` objects.
    """
    hourly = payload.get("hourly") or {}
    times: list[str] = hourly.get("time") or []
    model_elev = float(payload.get("elevation") or min(hill.elevation_m, 250))

    snapshots: list[WeatherSnapshot] = []
    for i, iso_ts in enumerate(times):
        temp_2m = _safe_float(hourly.get("temperature_2m"), i)
        dew_2m = _safe_float(hourly.get("dew_point_2m"), i)
        if temp_2m is None or dew_2m is None:
            continue

        # Assemble available pressure levels ordered from lowest altitude upwards.
        levels: list[PressureLevelSample] = []
        for hpa in _PRESSURE_LEVELS:
            alt = _safe_float(hourly.get(f"geopotential_height_{hpa}hPa"), i)
            lvl_temp = _safe_float(hourly.get(f"temperature_{hpa}hPa"), i)
            if alt is not None and lvl_temp is not None:
                levels.append(
                    PressureLevelSample(
                        pressure_hpa=hpa,
                        altitude_m=alt,
                        temperature_c=lvl_temp,
                        relative_humidity_pct=_safe_float(
                            hourly.get(f"relative_humidity_{hpa}hPa"), i
                        ),
                        wind_speed_kmh=_safe_float(hourly.get(f"wind_speed_{hpa}hPa"), i),
                    )
                )
        levels.sort(key=lambda s: s.altitude_m)

        snapshots.append(
            WeatherSnapshot(
                timestamp=datetime.fromisoformat(iso_ts),
                model_elevation_m=model_elev,
                temperature_2m_c=temp_2m,
                dew_point_2m_c=dew_2m,
                relative_humidity_2m_pct=_safe_float(
                    hourly.get("relative_humidity_2m"), i, 80.0
                )
                or 80.0,
                pressure_msl_hpa=_safe_float(hourly.get("pressure_msl"), i, 1013.25) or 1013.25,
                cloud_cover_total_pct=_safe_float(hourly.get("cloud_cover"), i, 50.0) or 0.0,
                cloud_cover_low_pct=_safe_float(hourly.get("cloud_cover_low"), i, 50.0) or 0.0,
                cloud_cover_mid_pct=_safe_float(hourly.get("cloud_cover_mid"), i, 0.0) or 0.0,
                cloud_cover_high_pct=_safe_float(hourly.get("cloud_cover_high"), i, 0.0) or 0.0,
                wind_speed_10m_kmh=_safe_float(hourly.get("wind_speed_10m"), i, 15.0) or 0.0,
                wind_speed_80m_kmh=_safe_float(hourly.get("wind_speed_80m"), i),
                wind_direction_10m_deg=_safe_float(
                    hourly.get("wind_direction_10m"), i, 240.0
                )
                or 0.0,
                precipitation_mm=_safe_float(hourly.get("precipitation"), i, 0.0) or 0.0,
                precipitation_prob_pct=_safe_float(hourly.get("precipitation_probability"), i),
                visibility_m=_safe_float(hourly.get("visibility"), i),
                freezing_level_m=_safe_float(hourly.get("freezing_level_height"), i),
                pressure_levels=levels,
            )
        )

    return ForecastSeries(hill_id=hill.id, source=source, snapshots=snapshots)


def generate_simulated_series(
    hill: Hill,
    scenario: WeatherScenario,
    hours: int = 48,
    start_time: datetime | None = None,
) -> ForecastSeries:
    """Synthesise a physically plausible hourly forecast for a UK demo scenario.

    Varies temperature, cloud cover, and lapse rates smoothly across latitude,
    longitude (wetter west vs drier east), and time of day so scrubbing the
    forecast hour slider shows realistic diurnal evolution (e.g., morning
    valley inversions lifting by mid-afternoon).

    Args:
        hill: Target ``Hill`` for the synthetic series.
        scenario: One of the demo ``WeatherScenario`` presets.
        hours: Number of hourly steps to generate.
        start_time: Starting UTC datetime (defaults to current whole hour).

    Returns:
        Populated ``ForecastSeries`` for ``hill``.
    """
    base_time = (start_time or datetime.now(timezone.utc)).replace(
        minute=0, second=0, microsecond=0, tzinfo=None
    )
    # Approximate NWP valley/grid elevation beneath the mountain.
    model_elev = min(max(hill.elevation_m * 0.35, 90.0), 420.0)
    # Regional gradients: farther north is slightly cooler; farther west is damper.
    north_offset = (hill.coords.lat - 54.5) * 0.45
    west_wetness = max(0.0, (-hill.coords.lon - 2.0) * 4.5)

    snapshots: list[WeatherSnapshot] = []
    for h in range(hours):
        ts = base_time + timedelta(hours=h)
        # Diurnal cycle peaks near 14:00 local time and troughs near 05:00.
        diurnal = math.sin(((ts.hour - 8) / 24.0) * 2.0 * math.pi)

        if scenario == WeatherScenario.CLASSIC_INVERSION:
            # Cold damp valley air trapped under a warm dry anticyclone aloft.
            # Morning hours (05:00-11:00) have the sharpest inversion; afternoon lifts slightly.
            t2m = 2.0 - north_offset + diurnal * 2.4
            spread = max(0.4, 1.0 + max(0.0, diurnal) * 2.2)
            td2m = t2m - spread
            low_cloud = min(98.0, max(35.0, 86.0 - max(0.0, diurnal) * 22.0 + west_wetness * 0.3))
            mid_cloud = 8.0
            high_cloud = 12.0
            pressure = 1033.0
            wind10 = 9.0 + abs(diurnal) * 3.0
            wind80 = 15.0 + abs(diurnal) * 4.0
            wind_dir = 120.0
            precip = 0.0
            precip_prob = 5.0
            vis = 1800.0 if diurnal <= 0.2 else 4500.0
            # Warm nose aloft at 925 hPa (~820m) and 850 hPa (~1500m) creates a real inversion.
            t950 = t2m + 1.2
            t925 = t2m + 3.8
            t850 = t2m + 2.5
            rh925 = 42.0
            rh850 = 28.0
            freezing = 1850.0 - north_offset * 110.0

        elif scenario == WeatherScenario.ATLANTIC_CLAG:
            # Deep Atlantic low: mild, saturated, low cloud base and gale-force ridge winds.
            t2m = 7.5 - north_offset + diurnal * 1.0
            # Slight drying in the rain shadow of the East (Cairngorms/Pennines).
            east_relief = max(0.0, (hill.coords.lon + 3.2) * 0.4)
            spread = max(0.3, 0.8 + east_relief)
            td2m = t2m - spread
            low_cloud = min(100.0, max(65.0, 92.0 + west_wetness * 0.6 - east_relief * 15.0))
            mid_cloud = 85.0
            high_cloud = 70.0
            pressure = 991.0
            wind10 = 42.0 + west_wetness * 1.1
            wind80 = 66.0 + west_wetness * 1.4
            wind_dir = 235.0
            precip = round(max(0.2, 2.2 + west_wetness * 0.12 - east_relief * 0.8), 1)
            precip_prob = 88.0
            vis = 1400.0
            # Steep saturated lapse rate aloft (no inversion).
            t950 = t2m - 2.6
            t925 = t2m - 4.4
            t850 = t2m - 9.0
            rh925 = 96.0
            rh850 = 92.0
            freezing = max(550.0, 1200.0 - north_offset * 140.0)

        elif scenario == WeatherScenario.CRISP_CLEAR:
            # Dry high-pressure day with wide dew-point depression and superb visibility.
            t2m = 6.5 - north_offset + diurnal * 3.5
            spread = 7.5 + max(0.0, diurnal) * 2.5
            td2m = t2m - spread
            low_cloud = max(5.0, 14.0 + west_wetness * 0.2 - diurnal * 4.0)
            mid_cloud = 10.0
            high_cloud = 18.0
            pressure = 1025.0
            wind10 = 14.0
            wind80 = 22.0
            wind_dir = 320.0
            precip = 0.0
            precip_prob = 5.0
            vis = 35000.0
            t950 = t2m - 2.4
            t925 = t2m - 4.2
            t850 = t2m - 8.8
            rh925 = 48.0
            rh850 = 38.0
            freezing = max(700.0, 1350.0 - north_offset * 120.0)

        else:
            # MARGINAL_BROKEN: cloud base hovers around 650-900m, brushing mid/high summits.
            t2m = 6.0 - north_offset + diurnal * 2.2
            spread = max(2.2, 3.8 + diurnal * 1.4 - west_wetness * 0.08)
            td2m = t2m - spread
            low_cloud = min(90.0, max(35.0, 62.0 + west_wetness * 0.7 - diurnal * 8.0))
            mid_cloud = 45.0
            high_cloud = 30.0
            pressure = 1011.0
            wind10 = 26.0
            wind80 = 40.0
            wind_dir = 280.0
            precip = 0.4 if (h % 5 == 0) else 0.0
            precip_prob = 40.0
            vis = 9000.0
            t950 = t2m - 2.5
            t925 = t2m - 4.5
            t850 = t2m - 9.2
            rh925 = 82.0
            rh850 = 72.0
            freezing = max(650.0, 1150.0 - north_offset * 130.0)

        # Approximate surface RH from temperature and dew point using Magnus ratio.
        rh_surface = min(100.0, max(15.0, 100.0 - 5.0 * max(0.0, t2m - td2m)))
        total_cloud = min(100.0, max(low_cloud, mid_cloud * 0.85, high_cloud * 0.6))

        levels = [
            PressureLevelSample(
                pressure_hpa=950,
                altitude_m=560.0 + (pressure - 1013.0) * 8.0,
                temperature_c=round(t950, 1),
                relative_humidity_pct=min(100.0, rh925 + 8.0),
                wind_speed_kmh=round(wind80 * 0.95, 1),
            ),
            PressureLevelSample(
                pressure_hpa=925,
                altitude_m=780.0 + (pressure - 1013.0) * 8.0,
                temperature_c=round(t925, 1),
                relative_humidity_pct=rh925,
                wind_speed_kmh=round(wind80 * 1.15, 1),
            ),
            PressureLevelSample(
                pressure_hpa=850,
                altitude_m=1460.0 + (pressure - 1013.0) * 8.0,
                temperature_c=round(t850, 1),
                relative_humidity_pct=rh850,
                wind_speed_kmh=round(wind80 * 1.35, 1),
            ),
        ]

        snapshots.append(
            WeatherSnapshot(
                timestamp=ts,
                model_elevation_m=round(model_elev, 1),
                temperature_2m_c=round(t2m, 1),
                dew_point_2m_c=round(td2m, 1),
                relative_humidity_2m_pct=round(rh_surface, 1),
                pressure_msl_hpa=round(pressure, 1),
                cloud_cover_total_pct=round(total_cloud, 1),
                cloud_cover_low_pct=round(low_cloud, 1),
                cloud_cover_mid_pct=round(mid_cloud, 1),
                cloud_cover_high_pct=round(high_cloud, 1),
                wind_speed_10m_kmh=round(wind10, 1),
                wind_speed_80m_kmh=round(wind80, 1),
                wind_direction_10m_deg=wind_dir,
                precipitation_mm=precip,
                precipitation_prob_pct=precip_prob,
                visibility_m=vis,
                freezing_level_m=round(freezing, 0),
                pressure_levels=levels,
            )
        )

    return ForecastSeries(hill_id=hill.id, source=scenario.value, snapshots=snapshots)


class WeatherService:
    """Fetches, batches, and caches weather forecasts for UK hills.

    Supports both live Open-Meteo API calls and simulated UK meteorological
    scenarios for offline exploration and testing.
    """

    def __init__(
        self,
        config: AppConfig,
        cache: TTLCache[str, ForecastSeries] | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        """Initialise the weather service.

        Args:
            config: Application configuration containing API URLs and TTLs.
            cache: Optional TTL cache for ``ForecastSeries`` objects.
            http_client: Optional custom ``httpx.AsyncClient`` (useful in tests).
        """
        self.config = config
        self.cache = cache or TTLCache(ttl_seconds=config.weather_cache_ttl_seconds)
        self._injected_client = http_client

    async def get_forecasts(
        self,
        hills: list[Hill],
        scenario: WeatherScenario = WeatherScenario.LIVE,
        forecast_days: int = 2,
    ) -> dict[str, ForecastSeries]:
        """Fetch hourly forecast series for a list of hills.

        Args:
            hills: Hills to obtain forecasts for.
            scenario: ``WeatherScenario.LIVE`` for real Open-Meteo data or a
                demo preset for offline simulation.
            forecast_days: Number of forecast days (1-7) for live requests.

        Returns:
            Dictionary mapping ``hill.id`` to its ``ForecastSeries``.

        Raises:
            httpx.HTTPError: If a live Open-Meteo request fails.
        """
        if not hills:
            return {}

        if scenario != WeatherScenario.LIVE:
            return {
                hill.id: generate_simulated_series(
                    hill, scenario=scenario, hours=forecast_days * 24
                )
                for hill in hills
            }

        results: dict[str, ForecastSeries] = {}
        missing: list[Hill] = []

        # Serve cached hills immediately and only query Open-Meteo for misses.
        for hill in hills:
            cache_key = f"open-meteo:{hill.id}:{forecast_days}"
            cached = self.cache.get(cache_key)
            if cached is not None:
                results[hill.id] = cached
            else:
                missing.append(hill)

        if not missing:
            return results

        fetched = await self._fetch_open_meteo_batched(missing, forecast_days=forecast_days)
        for hill_id, series in fetched.items():
            self.cache.set(f"open-meteo:{hill_id}:{forecast_days}", series)
            results[hill_id] = series

        return results

    async def _fetch_open_meteo_batched(
        self,
        hills: list[Hill],
        forecast_days: int,
    ) -> dict[str, ForecastSeries]:
        """Query Open-Meteo in chunks of up to 30 coordinates concurrently.

        Args:
            hills: Uncached hills to request from Open-Meteo.
            forecast_days: Number of forecast days requested.

        Returns:
            Mapping of ``hill.id`` to parsed ``ForecastSeries``.
        """
        batches = [
            hills[i : i + _MAX_COORDS_PER_BATCH]
            for i in range(0, len(hills), _MAX_COORDS_PER_BATCH)
        ]

        owns_client = self._injected_client is None
        client = self._injected_client or httpx.AsyncClient(
            timeout=self.config.http_timeout_seconds
        )
        try:
            tasks = [
                self._fetch_single_batch(client, batch, forecast_days) for batch in batches
            ]
            batch_results = await asyncio.gather(*tasks)
        finally:
            if owns_client:
                await client.aclose()

        merged: dict[str, ForecastSeries] = {}
        for part in batch_results:
            merged.update(part)
        return merged

    async def _fetch_single_batch(
        self,
        client: httpx.AsyncClient,
        batch: list[Hill],
        forecast_days: int,
    ) -> dict[str, ForecastSeries]:
        """Execute one multi-coordinate Open-Meteo HTTP request.

        Args:
            client: Active ``httpx.AsyncClient``.
            batch: Slice of 1..30 hills to query together.
            forecast_days: Number of days to request.

        Returns:
            Parsed forecasts keyed by ``hill.id``.
        """
        params = {
            "latitude": ",".join(f"{h.coords.lat:.4f}" for h in batch),
            "longitude": ",".join(f"{h.coords.lon:.4f}" for h in batch),
            "hourly": ",".join(_HOURLY_VARIABLES),
            "forecast_days": str(forecast_days),
            "timezone": "Europe/London",
        }
        response = await client.get(self.config.open_meteo_url, params=params)
        response.raise_for_status()
        data = response.json()

        # Open-Meteo returns a dict for 1 coordinate, or a list of dicts for >1.
        locations: list[dict[str, Any]] = data if isinstance(data, list) else [data]
        parsed: dict[str, ForecastSeries] = {}
        for hill, loc_payload in zip(batch, locations, strict=False):
            parsed[hill.id] = parse_open_meteo_location(hill, loc_payload)
        return parsed
