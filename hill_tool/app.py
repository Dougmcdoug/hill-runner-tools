"""Application factory that wires core services, feature registry, and NiceGUI routes."""

from __future__ import annotations

from nicegui import ui

from hill_tool.config import AppConfig
from hill_tool.core.cache import TTLCache
from hill_tool.core.registry import AppContext, FeatureModule, FeatureRegistry
from hill_tool.data.hills_catalog import load_default_hills
from hill_tool.features.clag_inversion import create_clag_inversion_feature
from hill_tool.services.weather import WeatherService
from hill_tool.ui.layout import render_app_shell, render_home_page


def build_default_registry() -> FeatureRegistry:
    """Instantiate the ``FeatureRegistry`` and register all bundled tools.

    To add a new tool in the future, create a package under
    ``hill_tool/features/<your_tool>/`` returning a ``FeatureModule`` and call
    ``registry.register(...)`` here.

    Returns:
        Populated ``FeatureRegistry``.
    """
    registry = FeatureRegistry()
    registry.register(create_clag_inversion_feature())
    return registry


def build_app_context(config: AppConfig | None = None) -> AppContext:
    """Construct the shared ``AppContext`` dependency container.

    Args:
        config: Optional custom ``AppConfig``; defaults to standard settings.

    Returns:
        Initialised ``AppContext`` holding hills, weather service, and cache.
    """
    cfg = config or AppConfig()
    hills = load_default_hills()
    weather_service = WeatherService(config=cfg)
    return AppContext(
        config=cfg,
        hills=hills,
        weather_service=weather_service,
        cache=TTLCache(ttl_seconds=cfg.weather_cache_ttl_seconds),
    )


def register_pages(
    context: AppContext | None = None,
    registry: FeatureRegistry | None = None,
) -> tuple[AppContext, FeatureRegistry]:
    """Register the toolbox home page and all feature pages with NiceGUI.

    Args:
        context: Optional pre-built ``AppContext`` (useful for test injection).
        registry: Optional pre-built ``FeatureRegistry``.

    Returns:
        Tuple of ``(context, registry)`` bound to the registered NiceGUI pages.
    """
    ctx = context or build_app_context()
    reg = registry or build_default_registry()

    @ui.page("/", title=ctx.config.app_title)
    def home_page() -> None:
        render_app_shell(
            ctx,
            reg,
            active_route="/",
            content_fn=lambda c: render_home_page(c, reg),
        )

    def _bind_feature_page(feat: FeatureModule) -> None:
        """Bind a single FeatureModule to its NiceGUI route without loop capture bugs."""

        @ui.page(feat.route, title=f"{feat.name} — Hill Tool")
        def _feature_page() -> None:
            render_app_shell(ctx, reg, active_route=feat.route, content_fn=feat.render)

    for feature in reg.all():
        _bind_feature_page(feature)

    return ctx, reg
