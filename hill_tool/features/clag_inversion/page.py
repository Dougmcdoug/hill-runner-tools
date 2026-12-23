"""NiceGUI interactive page for the Clag & Inversion Hill Finder feature."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from nicegui import ui

logger = logging.getLogger(__name__)


def _find_current_hour_index(forecasts: dict[str, ForecastSeries]) -> int:
    """Find the snapshot index matching the current UK (Europe/London) hour.

    Open-Meteo's ``forecast_days`` arrays start at 00:00 local midnight rather
    than the current hour, so defaulting to index ``0`` would display midnight
    hours in the past.

    Args:
        forecasts: Loaded forecast dictionary keyed by ``hill.id``.

    Returns:
        Index of the snapshot closest to the current UK local hour (or ``0``).
    """
    sample_series = next(iter(forecasts.values()), None)
    if not sample_series or not sample_series.snapshots:
        return 0

    try:
        uk_now = datetime.now(ZoneInfo("Europe/London")).replace(
            tzinfo=None, minute=0, second=0, microsecond=0
        )
    except ZoneInfoNotFoundError:
        uk_now = datetime.now().replace(minute=0, second=0, microsecond=0)

    # Match exact current hour if present; otherwise pick nearest timestamp.
    for idx, snap in enumerate(sample_series.snapshots):
        if snap.timestamp == uk_now:
            return idx

    return min(
        range(len(sample_series.snapshots)),
        key=lambda i: abs((sample_series.snapshots[i].timestamp - uk_now).total_seconds()),
    )

from hill_tool.core.geo import UK_HUBS, haversine_km, resolve_uk_postcode
from hill_tool.core.models import Coordinates, ForecastSeries, Hill, HillList, Region
from hill_tool.core.registry import AppContext
from hill_tool.data.hills_catalog import filter_hills
from hill_tool.features.clag_inversion.analysis import (
    ClagStatus,
    HillClagAssessment,
    analyze_hill,
)
from hill_tool.features.clag_inversion.charts import (
    build_hourly_timeline_figure,
    build_vertical_profile_figure,
)
from hill_tool.services.weather import WeatherScenario
from hill_tool.ui.components import kpi_card, section_header, status_badge


@dataclass
class _ClagPageState:
    """Mutable per-client UI state for the Clag & Inversion Finder page."""

    scenario: WeatherScenario = WeatherScenario.LIVE
    hour_index: int = 0
    selected_regions: list[str] = field(default_factory=list)
    selected_lists: list[str] = field(default_factory=list)
    selected_statuses: list[str] = field(default_factory=list)
    search_query: str = ""
    min_elevation_m: int = 300
    origin_label: str = "Any location"
    origin_coords: Coordinates | None = None
    max_drive_minutes: int = 180
    forecasts: dict[str, ForecastSeries] = field(default_factory=dict)
    assessments: list[HillClagAssessment] = field(default_factory=list)
    selected_hill_id: str | None = None
    is_loading: bool = False


def render_clag_inversion_page(context: AppContext) -> None:
    """Render the interactive Clag & Inversion Hill Finder inside NiceGUI.

    Args:
        context: Shared ``AppContext`` providing hills, weather service, and config.
    """
    state = _ClagPageState()
    hills_by_id: dict[str, Hill] = {h.id: h for h in context.hills}
    # Track dynamic Leaflet hill layers so we can refresh markers cleanly.
    marker_layers: list[Any] = []

    section_header(
        title="Clag & Inversion Hill Finder",
        subtitle=(
            "Cross-references Open-Meteo cloud base & upper-air pressure levels against "
            "North England & Scotland summits to find clear views and cloud inversions."
        ),
        icon="wb_sunny",
    )

    # ── Top Controls & Filter Bar ────────────────────────────────────────────
    with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm gap-3"):
        # Row 1: Weather source, time scrubber, and refresh action.
        with ui.row().classes("w-full items-end gap-4 flex-wrap"):
            scenario_options = {s.value: s.value for s in WeatherScenario}
            scenario_select = (
                ui.select(
                    options=scenario_options,
                    value=state.scenario.value,
                    label="Weather Source / Scenario",
                )
                .classes("w-full sm:w-72")
                .props("outlined dense")
            )

            with ui.column().classes("flex-1 min-w-[240px] gap-0"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label("Forecast Time").classes("text-xs font-semibold text-slate-600")
                    time_badge = ui.label("Loading forecast...").classes(
                        "text-xs font-bold text-teal-700"
                    )
                hour_slider = (
                    ui.slider(min=0, max=47, value=0, step=1)
                    .classes("w-full")
                    .props("color=primary")
                )

            with ui.row().classes("gap-1.5 items-center"):
                btn_now = ui.button("Now").props("outline dense no-caps size=sm color=primary")
                btn_dawn = ui.button("Tomorrow 07:00").props(
                    "outline dense no-caps size=sm color=amber"
                )
                btn_noon = ui.button("Tomorrow 12:00").props(
                    "outline dense no-caps size=sm color=primary"
                )
                refresh_btn = ui.button("Refresh", icon="refresh").props(
                    "unelevated dense no-caps color=primary"
                )

        ui.separator().classes("my-1")

        # Row 2: Region, hill list, visibility status, elevation, and name search.
        with ui.row().classes("w-full items-end gap-3 flex-wrap"):
            region_select = (
                ui.select(
                    options=[r.value for r in Region],
                    multiple=True,
                    label="Regions",
                )
                .classes("w-full sm:w-56")
                .props("outlined dense use-chips clearable")
            )
            list_select = (
                ui.select(
                    options=[hl.value for hl in HillList],
                    multiple=True,
                    label="Hill Lists (Munro, Wainwright...)",
                )
                .classes("w-full sm:w-60")
                .props("outlined dense use-chips clearable")
            )
            status_select = (
                ui.select(
                    options=[s.value for s in ClagStatus],
                    multiple=True,
                    label="Visibility Status",
                )
                .classes("w-full sm:w-52")
                .props("outlined dense use-chips clearable")
            )
            search_input = (
                ui.input(label="Search hill name", placeholder="e.g. Helvellyn, Nevis...")
                .classes("w-full sm:w-48")
                .props("outlined dense clearable")
            )
            with ui.column().classes("w-full sm:w-40 gap-0"):
                min_elev_label = ui.label("Min Elevation: 300m").classes(
                    "text-xs font-semibold text-slate-600"
                )
                min_elev_slider = (
                    ui.slider(min=300, max=1200, value=300, step=50)
                    .classes("w-full")
                    .props("color=primary")
                )

        # Row 3: Starting hub / UK postcode + max drive time filter.
        with ui.row().classes("w-full items-end gap-3 flex-wrap"):
            hub_options = ["Any location", *UK_HUBS.keys()]
            hub_select = (
                ui.select(
                    options=hub_options,
                    value="Any location",
                    label="Start Hub (Drive Filter)",
                )
                .classes("w-full sm:w-48")
                .props("outlined dense")
            )
            postcode_input = (
                ui.input(label="Or UK Postcode", placeholder="e.g. LA9 4AB, EH1 3DG")
                .classes("w-full sm:w-44")
                .props("outlined dense")
            )
            postcode_btn = ui.button("Set Postcode", icon="my_location").props(
                "outline dense no-caps color=primary"
            )
            with ui.column().classes("w-full sm:w-52 gap-0"):
                drive_label = ui.label("Max Drive: 180 min (inactive)").classes(
                    "text-xs font-semibold text-slate-600"
                )
                drive_slider = (
                    ui.slider(min=30, max=300, value=180, step=15)
                    .classes("w-full")
                    .props("color=primary")
                )
            clear_filters_btn = ui.button("Reset Filters", icon="filter_alt_off").props(
                "flat dense no-caps color=grey-7"
            )

    # ── KPI Summary Row ──────────────────────────────────────────────────────
    with ui.row().classes("w-full gap-3 flex-wrap"):
        _, kpi_inv_val, kpi_inv_sub = kpi_card(
            "Potential Inversions",
            "0",
            "Summits above valley cloud",
            ClagStatus.INVERSION.icon_name,
            ClagStatus.INVERSION.color_hex,
        )
        _, kpi_clear_val, kpi_clear_sub = kpi_card(
            "Clear Summits",
            "0",
            "Clear skies or below cloud base",
            ClagStatus.CLEAR.icon_name,
            ClagStatus.CLEAR.color_hex,
        )
        _, kpi_broken_val, kpi_broken_sub = kpi_card(
            "Broken / Marginal",
            "0",
            "Summit near cloud base",
            ClagStatus.BROKEN.icon_name,
            ClagStatus.BROKEN.color_hex,
        )
        _, kpi_clag_val, kpi_clag_sub = kpi_card(
            "In the Clag",
            "0",
            "Map & compass territory",
            ClagStatus.CLAG.icon_name,
            ClagStatus.CLAG.color_hex,
        )

    # ── Main Split View: Interactive Map + Hill Inspector ────────────────────
    with ui.row().classes("w-full gap-4 items-stretch flex-wrap lg:flex-nowrap"):
        # Left column: Leaflet map card.
        with ui.card().classes(
            "w-full lg:w-7/12 p-3 bg-white border border-slate-200 shadow-sm gap-2"
        ):
            with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
                ui.label("Summit Visibility Map").classes("text-base font-bold text-slate-800")
                with ui.row().classes("gap-3 text-xs text-slate-600 flex-wrap"):
                    for st in ClagStatus:
                        with ui.row().classes("items-center gap-1"):
                            ui.element("span").classes("w-3 h-3 rounded-full inline-block").style(
                                f"background-color: {st.color_hex};"
                            )
                            ui.label(st.value)

            leaflet_map = ui.leaflet(
                center=context.config.default_map_center,
                zoom=context.config.default_map_zoom,
            ).classes("w-full h-[500px] rounded-lg overflow-hidden border border-slate-200")

            status_footer = ui.label("Loading summit forecasts...").classes(
                "text-xs text-slate-500"
            )

        # Right column: Selected hill atmospheric inspector & Plotly charts.
        with ui.card().classes(
            "w-full lg:w-5/12 p-4 bg-white border border-slate-200 shadow-sm gap-2"
        ):
            detail_container = ui.column().classes("w-full gap-3")

    # ── Bottom Ranked Table ──────────────────────────────────────────────────
    with ui.card().classes("w-full p-4 bg-white border border-slate-200 shadow-sm gap-2"):
        with ui.row().classes("w-full items-center justify-between flex-wrap"):
            ui.label("Ranked Summits (Click any row to inspect)").classes(
                "text-base font-bold text-slate-800"
            )
            table_count_label = ui.label("0 hills shown").classes("text-xs text-slate-500")

        table_columns = [
            {"name": "name", "label": "Summit", "field": "name", "sortable": True, "align": "left"},
            {
                "name": "region",
                "label": "Region",
                "field": "region",
                "sortable": True,
                "align": "left",
            },
            {
                "name": "elevation_m",
                "label": "Elev (m)",
                "field": "elevation_m",
                "sortable": True,
                "align": "right",
            },
            {
                "name": "status",
                "label": "Status",
                "field": "status",
                "sortable": True,
                "align": "left",
            },
            {
                "name": "cloud_base_m",
                "label": "Cloud Base",
                "field": "cloud_base_m",
                "sortable": True,
                "align": "right",
            },
            {
                "name": "cloud_margin_m",
                "label": "Margin (m)",
                "field": "cloud_margin_m",
                "sortable": True,
                "align": "right",
            },
            {
                "name": "inversion_score",
                "label": "Inversion %",
                "field": "inversion_score",
                "sortable": True,
                "align": "right",
            },
            {
                "name": "summit_wind_kmh",
                "label": "Wind (km/h)",
                "field": "summit_wind_kmh",
                "sortable": True,
                "align": "right",
            },
            {
                "name": "drive_minutes",
                "label": "Drive (min)",
                "field": "drive_minutes",
                "sortable": True,
                "align": "right",
            },
            {
                "name": "view_score",
                "label": "Go Score",
                "field": "view_score",
                "sortable": True,
                "align": "right",
            },
        ]

        hills_table = (
            ui.table(
                columns=table_columns,
                rows=[],
                row_key="id",
                pagination={"rowsPerPage": 12, "sortBy": "view_score", "descending": True},
            )
            .classes("w-full")
            .props("flat bordered dense")
        )

    # ── Reactive Rendering Helpers ───────────────────────────────────────────

    def _get_selected_assessment() -> HillClagAssessment | None:
        """Return the currently inspected hill assessment, falling back to top ranked."""
        if not state.assessments:
            return None
        if state.selected_hill_id:
            for item in state.assessments:
                if item.hill.id == state.selected_hill_id:
                    return item
        return state.assessments[0]

    def _render_detail_panel() -> None:
        """Rebuild the right-hand hill inspector and Plotly charts."""
        detail_container.clear()
        assessment = _get_selected_assessment()

        with detail_container:
            if assessment is None:
                with ui.column().classes("w-full py-12 items-center text-center gap-2"):
                    ui.icon("landscape", size="42px").classes("text-slate-300")
                    ui.label("No hills match your current filters").classes(
                        "text-base font-semibold text-slate-600"
                    )
                    ui.label("Try broadening the region, drive time, or elevation sliders.").classes(
                        "text-xs text-slate-400"
                    )
                return

            hill = assessment.hill
            snap = assessment.snapshot

            with ui.row().classes("w-full items-start justify-between gap-2"):
                with ui.column().classes("gap-0.5"):
                    ui.label(hill.name).classes("text-xl font-bold text-slate-800 leading-tight")
                    meta_parts = [hill.region.value, f"{hill.elevation_m}m"]
                    if hill.grid_ref:
                        meta_parts.append(f"OS {hill.grid_ref}")
                    if assessment.drive_minutes is not None:
                        meta_parts.append(f"~{assessment.drive_minutes} min drive")
                    ui.label(" • ".join(meta_parts)).classes("text-xs text-slate-500")
                status_badge(
                    assessment.status.value,
                    assessment.status.color_hex,
                    assessment.status.icon_name,
                )

            if hill.lists:
                with ui.row().classes("gap-1 flex-wrap"):
                    for hl in hill.lists:
                        ui.label(hl.value).classes(
                            "text-[11px] px-2 py-0.5 rounded bg-slate-100 text-slate-700"
                        )

            # Plain-English weather verdict callout.
            with (
                ui.element("div")
                .classes("w-full p-3 rounded-lg bg-slate-50 border text-xs text-slate-700")
                .style(f"border-left: 4px solid {assessment.status.color_hex};")
            ):
                ui.label(assessment.explanation)

            # Compact 6-metric summit dashboard.
            with ui.grid(columns=3).classes("w-full gap-2"):
                _mini_stat("Cloud Base", f"~{assessment.cloud_base_m}m", f"Margin {assessment.cloud_margin_m:+d}m")
                _mini_stat(
                    "Inversion Score",
                    f"{assessment.inversion_score}%",
                    f"{snap.pressure_msl_hpa:.0f} hPa",
                )
                _mini_stat(
                    "Summit Temp",
                    f"{assessment.summit_temp_c:.1f}°C",
                    f"Feels {assessment.summit_wind_chill_c:.1f}°C",
                )
                _mini_stat(
                    "Summit Wind",
                    f"{assessment.summit_wind_kmh:.0f} km/h",
                    assessment.summit_wind_dir,
                )
                precip_sub = (
                    f"Snow {snap.snowfall_cm:.1f} cm/h"
                    if snap.snowfall_cm >= 0.1
                    else (
                        f"Rain {snap.precipitation_mm:.1f} mm/h"
                        if snap.precipitation_mm >= 0.1
                        else f"Low cloud {snap.cloud_cover_low_pct:.0f}%"
                    )
                )
                _mini_stat(
                    "Freezing Level",
                    f"~{assessment.freezing_level_m}m" if assessment.freezing_level_m else "N/A",
                    precip_sub,
                )
                go_sub = assessment.weather_label or assessment.wind_advisory
                _mini_stat("Go Score", f"{assessment.view_score}/100", go_sub)

            # Tabs for Vertical Atmospheric Profile vs. 48h Cloud-Base Timeline.
            with ui.tabs().classes("w-full text-xs") as tabs:
                tab_profile = ui.tab("Vertical Profile", icon="show_chart")
                tab_timeline = ui.tab("48h Cloud Timeline", icon="schedule")

            with ui.tab_panels(tabs, value=tab_profile).classes("w-full p-0"):
                with ui.tab_panel(tab_profile).classes("p-0"):
                    ui.plotly(build_vertical_profile_figure(assessment)).classes("w-full")

                with ui.tab_panel(tab_timeline).classes("p-0"):
                    series = state.forecasts.get(hill.id)
                    hourly_assessments = (
                        [
                            analyze_hill(hill, s, origin=state.origin_coords)
                            for s in series.snapshots
                        ]
                        if series
                        else [assessment]
                    )
                    ui.plotly(
                        build_hourly_timeline_figure(
                            hourly_assessments, selected_index=state.hour_index
                        )
                    ).classes("w-full")

            if hill.notes:
                ui.label(f"Local note: {hill.notes}").classes("text-xs italic text-slate-500")

    def _update_map_markers() -> None:
        """Redraw colour-coded Leaflet circle markers for all visible hills."""
        for layer in marker_layers:
            try:
                leaflet_map.remove_layer(layer)
            except Exception:
                pass
        marker_layers.clear()

        # Draw origin pin when a starting hub or postcode is active.
        if state.origin_coords is not None:
            origin_layer = leaflet_map.generic_layer(
                name="circleMarker",
                args=[
                    [state.origin_coords.lat, state.origin_coords.lon],
                    {
                        "radius": 8,
                        "color": "#0f172a",
                        "weight": 2,
                        "fillColor": "#0ea5e9",
                        "fillOpacity": 0.9,
                    },
                ],
            )
            leaflet_map.run_layer_method(
                origin_layer.id,
                "bindTooltip",
                f"<b>Start: {state.origin_label}</b>",
            )
            marker_layers.append(origin_layer)

        # Draw each evaluated hill coloured by its ClagStatus.
        for item in state.assessments:
            is_selected = item.hill.id == state.selected_hill_id
            radius = 10 if is_selected else (8 if item.status == ClagStatus.INVERSION else 7)
            border_color = "#0f172a" if is_selected else "#ffffff"
            border_weight = 3 if is_selected else 1.5

            layer = leaflet_map.generic_layer(
                name="circleMarker",
                args=[
                    [item.hill.coords.lat, item.hill.coords.lon],
                    {
                        "radius": radius,
                        "color": border_color,
                        "weight": border_weight,
                        "fillColor": item.status.color_hex,
                        "fillOpacity": 0.92,
                    },
                ],
            )
            drive_txt = f" | ~{item.drive_minutes}m drive" if item.drive_minutes is not None else ""
            tooltip_html = (
                f"<b>{item.hill.name}</b> ({item.hill.elevation_m}m)<br>"
                f"{item.status.value} • Cloud base ~{item.cloud_base_m}m<br>"
                f"Inversion: {item.inversion_score}% | Wind: {item.summit_wind_kmh:.0f} km/h{drive_txt}"
            )
            leaflet_map.run_layer_method(layer.id, "bindTooltip", tooltip_html)
            marker_layers.append(layer)

    def _on_map_click(e: Any) -> None:
        """Select the closest visible hill when the user clicks near a marker."""
        latlng = (e.args or {}).get("latlng")
        if not latlng or not state.assessments:
            return
        click_coords = Coordinates(lat=float(latlng["lat"]), lon=float(latlng["lng"]))
        # Scale hit radius gently by current zoom level so clicks feel natural.
        zoom = int(leaflet_map.zoom or 6)
        max_km = max(3.0, 45.0 / (2 ** max(0, zoom - 6)))
        nearest = min(
            state.assessments,
            key=lambda a: haversine_km(click_coords, a.hill.coords),
        )
        if haversine_km(click_coords, nearest.hill.coords) <= max_km:
            _select_hill(nearest.hill.id)

    def _select_hill(hill_id: str) -> None:
        """Select a hill for inspection and highlight it on the map."""
        state.selected_hill_id = hill_id
        hill = hills_by_id.get(hill_id)
        if hill is not None:
            leaflet_map.set_center((hill.coords.lat, hill.coords.lon))
        _update_map_markers()
        _render_detail_panel()

    def _recompute_view() -> None:
        """Re-apply filters and re-score hills for the active forecast hour."""
        region_set = {Region(r) for r in state.selected_regions} if state.selected_regions else None
        list_set = {HillList(v) for v in state.selected_lists} if state.selected_lists else None
        status_set = (
            {ClagStatus(s) for s in state.selected_statuses} if state.selected_statuses else None
        )

        filtered_hills = filter_hills(
            context.hills,
            regions=region_set,
            hill_lists=list_set,
            min_elevation_m=state.min_elevation_m,
            origin=state.origin_coords,
            max_drive_minutes=state.max_drive_minutes if state.origin_coords else None,
            search_query=state.search_query,
        )

        assessments: list[HillClagAssessment] = []
        active_timestamp = None
        max_hours = 0

        for hill in filtered_hills:
            series = state.forecasts.get(hill.id)
            if not series or not series.snapshots:
                continue
            max_hours = max(max_hours, len(series.snapshots) - 1)
            idx = min(state.hour_index, len(series.snapshots) - 1)
            snap = series.snapshots[idx]
            active_timestamp = active_timestamp or snap.timestamp
            result = analyze_hill(hill, snap, origin=state.origin_coords)
            if status_set and result.status not in status_set:
                continue
            assessments.append(result)

        # Rank best opportunities first: highest Go Score, breaking ties by Inversion Score.
        assessments.sort(key=lambda a: (a.view_score, a.inversion_score), reverse=True)
        state.assessments = assessments

        if max_hours > 0 and hour_slider._props.get("max") != max_hours:
            hour_slider.props(f"max={max_hours}")

        if active_timestamp is not None:
            time_badge.set_text(active_timestamp.strftime("%a %d %b • %H:%M"))
        else:
            time_badge.set_text("No data")

        # Keep selection valid if filters hid the previously selected hill.
        if state.selected_hill_id not in {a.hill.id for a in assessments}:
            state.selected_hill_id = assessments[0].hill.id if assessments else None

        # Update KPI summary counts.
        counts = {s: 0 for s in ClagStatus}
        for item in assessments:
            counts[item.status] += 1

        kpi_inv_val.set_text(str(counts[ClagStatus.INVERSION]))
        kpi_clear_val.set_text(str(counts[ClagStatus.CLEAR]))
        kpi_broken_val.set_text(str(counts[ClagStatus.BROKEN]))
        kpi_clag_val.set_text(str(counts[ClagStatus.CLAG]))

        best_inv = next((a.hill.name for a in assessments if a.status == ClagStatus.INVERSION), "None currently")
        best_clear = next((a.hill.name for a in assessments if a.status == ClagStatus.CLEAR), "None currently")
        kpi_inv_sub.set_text(f"Top pick: {best_inv}")
        kpi_clear_sub.set_text(f"Top pick: {best_clear}")
        kpi_broken_sub.set_text(f"{counts[ClagStatus.BROKEN]} summits on the cloud margin")
        kpi_clag_sub.set_text(f"{counts[ClagStatus.CLAG]} summits shrouded in fog")

        # Refresh ranked table rows.
        hills_table.rows = [
            {
                "id": a.hill.id,
                "name": a.hill.name,
                "region": a.hill.region.value,
                "elevation_m": a.hill.elevation_m,
                "status": a.status.value,
                "cloud_base_m": a.cloud_base_m,
                "cloud_margin_m": a.cloud_margin_m,
                "inversion_score": a.inversion_score,
                "summit_wind_kmh": round(a.summit_wind_kmh),
                "drive_minutes": a.drive_minutes if a.drive_minutes is not None else "—",
                "view_score": a.view_score,
            }
            for a in assessments
        ]
        hills_table.update()
        table_count_label.set_text(f"{len(assessments)} of {len(context.hills)} summits shown")
        status_footer.set_text(
            f"Showing {len(assessments)} summits • Source: {state.scenario.value}"
        )

        _update_map_markers()
        _render_detail_panel()

    async def _load_forecasts(force_clear_cache: bool = False) -> None:
        """Fetch live Open-Meteo or simulated weather data asynchronously."""
        if state.is_loading:
            return
        state.is_loading = True
        refresh_btn.props("loading")
        status_footer.set_text(f"Fetching {state.scenario.value}...")

        try:
            if force_clear_cache:
                context.weather_service.cache.clear()
            state.forecasts = await context.weather_service.get_forecasts(
                context.hills,
                scenario=state.scenario,
                forecast_days=2,
            )
            # Snap slider to the current UK local hour rather than 00:00 midnight.
            now_idx = _find_current_hour_index(state.forecasts)
            state.hour_index = now_idx
            hour_slider.value = now_idx
            _recompute_view()
        except Exception as exc:
            # Graceful fallback so offline/rate-limited users still get a working view.
            logger.warning("Live Open-Meteo fetch failed: %s", exc)
            ui.notify(
                f"Live Open-Meteo fetch failed: {exc}. Switched to Classic Inversion demo.",
                type="warning",
                timeout=8000,
            )
            state.scenario = WeatherScenario.CLASSIC_INVERSION
            scenario_select.value = state.scenario.value
            state.forecasts = await context.weather_service.get_forecasts(
                context.hills,
                scenario=state.scenario,
                forecast_days=2,
            )
            now_idx = _find_current_hour_index(state.forecasts)
            state.hour_index = now_idx
            hour_slider.value = now_idx
            _recompute_view()
        finally:
            state.is_loading = False
            refresh_btn.props(remove="loading")

    def _jump_to_target_hour(tomorrow_hour: int | None) -> None:
        """Move the forecast slider to 'Now' (current UK hour) or a clock hour tomorrow."""
        if tomorrow_hour is None:
            now_idx = _find_current_hour_index(state.forecasts)
            state.hour_index = now_idx
            hour_slider.value = now_idx
            _recompute_view()
            return

        sample_series = next(iter(state.forecasts.values()), None)
        if not sample_series or not sample_series.snapshots:
            return
        first_day = sample_series.snapshots[0].timestamp.date()
        for idx, snap in enumerate(sample_series.snapshots):
            if snap.timestamp.date() > first_day and snap.timestamp.hour == tomorrow_hour:
                state.hour_index = idx
                hour_slider.value = idx
                _recompute_view()
                return

    async def _on_postcode_lookup() -> None:
        """Resolve a user-entered UK postcode and activate drive-time filtering."""
        raw = (postcode_input.value or "").strip()
        if not raw:
            ui.notify("Enter a UK postcode first (e.g. LA9 4AB).", type="info")
            return
        postcode_btn.props("loading")
        try:
            coords = await resolve_uk_postcode(
                raw,
                base_url=context.config.postcodes_io_url,
                timeout=context.config.http_timeout_seconds,
            )
            state.origin_coords = coords
            state.origin_label = raw.upper()
            hub_select.value = "Any location"
            drive_label.set_text(f"Max Drive: {state.max_drive_minutes} min from {state.origin_label}")
            leaflet_map.set_center((coords.lat, coords.lon))
            leaflet_map.set_zoom(8)
            ui.notify(f"Origin set to {raw.upper()}", type="positive")
            _recompute_view()
        except Exception as exc:
            ui.notify(f"Postcode lookup failed: {exc}", type="negative")
        finally:
            postcode_btn.props(remove="loading")

    def _reset_filters() -> None:
        """Clear all user filters and return to the full UK overview."""
        state.selected_regions = []
        state.selected_lists = []
        state.selected_statuses = []
        state.search_query = ""
        state.min_elevation_m = 300
        state.origin_label = "Any location"
        state.origin_coords = None
        state.max_drive_minutes = 180

        region_select.value = []
        list_select.value = []
        status_select.value = []
        search_input.value = ""
        min_elev_slider.value = 300
        min_elev_label.set_text("Min Elevation: 300m")
        hub_select.value = "Any location"
        postcode_input.value = ""
        drive_slider.value = 180
        drive_label.set_text("Max Drive: 180 min (inactive)")
        leaflet_map.set_center(context.config.default_map_center)
        leaflet_map.set_zoom(context.config.default_map_zoom)
        _recompute_view()

    # ── Wire UI Events ───────────────────────────────────────────────────────

    async def _on_scenario_change(e: Any) -> None:
        state.scenario = WeatherScenario(e.value)
        await _load_forecasts(force_clear_cache=False)

    scenario_select.on_value_change(_on_scenario_change)
    refresh_btn.on_click(lambda: _load_forecasts(force_clear_cache=True))

    def _on_hour_change(e: Any) -> None:
        state.hour_index = int(e.value)
        _recompute_view()

    hour_slider.on_value_change(_on_hour_change)
    btn_now.on_click(lambda: _jump_to_target_hour(None))
    btn_dawn.on_click(lambda: _jump_to_target_hour(7))
    btn_noon.on_click(lambda: _jump_to_target_hour(12))

    region_select.on_value_change(
        lambda e: (setattr(state, "selected_regions", list(e.value or [])), _recompute_view())
    )
    list_select.on_value_change(
        lambda e: (setattr(state, "selected_lists", list(e.value or [])), _recompute_view())
    )
    status_select.on_value_change(
        lambda e: (setattr(state, "selected_statuses", list(e.value or [])), _recompute_view())
    )
    search_input.on_value_change(
        lambda e: (setattr(state, "search_query", e.value or ""), _recompute_view())
    )

    def _on_min_elev(e: Any) -> None:
        state.min_elevation_m = int(e.value)
        min_elev_label.set_text(f"Min Elevation: {state.min_elevation_m}m")
        _recompute_view()

    min_elev_slider.on_value_change(_on_min_elev)

    def _on_hub_change(e: Any) -> None:
        hub_name = e.value or "Any location"
        if hub_name in UK_HUBS:
            state.origin_label = hub_name
            state.origin_coords = UK_HUBS[hub_name]
            drive_label.set_text(f"Max Drive: {state.max_drive_minutes} min from {hub_name}")
            leaflet_map.set_center((state.origin_coords.lat, state.origin_coords.lon))
            leaflet_map.set_zoom(8)
        else:
            state.origin_label = "Any location"
            state.origin_coords = None
            drive_label.set_text(f"Max Drive: {state.max_drive_minutes} min (inactive)")
        _recompute_view()

    hub_select.on_value_change(_on_hub_change)
    postcode_btn.on_click(_on_postcode_lookup)

    def _on_drive_change(e: Any) -> None:
        state.max_drive_minutes = int(e.value)
        suffix = f"from {state.origin_label}" if state.origin_coords else "(inactive)"
        drive_label.set_text(f"Max Drive: {state.max_drive_minutes} min {suffix}")
        if state.origin_coords is not None:
            _recompute_view()

    drive_slider.on_value_change(_on_drive_change)
    clear_filters_btn.on_click(_reset_filters)

    hills_table.on("rowClick", lambda e: _select_hill(e.args[1]["id"]))
    leaflet_map.on("map-click", _on_map_click)
    leaflet_map.on("init", lambda _: _update_map_markers())

    # Trigger initial async forecast fetch immediately after first paint.
    ui.timer(0.1, lambda: _load_forecasts(force_clear_cache=False), once=True)


def _mini_stat(label: str, value: str, sub: str) -> None:
    """Render a compact stat cell inside the hill inspector grid."""
    with ui.column().classes("p-2 rounded-lg bg-slate-50 border border-slate-100 gap-0"):
        ui.label(label).classes("text-[10px] uppercase font-semibold text-slate-500")
        ui.label(value).classes("text-sm font-bold text-slate-800")
        ui.label(sub).classes("text-[10px] text-slate-500 truncate w-full")
