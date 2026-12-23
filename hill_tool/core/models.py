"""Shared Pydantic domain models used across all Hill Tool features.

Keeping hill, geographic, and meteorological models in ``hill_tool.core`` lets
future modules (such as Bog-o-Meter, Lee-Slope Camp Finder, or Bagging
Optimizers) share a single canonical representation without duplicating types.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator


class Region(str, Enum):
    """Major hillwalking and fell-running regions of North England and Scotland."""

    LAKE_DISTRICT = "Lake District"
    YORKSHIRE_DALES = "Yorkshire Dales"
    PEAK_DISTRICT = "Peak District"
    NORTH_PENNINES = "North Pennines"
    CHEVIOTS = "Cheviots & Northumberland"
    SOUTHERN_UPLANDS = "Southern Uplands"
    CAIRNGORMS = "Cairngorms"
    WEST_HIGHLANDS = "West Highlands"
    CENTRAL_HIGHLANDS = "Central Highlands"
    NORTHWEST_HIGHLANDS = "Northwest Highlands"
    SKYE_AND_ISLANDS = "Skye & Islands"


class HillList(str, Enum):
    """Recognised British hill-bagging classifications."""

    MUNRO = "Munro"
    CORBETT = "Corbett"
    GRAHAM = "Graham"
    DONALD = "Donald"
    WAINWRIGHT = "Wainwright"
    MARILYN = "Marilyn"
    HEWITT = "Hewitt"
    NUTTALL = "Nuttall"
    ETHEL = "Ethel"
    YORKSHIRE_THREE_PEAKS = "Yorkshire Three Peaks"


class Coordinates(BaseModel):
    """WGS84 geographic coordinate pair.

    Attributes:
        lat: Latitude in decimal degrees (-90 to 90).
        lon: Longitude in decimal degrees (-180 to 180).
    """

    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)


class Hill(BaseModel):
    """Canonical representation of a UK hill or mountain summit.

    Attributes:
        id: Unique slug identifier (e.g., ``"helvellyn"``).
        name: Display name of the summit.
        region: Geographic region in North England or Scotland.
        coords: Summit WGS84 coordinates.
        elevation_m: Summit altitude above Ordnance Datum in metres.
        prominence_m: Topographic prominence (drop) in metres.
        grid_ref: Optional 6-figure Ordnance Survey grid reference.
        lists: Bagging lists the summit belongs to.
        notes: Optional local trailhead or character note.
    """

    id: str
    name: str
    region: Region
    coords: Coordinates
    elevation_m: int = Field(..., ge=0, le=2000)
    prominence_m: int = Field(default=30, ge=0)
    grid_ref: str = ""
    lists: list[HillList] = Field(default_factory=list)
    notes: str = ""


class PressureLevelSample(BaseModel):
    """Atmospheric measurement at a specific isobaric pressure level.

    Used to detect real thermal inversions aloft (e.g. 950 hPa ~550m,
    925 hPa ~760m, 850 hPa ~1450m) rather than relying solely on surface data.

    Attributes:
        pressure_hpa: Pressure level in hectopascals (e.g., 925 or 850).
        altitude_m: Geopotential height above sea level in metres.
        temperature_c: Air temperature at this level in degrees Celsius.
        relative_humidity_pct: Relative humidity percentage clamped to 0-100
            (NWP upper-air models can report >100% during ice supersaturation).
        wind_speed_kmh: Wind speed at this level in km/h, if known.
    """

    pressure_hpa: int
    altitude_m: float
    temperature_c: float
    relative_humidity_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    cloud_cover_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    wind_speed_kmh: float | None = Field(default=None, ge=0.0)

    @field_validator("relative_humidity_pct", "cloud_cover_pct", mode="before")
    @classmethod
    def _clamp_rh(cls, value: float | None) -> float | None:
        """Clamp NWP supersaturated (>100%) or slightly negative percentages to [0, 100]."""
        if value is None:
            return None
        return max(0.0, min(100.0, float(value)))

    @field_validator("wind_speed_kmh", mode="before")
    @classmethod
    def _clamp_wind(cls, value: float | None) -> float | None:
        """Clamp tiny negative floating-point wind artefacts to 0."""
        if value is None:
            return None
        return max(0.0, float(value))


class WeatherSnapshot(BaseModel):
    """Point-in-time meteorological conditions for a hill's grid cell.

    Attributes:
        timestamp: Forecast validity time (local or UTC ISO datetime).
        model_elevation_m: Terrain elevation (m ASL) of the NWP model grid cell.
            Open-Meteo's 2m temperature and dew point apply at this altitude,
            which is often lower than a sharp summit peak.
        temperature_2m_c: Air temperature 2m above the model grid elevation (°C).
        dew_point_2m_c: Dew point temperature 2m above the model grid elevation (°C).
        relative_humidity_2m_pct: Surface relative humidity (%).
        pressure_msl_hpa: Mean sea-level atmospheric pressure (hPa).
        cloud_cover_total_pct: Total sky cloud cover percentage (0-100).
        cloud_cover_low_pct: Low-level cloud cover (<2-3 km) percentage (0-100).
        cloud_cover_mid_pct: Mid-level cloud cover (3-8 km) percentage (0-100).
        cloud_cover_high_pct: High-level cloud cover (>8 km) percentage (0-100).
        wind_speed_10m_kmh: Wind speed at 10m above model surface (km/h).
        wind_speed_80m_kmh: Wind speed at 80m above model surface (km/h).
        wind_direction_10m_deg: Meteorological wind direction in degrees (0-360).
        precipitation_mm: Forecast precipitation accumulation for the hour (mm).
        precipitation_prob_pct: Probability of precipitation (0-100), if provided.
        visibility_m: Horizontal visibility at surface in metres, if provided.
        freezing_level_m: 0°C isotherm altitude above sea level (m), if provided.
        pressure_levels: Optional list of upper-air pressure level samples,
            ordered from lowest altitude (highest pressure) to highest altitude.
    """

    timestamp: datetime
    model_elevation_m: float
    temperature_2m_c: float
    dew_point_2m_c: float
    relative_humidity_2m_pct: float = Field(default=80.0, ge=0.0, le=100.0)
    pressure_msl_hpa: float = 1013.25
    cloud_cover_total_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    cloud_cover_low_pct: float = Field(default=50.0, ge=0.0, le=100.0)
    cloud_cover_mid_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    cloud_cover_high_pct: float = Field(default=0.0, ge=0.0, le=100.0)
    wind_speed_10m_kmh: float = Field(default=15.0, ge=0.0)
    wind_speed_80m_kmh: float | None = Field(default=None, ge=0.0)
    wind_direction_10m_deg: float = Field(default=240.0, ge=0.0, le=360.0)
    precipitation_mm: float = Field(default=0.0, ge=0.0)
    snowfall_cm: float = Field(default=0.0, ge=0.0)
    precipitation_prob_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    weather_code: int | None = None
    visibility_m: float | None = Field(default=None, ge=0.0)
    freezing_level_m: float | None = None
    pressure_levels: list[PressureLevelSample] = Field(default_factory=list)

    @field_validator(
        "relative_humidity_2m_pct",
        "cloud_cover_total_pct",
        "cloud_cover_low_pct",
        "cloud_cover_mid_pct",
        "cloud_cover_high_pct",
        "precipitation_prob_pct",
        mode="before",
    )
    @classmethod
    def _clamp_percentages(cls, value: float | None) -> float | None:
        """Clamp NWP percentage outputs (including supersaturation >100%) to [0, 100]."""
        if value is None:
            return None
        return max(0.0, min(100.0, float(value)))

    @field_validator(
        "wind_speed_10m_kmh",
        "wind_speed_80m_kmh",
        "precipitation_mm",
        "snowfall_cm",
        "visibility_m",
        mode="before",
    )
    @classmethod
    def _clamp_non_negative(cls, value: float | None) -> float | None:
        """Clamp tiny negative NWP rounding values to 0."""
        if value is None:
            return None
        return max(0.0, float(value))

    @field_validator("wind_direction_10m_deg", mode="before")
    @classmethod
    def _wrap_wind_direction(cls, value: float) -> float:
        """Normalise wind bearings into [0, 360)."""
        return float(value) % 360.0


class ForecastSeries(BaseModel):
    """Hourly forecast time-series for a single hill.

    Attributes:
        hill_id: Identifier matching ``Hill.id``.
        source: Data source descriptor (e.g., ``"open-meteo"`` or scenario name).
        snapshots: Chronologically ordered hourly ``WeatherSnapshot`` entries.
    """

    hill_id: str
    source: str
    snapshots: list[WeatherSnapshot] = Field(default_factory=list)
