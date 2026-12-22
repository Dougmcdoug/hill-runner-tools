"""Unit tests for geospatial utilities, drive-time estimates, and postcode lookup."""

from __future__ import annotations

import httpx
import pytest

from hill_tool.core.geo import (
    UK_HUBS,
    cardinal_direction,
    estimate_drive_minutes,
    haversine_km,
    is_valid_uk_postcode,
    resolve_uk_postcode,
)
from hill_tool.core.models import Coordinates


def test_haversine_known_uk_distance() -> None:
    """Verify great-circle distance between Edinburgh and Glasgow (~67 km)."""
    dist = haversine_km(UK_HUBS["Edinburgh"], UK_HUBS["Glasgow"])
    assert 64.0 < dist < 70.0
    assert haversine_km(UK_HUBS["Kendal"], UK_HUBS["Kendal"]) == pytest.approx(0.0)


def test_estimate_drive_minutes_and_validation() -> None:
    """Check drive-time scaling and invalid speed guard."""
    mins = estimate_drive_minutes(UK_HUBS["Kendal"], UK_HUBS["Keswick"])
    # Straight-line ~39 km * 1.32 = ~52 km -> ~52 minutes at 60 km/h.
    assert 45 <= mins <= 60

    with pytest.raises(ValueError, match="average_speed_kmh"):
        estimate_drive_minutes(UK_HUBS["Kendal"], UK_HUBS["Keswick"], average_speed_kmh=0)


@pytest.mark.parametrize(
    ("degrees", "expected"),
    [
        (0.0, "N"),
        (360.0, "N"),
        (90.0, "E"),
        (180.0, "S"),
        (245.0, "WSW"),
        (-45.0, "NW"),
    ],
)
def test_cardinal_direction(degrees: float, expected: str) -> None:
    """Confirm 16-point compass conversion handles full circle and negative angles."""
    assert cardinal_direction(degrees) == expected


@pytest.mark.parametrize(
    ("postcode", "valid"),
    [
        ("LA9 4AB", True),
        ("eh13dg", True),
        ("IV1 1AA", True),
        ("NOT_A_CODE", False),
        ("12345", False),
        ("", False),
    ],
)
def test_is_valid_uk_postcode(postcode: str, valid: bool) -> None:
    """Validate UK postcode syntax regex."""
    assert is_valid_uk_postcode(postcode) is valid


async def test_resolve_uk_postcode_success_and_errors() -> None:
    """Verify async postcode resolution against a mocked postcodes.io response."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/LA94AB"):
            return httpx.Response(
                200,
                json={"status": 200, "result": {"latitude": 54.328, "longitude": -2.747}},
            )
        return httpx.Response(404, json={"status": 404, "error": "Postcode not found"})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        coords = await resolve_uk_postcode("la9 4ab", client=client)
        assert coords == Coordinates(lat=54.328, lon=-2.747)

        with pytest.raises(ValueError, match="not found"):
            await resolve_uk_postcode("EH1 1AA", client=client)

        with pytest.raises(ValueError, match="valid UK postcode"):
            await resolve_uk_postcode("INVALID", client=client)
