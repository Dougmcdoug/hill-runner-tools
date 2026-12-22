"""Geospatial utilities, UK starting hubs, drive-time estimates, and postcode lookup."""

from __future__ import annotations

import math
import re

import httpx

from hill_tool.core.models import Coordinates

# Mean Earth radius in kilometres (WGS84 average).
_EARTH_RADIUS_KM = 6371.0088

# Loose UK postcode regex (accepts full postcodes like "LA9 4AB" or "EH1 3DG").
_UK_POSTCODE_RE = re.compile(r"^[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}$", re.IGNORECASE)

# Popular North England & Scotland jumping-off hubs for quick drive-time filtering.
UK_HUBS: dict[str, Coordinates] = {
    "Kendal": Coordinates(lat=54.3280, lon=-2.7476),
    "Keswick": Coordinates(lat=54.6013, lon=-3.1347),
    "Sheffield": Coordinates(lat=53.3811, lon=-1.4701),
    "Leeds": Coordinates(lat=53.8008, lon=-1.5491),
    "Manchester": Coordinates(lat=53.4808, lon=-2.2426),
    "Newcastle": Coordinates(lat=54.9783, lon=-1.6178),
    "Carlisle": Coordinates(lat=54.8925, lon=-2.9329),
    "Edinburgh": Coordinates(lat=55.9533, lon=-3.1883),
    "Glasgow": Coordinates(lat=55.8642, lon=-4.2518),
    "Stirling": Coordinates(lat=56.1165, lon=-3.9369),
    "Fort William": Coordinates(lat=56.8198, lon=-5.1052),
    "Aviemore": Coordinates(lat=57.1910, lon=-3.8280),
    "Inverness": Coordinates(lat=57.4778, lon=-4.2247),
    "Aberdeen": Coordinates(lat=57.1497, lon=-2.0943),
}

_COMPASS_POINTS = (
    "N",
    "NNE",
    "NE",
    "ENE",
    "E",
    "ESE",
    "SE",
    "SSE",
    "S",
    "SSW",
    "SW",
    "WSW",
    "W",
    "WNW",
    "NW",
    "NNW",
)


def haversine_km(origin: Coordinates, destination: Coordinates) -> float:
    """Compute great-circle distance between two coordinates using the Haversine formula.

    Args:
        origin: Starting WGS84 coordinates.
        destination: Target WGS84 coordinates.

    Returns:
        Distance in kilometres.
    """
    lat1, lon1 = math.radians(origin.lat), math.radians(origin.lon)
    lat2, lon2 = math.radians(destination.lat), math.radians(destination.lon)

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = math.sin(dlat / 2.0) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return _EARTH_RADIUS_KM * c


def estimate_drive_minutes(
    origin: Coordinates,
    destination: Coordinates,
    tortuosity_factor: float = 1.32,
    average_speed_kmh: float = 60.0,
) -> int:
    """Estimate realistic driving time to a UK hill trailhead.

    Applies a road tortuosity multiplier to straight-line distance to account
    for winding valley roads, loch detours, and mountain passes.

    Args:
        origin: Driver's starting coordinates.
        destination: Target hill coordinates.
        tortuosity_factor: Multiplier converting air distance to road distance.
        average_speed_kmh: Conservative average driving speed in km/h.

    Returns:
        Estimated driving duration rounded to the nearest whole minute.
    """
    if average_speed_kmh <= 0:
        raise ValueError("average_speed_kmh must be positive")
    road_km = haversine_km(origin, destination) * tortuosity_factor
    return round((road_km / average_speed_kmh) * 60.0)


def cardinal_direction(degrees: float) -> str:
    """Convert a meteorological bearing in degrees to a 16-point compass string.

    Args:
        degrees: Direction in degrees (any real value; normalised modulo 360).

    Returns:
        Compass abbreviation such as ``"N"``, ``"WSW"``, or ``"SE"``.
    """
    normalised = degrees % 360.0
    index = int((normalised + 11.25) // 22.5) % 16
    return _COMPASS_POINTS[index]


def is_valid_uk_postcode(postcode: str) -> bool:
    """Check whether a string matches standard UK postcode syntax.

    Args:
        postcode: Raw user input string.

    Returns:
        ``True`` if the string looks like a valid UK postcode, else ``False``.
    """
    return bool(_UK_POSTCODE_RE.match(postcode.strip()))


async def resolve_uk_postcode(
    postcode: str,
    base_url: str = "https://api.postcodes.io/postcodes",
    client: httpx.AsyncClient | None = None,
    timeout: float = 8.0,
) -> Coordinates:
    """Resolve a UK postcode into WGS84 coordinates via postcodes.io.

    Args:
        postcode: UK postcode string (spaces optional, case-insensitive).
        base_url: Base endpoint for the postcodes.io API.
        client: Optional pre-configured ``httpx.AsyncClient`` (useful in tests).
        timeout: Request timeout in seconds.

    Returns:
        Resolved ``Coordinates`` for the postcode centroid.

    Raises:
        ValueError: If the postcode format is invalid or not found by the API.
        httpx.HTTPError: If a network or server error prevents lookup.
    """
    cleaned = re.sub(r"\s+", "", postcode.strip().upper())
    if not is_valid_uk_postcode(postcode):
        raise ValueError(f"'{postcode}' does not look like a valid UK postcode.")

    url = f"{base_url.rstrip('/')}/{cleaned}"
    owns_client = client is None
    active_client = client or httpx.AsyncClient(timeout=timeout)
    try:
        response = await active_client.get(url)
        if response.status_code == 404:
            raise ValueError(f"Postcode '{postcode}' was not found.")
        response.raise_for_status()
        payload = response.json()
        result = payload.get("result")
        if not result or result.get("latitude") is None or result.get("longitude") is None:
            raise ValueError(f"Postcode '{postcode}' returned no coordinates.")
        return Coordinates(lat=float(result["latitude"]), lon=float(result["longitude"]))
    finally:
        if owns_client:
            await active_client.aclose()
