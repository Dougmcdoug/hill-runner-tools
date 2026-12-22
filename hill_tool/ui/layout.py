"""Shared NiceGUI application shell, sidebar navigation, and toolbox home page."""

from __future__ import annotations

from collections.abc import Callable

from nicegui import ui

from hill_tool.core.registry import AppContext, FeatureRegistry

# Planned future feature ideas displayed as roadmap placeholders in the UI.
_UPCOMING_TOOLS: tuple[tuple[str, str, str], ...] = (
    ("Bog-o-Meter & River Spate", "water_drop", "Rolling rainfall + peat & burn crossing risk"),
    ("Lee-Slope Camp Finder", "camping", "OS Terrain wind-shadow & flat pitch finder"),
    ("Clag Bailout Card", "explore", "Safe magnetic bearings off plateaus in whiteout"),
    ("Last-Bus Pacing Sim", "directions_bus", "Linear GPX runs vs. UK train & bus timetables"),
)


def apply_theme() -> None:
    """Apply consistent Highland-inspired Quasar palette and page styling."""
    ui.colors(
        primary="#0f766e",
        secondary="#0f172a",
        accent="#f59e0b",
        positive="#10b981",
        negative="#ef4444",
        warning="#f59e0b",
        info="#0284c7",
    )
    ui.add_head_html(
        """
        <style>
            body { background-color: #f8fafc; }
            .nicegui-content { padding: 0; }
        </style>
        """
    )


def render_app_shell(
    context: AppContext,
    registry: FeatureRegistry,
    active_route: str,
    content_fn: Callable[[AppContext], None],
) -> None:
    """Wrap a feature page in the unified Hill Tool header and navigation drawer.

    Navigation links are generated automatically from ``registry`` so adding a
    new tool requires zero changes to the shell layout.

    Args:
        context: Shared ``AppContext`` passed into ``content_fn``.
        registry: ``FeatureRegistry`` listing all active tools.
        active_route: Current page URL route (used to highlight active nav item).
        content_fn: Page-body renderer taking ``AppContext``.
    """
    apply_theme()

    # Collapsible left navigation drawer listing Home + all registered features.
    with (
        ui.left_drawer(value=True, bordered=True)
        .classes("bg-slate-900 text-slate-100 p-3")
        .props("width=255 breakpoint=1024") as drawer
    ):
        with ui.row().classes("items-center gap-2 px-2 py-2 mb-2"):
            ui.icon("terrain", size="28px").classes("text-teal-400")
            with ui.column().classes("gap-0"):
                ui.label("Hill Tool").classes("text-lg font-bold tracking-tight text-white")
                ui.label("North England & Scotland").classes("text-xs text-slate-400")

        ui.separator().classes("bg-slate-700 my-2")

        _nav_item("Toolbox Home", "/", "home", active_route == "/")

        ui.label("ACTIVE TOOLS").classes(
            "text-[11px] font-semibold tracking-wider text-slate-400 px-3 mt-4 mb-1"
        )
        for feature in registry.all():
            _nav_item(
                feature.short_name,
                feature.route,
                feature.icon,
                active_route == feature.route,
                badge=feature.badge,
            )

        ui.label("ROADMAP SLOTS").classes(
            "text-[11px] font-semibold tracking-wider text-slate-500 px-3 mt-6 mb-1"
        )
        for title, icon, tip in _UPCOMING_TOOLS:
            with ui.row().classes(
                "w-full items-center gap-2.5 px-3 py-1.5 rounded-lg text-slate-500 text-xs"
            ):
                ui.icon(icon, size="16px")
                ui.label(title).tooltip(tip)

        with ui.column().classes("mt-auto pt-6 px-2 text-[11px] text-slate-400 gap-0.5"):
            ui.label(f"Catalog: {len(context.hills)} summits loaded")
            ui.label("Weather: Open-Meteo (free)")

    # Top application bar.
    with ui.header(elevated=False).classes(
        "bg-white text-slate-800 border-b border-slate-200 px-4 py-2 items-center justify-between"
    ):
        with ui.row().classes("items-center gap-3"):
            ui.button(icon="menu", on_click=drawer.toggle).props("flat round dense color=dark")
            ui.label("Hill Tool").classes("text-base font-bold text-slate-800")
            active_feature = registry.get_by_route(active_route)
            if active_feature is not None:
                ui.label("/").classes("text-slate-300")
                ui.label(active_feature.name).classes("text-sm font-medium text-teal-700")

        with ui.row().classes("items-center gap-2"):
            ui.button(
                "All Tools",
                icon="apps",
                on_click=lambda: ui.navigate.to("/"),
            ).props("flat dense no-caps color=primary")

    # Main page workspace container.
    with ui.column().classes("w-full max-w-[1600px] mx-auto p-4 md:p-6 gap-4"):
        content_fn(context)


