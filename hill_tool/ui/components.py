"""Reusable NiceGUI widgets for consistent visual styling across features."""

from __future__ import annotations

from nicegui import ui


def status_badge(label: str, color_hex: str, icon: str = "circle") -> ui.element:
    """Render a compact pill badge coloured with a hex accent.

    Args:
        label: Text shown inside the pill.
        color_hex: Background/border accent hex colour (e.g., ``"#f59e0b"``).
        icon: Material icon name placed beside the label.

    Returns:
        The outer ``ui.row`` element.
    """
    with (
        ui.row()
        .classes("items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold text-white")
        .style(f"background-color: {color_hex};") as badge
    ):
        ui.icon(icon, size="14px")
        ui.label(label)
    return badge


def kpi_card(
    title: str,
    value: str,
    subtitle: str,
    icon: str,
    accent_hex: str,
) -> tuple[ui.card, ui.label, ui.label]:
    """Render a clean KPI summary tile whose value and subtitle can be updated live.

    Args:
        title: Uppercase small header label.
        value: Primary bold metric string.
        subtitle: Secondary explanatory line beneath the value.
        icon: Material icon displayed in the corner.
        accent_hex: Left border and icon accent hex colour.

    Returns:
        Tuple of ``(card, value_label, subtitle_label)`` for reactive updates.
    """
    with (
        ui.card()
        .classes("p-3.5 shadow-sm border border-slate-200 bg-white flex-1 min-w-[155px]")
        .style(f"border-left: 4px solid {accent_hex};") as card
    ):
        with ui.row().classes("w-full items-center justify-between no-wrap"):
            ui.label(title).classes("text-xs font-semibold uppercase tracking-wide text-slate-500")
            ui.icon(icon, size="20px").style(f"color: {accent_hex};")
        value_label = ui.label(value).classes("text-2xl font-bold text-slate-800 mt-1")
        subtitle_label = ui.label(subtitle).classes("text-xs text-slate-500")
    return card, value_label, subtitle_label


def section_header(title: str, subtitle: str = "", icon: str = "terrain") -> None:
    """Render a standardized page or panel header.

    Args:
        title: Primary heading text.
        subtitle: Optional secondary description.
        icon: Material icon shown next to the title.
    """
    with ui.row().classes("items-center gap-3 w-full"):
        with (
            ui.element("div")
            .classes("p-2 rounded-lg bg-teal-50 text-teal-700 flex items-center justify-center")
        ):
            ui.icon(icon, size="24px")
        with ui.column().classes("gap-0"):
            ui.label(title).classes("text-xl font-bold text-slate-800 leading-tight")
            if subtitle:
                ui.label(subtitle).classes("text-sm text-slate-500")
