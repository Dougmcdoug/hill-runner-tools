"""Application-wide configuration defaults and runtime settings."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AppConfig:
    """Immutable configuration settings for the Hill Tool application.

    Attributes:
        app_title: Display title shown in the browser tab and top header.
        open_meteo_url: Base endpoint for the free Open-Meteo forecast API.
        postcodes_io_url: Base endpoint for the free UK postcodes.io lookup API.
        http_timeout_seconds: Request timeout applied to external API calls.
        weather_cache_ttl_seconds: How long fetched weather data stays cached.
        default_map_center: Initial ``(latitude, longitude)`` covering Northern
            England and Scotland.
        default_map_zoom: Initial Leaflet zoom level.
        road_tortuosity_factor: Multiplier converting great-circle distance to
            approximate driving distance on UK rural/mountain roads.
        average_drive_speed_kmh: Conservative average driving speed used to
            estimate drive times to trailheads.
    """

    app_title: str = "Hill Tool — North England & Scotland"
    open_meteo_url: str = "https://api.open-meteo.com/v1/forecast"
    postcodes_io_url: str = "https://api.postcodes.io/postcodes"
    http_timeout_seconds: float = 12.0
    weather_cache_ttl_seconds: float = 900.0  # 15 minutes
    default_map_center: tuple[float, float] = (55.35, -3.55)
    default_map_zoom: int = 6
    road_tortuosity_factor: float = 1.32
    average_drive_speed_kmh: float = 60.0