def _nav_item(
    label: str,
    route: str,
    icon: str,
    is_active: bool,
    badge: str = "",
) -> None:
    """Render a single clickable navigation button in the sidebar drawer."""
    bg_class = (
        "bg-teal-600 text-white font-semibold"
        if is_active
        else "text-slate-300 hover:bg-slate-800 hover:text-white"
    )
    with (
        ui.row()
        .classes(
            f"w-full items-center justify-between px-3 py-2 rounded-lg cursor-pointer "
            f"transition-colors {bg_class}"
        )
        .on("click", lambda r=route: ui.navigate.to(r))
    ):
        with ui.row().classes("items-center gap-2.5"):
            ui.icon(icon, size="18px")
            ui.label(label).classes("text-sm")
        if badge:
            ui.label(badge).classes(
                "text-[10px] font-bold uppercase px-1.5 py-0.5 rounded bg-amber-500 text-slate-950"
            )


def render_home_page(context: AppContext, registry: FeatureRegistry) -> None:
    """Render the toolbox landing page displaying all installed and planned tools.

    Args:
        context: Shared application context.
        registry: Feature registry providing active tool cards.
    """
    with ui.card().classes(
        "w-full p-6 bg-gradient-to-r from-slate-900 to-teal-900 text-white shadow-md"
    ):
        with ui.row().classes("items-center justify-between flex-wrap gap-4"):
            with ui.column().classes("gap-1 max-w-2xl"):
                ui.label("North England & Scotland Hill Toolkit").classes("text-2xl font-bold")
                ui.label(
                    "Modular planning tools tailored for British hill runners and walkers — "
                    "from cloud-inversion hunting to future terrain, bog, and pacing modules."
                ).classes("text-sm text-slate-200")
            with ui.row().classes("gap-3"):
                first_feature = registry.all()[0] if registry.all() else None
                if first_feature is not None:
                    ui.button(
                        f"Open {first_feature.short_name}",
                        icon=first_feature.icon,
                        on_click=lambda r=first_feature.route: ui.navigate.to(r),
                    ).props("unelevated color=amber text-color=dark no-caps")

    ui.label("Installed Tools").classes("text-lg font-bold text-slate-800 mt-2")
    with ui.row().classes("w-full gap-4 flex-wrap"):
        for feature in registry.all():
            with ui.card().classes(
                "w-full sm:w-[340px] p-5 border border-slate-200 hover:border-teal-500 "
                "transition-all shadow-sm bg-white"
            ):
                with ui.row().classes("w-full items-center justify-between"):
                    with ui.row().classes("items-center gap-2"):
                        ui.icon(feature.icon, size="26px").classes("text-teal-700")
                        ui.label(feature.name).classes("text-base font-bold text-slate-800")
                    if feature.badge:
                        ui.badge(feature.badge, color="amber").props("text-color=dark")
                ui.label(feature.category).classes(
                    "text-xs uppercase font-semibold text-teal-600 mt-1"
                )
                ui.label(feature.summary).classes("text-sm text-slate-600 mt-2 mb-4")
                ui.button(
                    "Launch Tool",
                    icon="arrow_forward",
                    on_click=lambda r=feature.route: ui.navigate.to(r),
                ).props("unelevated color=primary no-caps").classes("w-full")

    ui.label("Planned Expansion Modules").classes("text-lg font-bold text-slate-800 mt-4")
    with ui.row().classes("w-full gap-4 flex-wrap"):
        for title, icon, desc in _UPCOMING_TOOLS:
            with ui.card().classes(
                "w-full sm:w-[270px] p-4 border border-dashed border-slate-300 bg-slate-50/70"
            ):
                with ui.row().classes("items-center gap-2"):
                    ui.icon(icon, size="20px").classes("text-slate-400")
                    ui.label(title).classes("text-sm font-semibold text-slate-600")
                ui.label(desc).classes("text-xs text-slate-500 mt-1.5")
