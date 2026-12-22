"""Unit tests for the async Open-Meteo WeatherService and demo scenario simulator."""

from __future__ import annotations

import httpx

from hill_tool.config import AppConfig
from hill_tool.core.models import Coordinates, Hill, Region
from hill_tool.features.clag_inversion.analysis import ClagStatus, analyze_hill
from hill_tool.services.weather import (
    WeatherScenario,
    WeatherService,
    generate_simulated_series,
    parse_open_meteo_location,
)


def _sample_open_meteo_payload(elevation: float = 210.0) -> dict:
    """Construct a minimal realistic Open-Meteo location payload."""
    return {
        "latitude": 54.52,
        "longitude": -3.02,
        "elevation": elevation,
        "hourly": {
            "time": ["2026-12-21T08:00", "2026-12-21T09:00"],
            "temperature_2m": [2.0, 2.5],
            "dew_point_2m": [1.0, 1.2],
            "relative_humidity_2m": [93.0, 91.0],
            "pressure_msl": [1030.0, 1031.0],
            "cloud_cover": [85.0, 80.0],
            "cloud_cover_low": [85.0, 80.0],
            "cloud_cover_mid": [5.0, 5.0],
            "cloud_cover_high": [10.0, 10.0],
            "wind_speed_10m": [10.0, 11.0],
            "wind_speed_80m": [16.0, 17.0],
            "wind_direction_10m": [135.0, 140.0],
            "precipitation": [0.0, 0.0],
            "precipitation_probability": [5.0, 5.0],
            "visibility": [2500.0, 3500.0],
            "freezing_level_height": [1800.0, 1850.0],
            "temperature_950hPa": [3.0, 3.2],
            "temperature_925hPa": [5.0, 5.1],
            "temperature_850hPa": [3.5, 3.6],
            "geopotential_height_950hPa": [600.0, 605.0],
            "geopotential_height_925hPa": [820.0, 825.0],
            "geopotential_height_850hPa": [1500.0, 1505.0],
            "relative_humidity_925hPa": [40.0, 42.0],
            "relative_humidity_850hPa": [30.0, 31.0],
            "wind_speed_925hPa": [18.0, 19.0],
            "wind_speed_850hPa": [22.0, 23.0],
        },
    }


def test_parse_open_meteo_location(helvellyn: Hill) -> None:
    """Confirm hourly values and upper-air pressure levels parse into ForecastSeries."""
    series = parse_open_meteo_location(helvellyn, _sample_open_meteo_payload())
    assert series.hill_id == helvellyn.id
    assert len(series.snapshots) == 2
    first = series.snapshots[0]
    assert first.model_elevation_m == 210.0
    assert len(first.pressure_levels) == 3
    assert [lvl.pressure_hpa for lvl in first.pressure_levels] == [950, 925, 850]


async def test_weather_service_batching_and_caching(helvellyn: Hill, ben_nevis: Hill) -> None:
    """Verify multi-hill batching, single-vs-list Open-Meteo parsing, and cache hits."""
    request_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        lat_param = request.url.params.get("latitude", "")
        count = len(lat_param.split(",")) if lat_param else 0
        if count == 1:
            return httpx.Response(200, json=_sample_open_meteo_payload())
        return httpx.Response(200, json=[_sample_open_meteo_payload() for _ in range(count)])

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        service = WeatherService(config=AppConfig(), http_client=client)

        # First call fetches both hills in 1 batched HTTP request.
        first_result = await service.get_forecasts([helvellyn, ben_nevis], WeatherScenario.LIVE)
        assert set(first_result.keys()) == {"helvellyn", "ben-nevis"}
        assert request_count == 1

        # Second call is served completely from TTLCache (0 extra HTTP requests).
        second_result = await service.get_forecasts([helvellyn, ben_nevis], WeatherScenario.LIVE)
        assert set(second_result.keys()) == {"helvellyn", "ben-nevis"}
        assert request_count == 1

        # Fetching >30 uncached hills splits cleanly across 2 batches.
        many_hills = [
            Hill(
                id=f"hill-{i}",
                name=f"Hill {i}",
                region=Region.LAKE_DISTRICT,
                coords=Coordinates(lat=54.4 + i * 0.01, lon=-3.0),
                elevation_m=600 + i,
            )
            for i in range(35)
        ]
        batch_result = await service.get_forecasts(many_hills, WeatherScenario.LIVE)
        assert len(batch_result) == 35
        assert request_count == 3  # +2 batches (30 + 5)


def test_simulated_scenarios_produce_expected_uk_conditions(helvellyn: Hill) -> None:
    """Ensure built-in demo scenarios reflect realistic clag, clear, and inversion physics."""
    inv_series = generate_simulated_series(helvellyn, WeatherScenario.CLASSIC_INVERSION, hours=24)
    assert len(inv_series.snapshots) == 24
    # Morning snapshot (hour 07:00) should produce a high-confidence inversion on Helvellyn.
    morning = next(s for s in inv_series.snapshots if s.timestamp.hour == 7)
    assert analyze_hill(helvellyn, morning).status == ClagStatus.INVERSION

    clag_series = generate_simulated_series(helvellyn, WeatherScenario.ATLANTIC_CLAG, hours=12)
    assert analyze_hill(helvellyn, clag_series.snapshots[0]).status == ClagStatus.CLAG

    clear_series = generate_simulated_series(helvellyn, WeatherScenario.CRISP_CLEAR, hours=12)
    assert analyze_hill(helvellyn, clear_series.snapshots[0]).status == ClagStatus.CLEAR
