"""Unit tests for the UK hills catalog, filtering, and DoBIH CSV importer."""

from __future__ import annotations

from pathlib import Path

from hill_tool.core.geo import UK_HUBS
from hill_tool.core.models import HillList, Region
from hill_tool.data.hills_catalog import filter_hills, load_default_hills, load_dobih_csv


def test_default_catalog_integrity() -> None:
    """Confirm bundled UK hills load cleanly with unique IDs and descending height."""
    hills = load_default_hills()
    assert len(hills) >= 50

    ids = [h.id for h in hills]
    assert len(ids) == len(set(ids))

    elevations = [h.elevation_m for h in hills]
    assert elevations == sorted(elevations, reverse=True)
    assert hills[0].name == "Ben Nevis"
    assert hills[0].elevation_m == 1345

    regions_present = {h.region for h in hills}
    assert Region.LAKE_DISTRICT in regions_present
    assert Region.CAIRNGORMS in regions_present
    assert Region.YORKSHIRE_DALES in regions_present


def test_filter_hills_combinations() -> None:
    """Verify filtering by region, bagging list, search query, and drive time."""
    hills = load_default_hills()

    lakes_wainwrights = filter_hills(
        hills,
        regions={Region.LAKE_DISTRICT},
        hill_lists={HillList.WAINWRIGHT},
        min_elevation_m=850,
    )
    assert len(lakes_wainwrights) >= 6
    assert all(h.region == Region.LAKE_DISTRICT for h in lakes_wainwrights)
    assert all(h.elevation_m >= 850 for h in lakes_wainwrights)

    # Filtering within 60 mins of Sheffield should find Peak District hills, not Ben Nevis.
    near_sheffield = filter_hills(
        hills,
        origin=UK_HUBS["Sheffield"],
        max_drive_minutes=60,
    )
    names = {h.name for h in near_sheffield}
    assert "Kinder Scout" in names
    assert "Ben Nevis" not in names

    # Case-insensitive search query.
    matched = filter_hills(hills, search_query="schiehallion")
    assert len(matched) == 1
    assert matched[0].id == "schiehallion"


def test_load_dobih_csv_import(tmp_path: Path) -> None:
    """Verify DoBIH CSV loader parses classifications, cutoffs, and duplicate slugs."""
    csv_content = (
        "Name,Latitude,Longitude,Metres,Drop,Grid ref,Area,M,C,G,D,W,Ma,H,N\n"
        "Ben Nevis,56.7969,-5.0036,1345,1345,NN166712,Lochaber,1,0,0,0,0,1,0,0\n"
        "Helvellyn,54.5270,-3.0165,950,712,NY342151,Lake District,0,0,0,0,1,1,1,1\n"
        "Helvellyn,54.5270,-3.0165,940,50,NY342150,Duplicate test,0,0,0,0,1,0,0,0\n"
        "Southern Hill,51.2000,-1.5000,400,100,SU123456,South,0,0,0,0,0,0,0,0\n"
        "Tiny Knoll,54.5000,-3.0000,180,20,NY300100,Lakes,0,0,0,0,0,0,0,0\n"
    )
    csv_file = tmp_path / "dobih_sample.csv"
    csv_file.write_text(csv_content, encoding="utf-8")

    imported = load_dobih_csv(csv_file, min_latitude=53.0, min_elevation_m=300)
    assert len(imported) == 3
    assert imported[0].name == "Ben Nevis"
    assert HillList.MUNRO in imported[0].lists
    assert HillList.WAINWRIGHT in imported[1].lists
    # Duplicate hill names receive disambiguated IDs.
    assert imported[1].id == "helvellyn"
    assert imported[2].id == "helvellyn-2"
