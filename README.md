# Hill Tool — North England & Scotland

An extensible Python + [NiceGUI](https://nicegui.io/) web toolkit designed for hill runners and walkers in North England (Lake District, Yorkshire Dales, Peak District, North Pennines, Cheviots) and Scotland (Highlands, Cairngorms, Southern Uplands, Skye & Islands).

## Current Feature: Clag & Inversion Hill Finder (`/clag`)

Cross-references live [Open-Meteo](https://open-meteo.com/) surface and pressure-level (`950 / 925 / 850 hPa`) forecasts against UK summit elevations to answer the classic UK mountain question: *"Where will I actually get a view today—or even stand above a cloud inversion?"*

* **Cloud Base Estimation (LCL):** Uses Espy's Lifting Condensation Level formula anchored to the weather model's terrain elevation.
* **Upper-Air Thermal Inversion Detection:** Inspects temperature and humidity across 950/925/850 hPa pressure levels alongside sea-level pressure and wind speed to score true summit-above-cloud inversions (`0–100%`).
* **Interactive Leaflet Map:** Colour-codes hills as **Potential Inversion** (gold), **Clear Summit** (green), **Broken / Marginal** (blue), or **In the Clag** (slate).
* **48-Hour Scrubber & Inspector:** Scrub hour-by-hour with zero extra API calls, inspect summit wind chill & freezing level, and view Plotly **Vertical Atmospheric Profiles** and **48h Cloud-Base Timelines**.
* **UK Hub & Postcode Drive-Time Filter:** Filter by driving time from major Northern/Scottish hubs or any UK postcode (via free `postcodes.io`).
* **Offline Demo Scenarios:** Switch between live Open-Meteo forecasts and realistic UK presets (*Classic Anticyclonic Inversion*, *Atlantic Clag & Gales*, *Crisp High-Pressure Clear*, *Showery Broken Cloud*).
* **DoBIH CSV Support:** Ships with 58 iconic North England & Scotland summits and includes `load_dobih_csv()` for loading the full [Database of British & Irish Hills](https://www.hills-database.co.uk/).

## Quick Start

Requires Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```powershell
# 1. Create a virtual environment
uv venv

# 2. Activate the virtual environment
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 3. Install dependencies from requirements.txt
uv pip install -r requirements.txt
# (Or install as an editable package with dev tools from pyproject.toml:)
# uv pip install -e ".[dev]"

# 4. Launch the NiceGUI web app (http://127.0.0.1:8080)
python main.py

# 5. Run the test suite
pytest
```

## Architecture & Adding New Features

Hill Tool uses a plugin-style `FeatureRegistry` so new tools (e.g., *Bog-o-Meter*, *Lee-Slope Wild Camp Finder*, *Clag Bailout Card*, or *Last-Bus Pacing Simulator*) drop in cleanly without touching existing tools or the navigation shell:

```text
hill_tool/
├── config.py                  # AppConfig defaults & API endpoints
├── app.py                     # Dependency wiring & NiceGUI route registration
├── core/                      # Shared Pydantic models, geo helpers, TTL cache, FeatureRegistry
├── data/                      # Curated UK hills JSON + DoBIH CSV importer
├── services/                  # Batched async Open-Meteo weather client & demo scenarios
├── ui/                        # Unified NiceGUI shell, sidebar drawer, reusable widgets
└── features/
    └── clag_inversion/        # Self-contained feature module (analysis, charts, page)
```

### How to Add a New Feature

1. Create a new package `hill_tool/features/<your_feature>/` with:
   * Pure domain logic module(s) (easily unit-tested without UI).
   * A NiceGUI page renderer `def render_<feature>(context: AppContext) -> None`.
   * A factory function returning a `FeatureModule`:
     ```python
     from hill_tool.core.registry import FeatureModule

     def create_bog_meter_feature() -> FeatureModule:
         return FeatureModule(
             id="bog-meter",
             name="Bog-o-Meter & River Spate",
             short_name="Bog-o-Meter",
             route="/bog",
             icon="water_drop",
             summary="Check rolling rainfall, peatland bog risk, and river gauges.",
             category="Terrain & Conditions",
             render=render_bog_meter_page,
         )
     ```
2. Register it in `hill_tool/app.py` inside `build_default_registry()`:
   ```python
   registry.register(create_bog_meter_feature())
   ```
   The navigation drawer, home hub card, and NiceGUI route are generated automatically.
