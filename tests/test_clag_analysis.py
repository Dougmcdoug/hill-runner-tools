"""Unit tests for the Clag & Inversion atmospheric physics and chart builders."""

from __future__ import annotations

from datetime import datetime

import pytest

from hill_tool.core.geo import UK_HUBS
from hill_tool.core.models import Hill, PressureLevelSample, WeatherSnapshot
from hill_tool.features.clag_inversion.analysis import (
    ClagStatus,
    analyze_hill,
    calculate_wind_chill_c,
    describe_wind_advisory,
    detect_thermal_inversion,
    estimate_cloud_base_m,
    estimate_summit_temperature_c,
    estimate_summit_wind_kmh,
)
from hill_tool.features.clag_inversion.charts import (
    build_hourly_timeline_figure,
    build_vertical_profile_figure,
)


def test_estimate_cloud_base_espy_formula() -> None:
    """Check LCL cloud base rises 125m per 1 °C dew-point spread above model terrain."""
    snap = WeatherSnapshot(
        timestamp=datetime(2026, 12, 21, 9, 0),
        model_elevation_m=200.0,
        temperature_2m_c=8.0,
        dew_point_2m_c=4.0,  # 4 °C spread -> +500m -> 700m ASL
    )
    assert estimate_cloud_base_m(snap) == pytest.approx(700.0)

    # Dew point higher than temp (sensor noise) clamps spread to 0.
    saturated = snap.model_copy(update={"dew_point_2m_c": 9.0})
    assert estimate_cloud_base_m(saturated) == pytest.approx(200.0)


def test_detect_thermal_inversion_positive_and_negative(
    inversion_snapshot: WeatherSnapshot,
    clag_snapshot: WeatherSnapshot,
) -> None:
    """Confirm upper-air warm nose triggers inversion detection while steep lapse does not."""
    inv = detect_thermal_inversion(inversion_snapshot)
    assert inv.has_thermal_inversion is True
    assert inv.strength_c >= 2.5
    assert inv.lid_altitude_m is not None
    assert inv.upper_air_rh_pct == pytest.approx(25.0)

    normal = detect_thermal_inversion(clag_snapshot)
    assert normal.has_thermal_inversion is False
    assert normal.strength_c == 0.0


def test_summit_temperature_interpolates_warm_inversion_nose(
    helvellyn: Hill,
    inversion_snapshot: WeatherSnapshot,
) -> None:
    """Summit sitting in a warm inversion nose should be warmer than the valley."""
    temp = estimate_summit_temperature_c(helvellyn, inversion_snapshot)
    assert temp > inversion_snapshot.temperature_2m_c


def test_wind_chill_and_advisory_bands() -> None:
    """Check wind chill math and UK wind advisory thresholds."""
    # Below 10 °C and >= 4.8 km/h reduces perceived temperature.
    assert calculate_wind_chill_c(2.0, 40.0) < -3.0
    # Warm or calm air returns raw air temperature unchanged.
    assert calculate_wind_chill_c(15.0, 40.0) == 15.0
    assert calculate_wind_chill_c(2.0, 3.0) == 2.0

    assert "Calm" in describe_wind_advisory(10.0)
    assert "Gale" in describe_wind_advisory(72.0)
    assert "Severe gale" in describe_wind_advisory(95.0)


def test_analyze_hill_detects_inversion_on_high_summit(
    helvellyn: Hill,
    inversion_snapshot: WeatherSnapshot,
) -> None:
    """Helvellyn (950m) above a ~320m valley fog lid should classify as INVERSION."""
    result = analyze_hill(helvellyn, inversion_snapshot, origin=UK_HUBS["Kendal"])
    assert result.status == ClagStatus.INVERSION
    assert result.inversion_score >= 70
    assert result.view_score >= 75
    assert result.drive_minutes is not None and result.drive_minutes > 0


def test_analyze_hill_detects_clag_in_atlantic_front(
    helvellyn: Hill,
    clag_snapshot: WeatherSnapshot,
) -> None:
    """Helvellyn (950m) buried in 320m cloud deck with heavy rain should classify as CLAG."""
    result = analyze_hill(helvellyn, clag_snapshot)
    assert result.status == ClagStatus.CLAG
    assert result.inversion_score == 0
    assert result.cloud_margin_m < -500
    assert result.view_score < 30
    assert estimate_summit_wind_kmh(helvellyn, clag_snapshot) > 70.0


def test_analyze_hill_clear_below_cloud_base(loughrigg_fell: Hill) -> None:
    """Low summit (335m) sitting well beneath a 700m cloud ceiling should classify as CLEAR."""
    snap = WeatherSnapshot(
        timestamp=datetime(2026, 12, 21, 11, 0),
        model_elevation_m=150.0,
        temperature_2m_c=8.0,
        dew_point_2m_c=3.6,  # Spread 4.4 °C -> cloud base ~700m ASL (+365m margin!)
        cloud_cover_low_pct=75.0,
        cloud_cover_mid_pct=40.0,
        wind_speed_10m_kmh=18.0,
        precipitation_mm=0.0,
    )
    result = analyze_hill(loughrigg_fell, snap)
    assert result.status == ClagStatus.CLEAR
    assert result.cloud_margin_m > 300


