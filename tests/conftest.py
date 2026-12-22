"""Shared pytest fixtures for Hill Tool tests."""

from __future__ import annotations

from datetime import datetime

import pytest

from hill_tool.core.models import (
    Coordinates,
    Hill,
    HillList,
    PressureLevelSample,
    Region,
    WeatherSnapshot,
)


@pytest.fixture
def helvellyn() -> Hill:
    """Return a Lake District high summit (950m) fixture."""
    return Hill(
        id="helvellyn",
        name="Helvellyn",
        region=Region.LAKE_DISTRICT,
        coords=Coordinates(lat=54.5270, lon=-3.0165),
        elevation_m=950,
        prominence_m=712,
        grid_ref="NY342151",
        lists=[HillList.WAINWRIGHT, HillList.MARILYN, HillList.HEWITT],
    )


@pytest.fixture
def loughrigg_fell() -> Hill:
    """Return a low Lake District summit (335m) fixture."""
    return Hill(
        id="loughrigg-fell",
        name="Loughrigg Fell",
        region=Region.LAKE_DISTRICT,
        coords=Coordinates(lat=54.4426, lon=-3.0124),
        elevation_m=335,
        prominence_m=165,
        grid_ref="NY346051",
        lists=[HillList.WAINWRIGHT, HillList.MARILYN],
    )


@pytest.fixture
def ben_nevis() -> Hill:
    """Return Scotland's highest Munro (1345m) fixture."""
    return Hill(
        id="ben-nevis",
        name="Ben Nevis",
        region=Region.WEST_HIGHLANDS,
        coords=Coordinates(lat=56.7969, lon=-5.0036),
        elevation_m=1345,
        prominence_m=1345,
        grid_ref="NN166712",
        lists=[HillList.MUNRO, HillList.MARILYN],
    )


@pytest.fixture
def inversion_snapshot() -> WeatherSnapshot:
    """Return a classic UK anticyclonic thermal-inversion weather snapshot."""
    return WeatherSnapshot(
        timestamp=datetime(2026, 12, 21, 8, 0),
        model_elevation_m=220.0,
        temperature_2m_c=1.0,
        dew_point_2m_c=0.2,  # Spread 0.8 °C -> cloud base ~320m ASL
        relative_humidity_2m_pct=94.0,
        pressure_msl_hpa=1034.0,
        cloud_cover_total_pct=88.0,
        cloud_cover_low_pct=88.0,
        cloud_cover_mid_pct=5.0,
        cloud_cover_high_pct=10.0,
        wind_speed_10m_kmh=8.0,
        wind_speed_80m_kmh=14.0,
        wind_direction_10m_deg=110.0,
        precipitation_mm=0.0,
        freezing_level_m=1900.0,
        pressure_levels=[
            PressureLevelSample(
                pressure_hpa=950,
                altitude_m=620.0,
                temperature_c=2.5,
                relative_humidity_pct=65.0,
                wind_speed_kmh=15.0,
            ),
            PressureLevelSample(
                pressure_hpa=925,
                altitude_m=840.0,
                temperature_c=5.5,
                relative_humidity_pct=38.0,
                wind_speed_kmh=18.0,
            ),
            PressureLevelSample(
                pressure_hpa=850,
                altitude_m=1520.0,
                temperature_c=3.8,
                relative_humidity_pct=25.0,
                wind_speed_kmh=22.0,
            ),
        ],
    )


@pytest.fixture
def clag_snapshot() -> WeatherSnapshot:
    """Return a wet Atlantic frontal clag-and-gale weather snapshot."""
    return WeatherSnapshot(
        timestamp=datetime(2026, 12, 21, 12, 0),
        model_elevation_m=220.0,
        temperature_2m_c=7.0,
        dew_point_2m_c=6.2,  # Spread 0.8 °C -> cloud base ~320m ASL
        relative_humidity_2m_pct=96.0,
        pressure_msl_hpa=990.0,
        cloud_cover_total_pct=100.0,
        cloud_cover_low_pct=96.0,
        cloud_cover_mid_pct=90.0,
        cloud_cover_high_pct=80.0,
        wind_speed_10m_kmh=46.0,
        wind_speed_80m_kmh=72.0,
        wind_direction_10m_deg=235.0,
        precipitation_mm=3.4,
        freezing_level_m=1100.0,
        pressure_levels=[
            PressureLevelSample(
                pressure_hpa=950,
                altitude_m=520.0,
                temperature_c=5.0,
                relative_humidity_pct=98.0,
                wind_speed_kmh=70.0,
            ),
            PressureLevelSample(
                pressure_hpa=925,
                altitude_m=740.0,
                temperature_c=3.4,
                relative_humidity_pct=97.0,
                wind_speed_kmh=82.0,
            ),
            PressureLevelSample(
                pressure_hpa=850,
                altitude_m=1410.0,
                temperature_c=-1.2,
                relative_humidity_pct=95.0,
                wind_speed_kmh=94.0,
            ),
        ],
    )
