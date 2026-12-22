"""Plotly chart builders for the Clag & Inversion Hill Finder.

Kept separate from NiceGUI layout code so figures can be constructed and
unit-tested deterministically without spinning up a browser.
"""

from __future__ import annotations

import plotly.graph_objects as go

from hill_tool.features.clag_inversion.analysis import HillClagAssessment


def build_vertical_profile_figure(assessment: HillClagAssessment) -> go.Figure:
    """Build an altitude-vs-temperature Plotly profile for a single hill.

    Plots the model grid temperature and upper-air pressure levels alongside
    horizontal markers for summit elevation, estimated LCL cloud base, and the
    0 °C freezing level so thermal inversions are immediately visible.

    Args:
        assessment: Computed ``HillClagAssessment`` for the selected hill.

    Returns:
        Configured ``plotly.graph_objects.Figure``.
    """
    snap = assessment.snapshot
    hill = assessment.hill

    # Assemble ascending (altitude, temperature) curve.
    altitudes = [snap.model_elevation_m]
    temps = [snap.temperature_2m_c]
    labels = [f"Model surface ({snap.model_elevation_m:.0f}m)"]

    for level in sorted(snap.pressure_levels, key=lambda s: s.altitude_m):
        if level.altitude_m > snap.model_elevation_m + 30.0:
            altitudes.append(level.altitude_m)
            temps.append(level.temperature_c)
            rh_text = (
                f", RH {level.relative_humidity_pct:.0f}%"
                if level.relative_humidity_pct is not None
                else ""
            )
            labels.append(f"{level.pressure_hpa} hPa ({level.altitude_m:.0f}m{rh_text})")

    # If no upper-air pressure levels were supplied, draw the estimated summit point.
    if len(altitudes) == 1:
        altitudes.append(float(hill.elevation_m))
        temps.append(assessment.summit_temp_c)
        labels.append(f"Estimated summit ({hill.elevation_m}m)")

    y_max = max(max(altitudes), float(hill.elevation_m), float(assessment.cloud_base_m)) + 180.0
    fig = go.Figure()

    # Shade estimated low-cloud layer when meaningful low cloud is forecast.
    if snap.cloud_cover_low_pct >= 30.0:
        cloud_top = (
            assessment.inversion.lid_altitude_m
            if assessment.inversion.lid_altitude_m is not None
            and assessment.inversion.lid_altitude_m > assessment.cloud_base_m + 40.0
            else min(y_max, assessment.cloud_base_m + 450.0)
        )
        fig.add_hrect(
            y0=assessment.cloud_base_m,
            y1=max(cloud_top, assessment.cloud_base_m + 80.0),
            fillcolor="rgba(148, 163, 184, 0.25)",
            line_width=0,
            annotation_text="Est. Cloud Layer",
            annotation_position="top left",
            annotation_font_size=10,
            annotation_font_color="#475569",
        )

    # Temperature profile line.
    fig.add_trace(
        go.Scatter(
            x=temps,
            y=altitudes,
            mode="lines+markers",
            name="Air Temp (°C)",
            text=labels,
            hovertemplate="%{text}<br>Temp: %{x:.1f} °C<extra></extra>",
            line={"color": "#0f766e", "width": 3},
            marker={"size": 8, "color": "#0f766e"},
        )
    )

    # Highlight the summit's exact altitude and interpolated temperature.
    fig.add_trace(
        go.Scatter(
            x=[assessment.summit_temp_c],
            y=[hill.elevation_m],
            mode="markers",
            name=f"{hill.name} ({hill.elevation_m}m)",
            hovertemplate=(
                f"<b>{hill.name}</b><br>Summit: {hill.elevation_m}m<br>"
                f"Est. Temp: {assessment.summit_temp_c:.1f} °C<extra></extra>"
            ),
            marker={
                "size": 13,
                "symbol": "triangle-up",
                "color": assessment.status.color_hex,
                "line": {"width": 2, "color": "#0f172a"},
            },
        )
    )

    # Horizontal reference line for Summit Elevation.
    fig.add_hline(
        y=hill.elevation_m,
        line_dash="solid",
        line_color=assessment.status.color_hex,
        line_width=1.5,
        annotation_text=f"Summit {hill.elevation_m}m",
        annotation_position="bottom right",
        annotation_font_size=10,
    )

    # Horizontal reference line for Estimated Cloud Base.
    fig.add_hline(
        y=assessment.cloud_base_m,
        line_dash="dot",
        line_color="#64748b",
        line_width=1.5,
        annotation_text=f"Cloud Base ~{assessment.cloud_base_m}m",
        annotation_position="top right",
        annotation_font_size=10,
    )

    # Optional 0 °C freezing level line if within the vertical window.
    if assessment.freezing_level_m is not None and 0 < assessment.freezing_level_m <= y_max:
        fig.add_hline(
            y=assessment.freezing_level_m,
            line_dash="dash",
            line_color="#0284c7",
            line_width=1.2,
            annotation_text=f"0°C Level ~{assessment.freezing_level_m}m",
            annotation_position="bottom left",
            annotation_font_size=10,
            annotation_font_color="#0284c7",
        )

    fig.update_layout(
        height=275,
        margin={"l": 48, "r": 18, "t": 18, "b": 40},
        xaxis_title="Temperature (°C)",
        yaxis_title="Altitude (m ASL)",
        yaxis={"range": [0, y_max]},
        showlegend=False,
        plot_bgcolor="white",
        paper_bgcolor="white",
    )
    fig.update_xaxes(showgrid=True, gridcolor="#e2e8f0", zeroline=True, zerolinecolor="#94a3b8")
    fig.update_yaxes(showgrid=True, gridcolor="#e2e8f0")
    return fig


