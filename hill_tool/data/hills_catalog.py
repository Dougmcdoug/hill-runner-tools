"""Hill catalog loading, filtering, and Database of British & Irish Hills (DoBIH) import."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

from hill_tool.core.geo import estimate_drive_minutes
from hill_tool.core.models import Coordinates, Hill, HillList, Region

_DEFAULT_CATALOG_PATH = Path(__file__).parent / "uk_hills.json"

# Mapping from DoBIH single-letter / short classification flags to HillList.
_DOBIH_LIST_FLAGS: dict[str, HillList] = {
    "M": HillList.MUNRO,
    "C": HillList.CORBETT,
    "G": HillList.GRAHAM,
    "D": HillList.DONALD,
    "W": HillList.WAINWRIGHT,
    "Ma": HillList.MARILYN,
    "H": HillList.HEWITT,
    "N": HillList.NUTTALL,
}


def load_default_hills(path: Path | None = None) -> list[Hill]:
    """Load the bundled curated North England & Scotland hills catalog.

    Args:
        path: Optional override path to a JSON catalog file. Defaults to the
            package's bundled ``uk_hills.json``.

    Returns:
        List of validated ``Hill`` objects sorted by descending elevation.
    """
    target = path or _DEFAULT_CATALOG_PATH
    raw_items = json.loads(target.read_text(encoding="utf-8"))
    hills = [Hill.model_validate(item) for item in raw_items]
    hills.sort(key=lambda h: h.elevation_m, reverse=True)
    return hills


def _slugify(name: str, fallback_id: str = "") -> str:
    """Create a URL-safe lowercase slug from a hill name."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or fallback_id or "hill"


def _infer_region_from_lat_lon(lat: float, lon: float) -> Region:
    """Assign an approximate North England / Scotland region from coordinates.

    Used when importing external DoBIH CSV files whose area codes do not map
    one-to-one with ``Region`` names.

    Args:
        lat: Latitude in decimal degrees.
        lon: Longitude in decimal degrees.

    Returns:
        Best-matching ``Region`` enum value.
    """
    if lat < 53.75:
        return Region.PEAK_DISTRICT
    if lat < 54.42 and lon > -2.55:
        return Region.YORKSHIRE_DALES
    if lat < 54.85 and lon <= -2.65:
        return Region.LAKE_DISTRICT
    if lat < 55.05:
        return Region.NORTH_PENNINES
    if lat < 55.65 and lon > -2.6:
        return Region.CHEVIOTS
    if lat < 55.9:
        return Region.SOUTHERN_UPLANDS
    if lon < -5.8 and lat >= 56.9:
        return Region.SKYE_AND_ISLANDS
    if lat >= 57.35:
        return Region.NORTHWEST_HIGHLANDS
    if lon > -3.95 and lat >= 56.8:
        return Region.CAIRNGORMS
    if lon < -4.5:
        return Region.WEST_HIGHLANDS
    return Region.CENTRAL_HIGHLANDS


def load_dobih_csv(
    csv_path: Path,
    min_latitude: float = 53.0,
    min_elevation_m: int = 300,
) -> list[Hill]:
    """Import hills from an official Database of British & Irish Hills (DoBIH) CSV.

    DoBIH (https://www.hills-database.co.uk/) publishes a free CSV containing
    over 20,000 UK hills. This loader filters to North England & Scotland by
    default so users can plug in the full dataset seamlessly.

    Args:
        csv_path: Path to the downloaded DoBIH CSV file.
        min_latitude: Southern latitude cutoff (default ``53.0`` includes Peak
            District northwards).
        min_elevation_m: Minimum summit altitude in metres to include.

    Returns:
        List of parsed ``Hill`` objects sorted by descending elevation.
    """
    hills: list[Hill] = []
    seen_ids: set[str] = set()

    with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for idx, row in enumerate(reader):
            try:
                lat = float(row.get("Latitude") or 0.0)
                lon = float(row.get("Longitude") or 0.0)
                elev = round(float(row.get("Metres") or 0.0))
                prom = round(float(row.get("Drop") or 0.0))
            except ValueError:
                continue

            if lat < min_latitude or elev < min_elevation_m:
                continue

            name = (row.get("Name") or "").strip()
            if not name:
                continue

            lists = [
                hill_list
                for col, hill_list in _DOBIH_LIST_FLAGS.items()
                if str(row.get(col, "")).strip() == "1"
            ]

            base_slug = _slugify(name, fallback_id=f"hill-{idx}")
            hill_id = base_slug
            suffix = 2
            while hill_id in seen_ids:
                hill_id = f"{base_slug}-{suffix}"
                suffix += 1
            seen_ids.add(hill_id)

            hills.append(
                Hill(
                    id=hill_id,
                    name=name,
                    region=_infer_region_from_lat_lon(lat, lon),
                    coords=Coordinates(lat=lat, lon=lon),
                    elevation_m=elev,
                    prominence_m=max(0, prom),
                    grid_ref=(row.get("Grid ref") or "").strip(),
                    lists=lists,
                    notes=(row.get("Area") or "").strip(),
                )
            )

    hills.sort(key=lambda h: h.elevation_m, reverse=True)
    return hills


def filter_hills(
    hills: list[Hill],
    regions: set[Region] | None = None,
    hill_lists: set[HillList] | None = None,
    min_elevation_m: int = 0,
    max_elevation_m: int = 2000,
    origin: Coordinates | None = None,
    max_drive_minutes: int | None = None,
    search_query: str = "",
) -> list[Hill]:
    """Filter a catalog of hills by region, list, altitude, drive time, and name.

    Args:
        hills: Full list of candidate ``Hill`` objects.
        regions: Optional set of allowed ``Region`` values. Empty/``None`` allows all.
        hill_lists: Optional set of ``HillList`` values; a hill matches if it
            belongs to *any* selected list. Empty/``None`` allows all.
        min_elevation_m: Inclusive minimum summit height in metres.
        max_elevation_m: Inclusive maximum summit height in metres.
        origin: Optional driver starting coordinates for drive-time filtering.
        max_drive_minutes: Optional maximum estimated drive time in minutes
            (only applied when ``origin`` is provided).
        search_query: Case-insensitive substring filter against hill name or region.

    Returns:
        Filtered list of ``Hill`` objects preserving input ordering.
    """
    query = search_query.strip().lower()
    result: list[Hill] = []

    for hill in hills:
        if regions and hill.region not in regions:
            continue
        if hill_lists and not any(item in hill_lists for item in hill.lists):
            continue
        if hill.elevation_m < min_elevation_m or hill.elevation_m > max_elevation_m:
            continue
        if query and query not in hill.name.lower() and query not in hill.region.value.lower():
            continue
        if origin is not None and max_drive_minutes is not None:
            if estimate_drive_minutes(origin, hill.coords) > max_drive_minutes:
                continue
        result.append(hill)

    return result