def test_analyze_hill_clear_low_cloud_sky(helvellyn: Hill) -> None:
    """High summit under mostly clear skies (<25% low cloud) should classify as CLEAR."""
    snap = WeatherSnapshot(
        timestamp=datetime(2026, 12, 21, 13, 0),
        model_elevation_m=200.0,
        temperature_2m_c=9.0,
        dew_point_2m_c=1.0,
        cloud_cover_total_pct=15.0,
        cloud_cover_low_pct=10.0,
        cloud_cover_mid_pct=10.0,
        wind_speed_10m_kmh=14.0,
        precipitation_mm=0.0,
    )
    result = analyze_hill(helvellyn, snap)
    assert result.status == ClagStatus.CLEAR
    assert result.inversion_score == 0


def test_analyze_hill_broken_marginal(helvellyn: Hill) -> None:
    """Summit sitting right at the estimated cloud base should classify as BROKEN."""
    snap = WeatherSnapshot(
        timestamp=datetime(2026, 12, 21, 14, 0),
        model_elevation_m=200.0,
        temperature_2m_c=8.0,
        dew_point_2m_c=2.0,  # Cloud base 950m == Helvellyn summit!
        cloud_cover_low_pct=65.0,
        cloud_cover_mid_pct=35.0,
        wind_speed_10m_kmh=22.0,
        precipitation_mm=0.0,
        pressure_levels=[
            PressureLevelSample(pressure_hpa=850, altitude_m=1450.0, temperature_c=-1.0)
        ],
    )
    result = analyze_hill(helvellyn, snap)
    assert result.status == ClagStatus.BROKEN
    assert abs(result.cloud_margin_m) <= 20


def test_analyze_hill_snowfall_and_saturated_upper_air_forces_clag() -> None:
    """Cairngorms summit with active snowfall & saturated 925 hPa must classify as CLAG."""
    from hill_tool.core.models import Coordinates, HillList, Region

    meall = Hill(
        id="meall-a-bhuachaille",
        name="Meall a' Bhuachaille",
        region=Region.CAIRNGORMS,
        coords=Coordinates(lat=57.1818, lon=-3.6615),
        elevation_m=810,
        lists=[HillList.CORBETT],
    )
    snap = WeatherSnapshot(
        timestamp=datetime(2026, 12, 23, 13, 0),
        model_elevation_m=620.0,
        temperature_2m_c=0.5,
        dew_point_2m_c=-1.0,  # LCL alone would look ~808m (marginal/clear!)
        relative_humidity_2m_pct=90.0,
        cloud_cover_total_pct=95.0,
        cloud_cover_low_pct=85.0,
        cloud_cover_mid_pct=80.0,
        wind_speed_10m_kmh=28.0,
        precipitation_mm=0.6,
        snowfall_cm=0.5,
        weather_code=71,  # Light snow
        pressure_levels=[
            PressureLevelSample(
                pressure_hpa=950,
                altitude_m=540.0,
                temperature_c=0.8,
                relative_humidity_pct=94.0,
                cloud_cover_pct=85.0,
            ),
            PressureLevelSample(
                pressure_hpa=925,
                altitude_m=760.0,
                temperature_c=-0.8,
                relative_humidity_pct=104.0,  # Clamped to 100%
                cloud_cover_pct=95.0,
            ),
        ],
    )
    result = analyze_hill(meall, snap)
    assert result.status == ClagStatus.CLAG
    # Cloud base pulled down to saturated 950 hPa level (~540m), not stuck above summit.
    assert result.cloud_base_m <= 550
    assert "snow" in result.explanation.lower()
    assert result.weather_label == "Light snow"


def test_analyze_hill_fog_and_low_visibility_prevents_clear(loughrigg_fell: Hill) -> None:
    """Low visibility / WMO fog overrides a seemingly generous LCL margin."""
    snap = WeatherSnapshot(
        timestamp=datetime(2026, 12, 23, 13, 0),
        model_elevation_m=150.0,
        temperature_2m_c=5.0,
        dew_point_2m_c=2.0,
        cloud_cover_low_pct=20.0,
        visibility_m=1200.0,
        weather_code=45,
    )
    result = analyze_hill(loughrigg_fell, snap)
    assert result.status == ClagStatus.CLAG
    assert result.weather_label == "Fog"


def test_plotly_chart_builders(
    helvellyn: Hill,
    inversion_snapshot: WeatherSnapshot,
    clag_snapshot: WeatherSnapshot,
) -> None:
    """Verify both Plotly chart builders produce valid figures without raising."""
    a1 = analyze_hill(helvellyn, inversion_snapshot)
    a2 = analyze_hill(helvellyn, clag_snapshot)

    profile_fig = build_vertical_profile_figure(a1)
    assert len(profile_fig.data) == 2

    timeline_fig = build_hourly_timeline_figure([a1, a2], selected_index=1)
    assert len(timeline_fig.data) == 1

    empty_fig = build_hourly_timeline_figure([])
    assert len(empty_fig.data) == 0