def build_hourly_timeline_figure(
    assessments: list[HillClagAssessment],
    selected_index: int = 0,
) -> go.Figure:
    """Build a 24-48h cloud-base vs. summit-height timeline for one hill.

    Lets walkers spot the exact time window when cloud lifts above a summit
    or when an early-morning inversion peaks.

    Args:
        assessments: Chronological list of ``HillClagAssessment`` entries for
            a single hill across forecast hours.
        selected_index: Currently scrubbed forecast hour index to highlight.

    Returns:
        Configured ``plotly.graph_objects.Figure``.
    """
    fig = go.Figure()
    if not assessments:
        fig.update_layout(height=275, title="No forecast hours available")
        return fig

    hill = assessments[0].hill
    times = [a.snapshot.timestamp for a in assessments]
    cloud_bases = [a.cloud_base_m for a in assessments]
    marker_colors = [a.status.color_hex for a in assessments]
    hover_text = [
        (
            f"{a.snapshot.timestamp.strftime('%a %H:%M')}<br>"
            f"<b>{a.status.value}</b><br>"
            f"Cloud base: {a.cloud_base_m}m (Low cloud {a.snapshot.cloud_cover_low_pct:.0f}%)<br>"
            f"Inversion score: {a.inversion_score}% | Wind: {a.summit_wind_kmh:.0f} km/h"
        )
        for a in assessments
    ]

    fig.add_trace(
        go.Scatter(
            x=times,
            y=cloud_bases,
            mode="lines+markers",
            name="Est. Cloud Base (m)",
            text=hover_text,
            hovertemplate="%{text}<extra></extra>",
            line={"color": "#64748b", "width": 2},
            marker={"size": 7, "color": marker_colors, "line": {"width": 1, "color": "#ffffff"}},
        )
    )

    # Constant horizontal line marking the summit height.
    fig.add_hline(
        y=hill.elevation_m,
        line_dash="solid",
        line_color="#0f766e",
        line_width=2,
        annotation_text=f"{hill.name} ({hill.elevation_m}m)",
        annotation_position="top left",
        annotation_font_size=10,
        annotation_font_color="#0f766e",
    )

    # Vertical cursor line at the user's currently selected forecast hour.
    safe_idx = max(0, min(selected_index, len(times) - 1))
    fig.add_vline(
        x=times[safe_idx],
        line_dash="dash",
        line_color="#f59e0b",
        line_width=1.5,
    )

    y_top = max(max(cloud_bases), hill.elevation_m) + 220
    fig.update_layout(
        height=275,
        margin={"l": 48, "r": 18, "t": 18, "b": 40},
        xaxis_title="Forecast Time",
        yaxis_title="Altitude (m ASL)",
        yaxis={"range": [0, min(y_top, 2600)]},
        showlegend=False,
        plot_bgcolor="white",
        paper_bgcolor="white",
    )
    fig.update_xaxes(showgrid=True, gridcolor="#e2e8f0")
    fig.update_yaxes(showgrid=True, gridcolor="#e2e8f0")
    return fig
