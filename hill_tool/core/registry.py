"""Plugin-style feature registry enabling clean multi-tool expansion.

Every tool in Hill Tool (e.g., Clag & Inversion Finder today; Bog-o-Meter,
Lee-Slope Wild Camp Finder, or Linear Transit Pacing Simulator tomorrow) is
described by a ``FeatureModule`` and registered in ``FeatureRegistry``. The
NiceGUI shell reads this registry to build navigation, home cards, and routes
automatically.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from hill_tool.config import AppConfig
    from hill_tool.core.cache import TTLCache
    from hill_tool.core.models import Hill
    from hill_tool.services.weather import WeatherService


@dataclass
class AppContext:
    """Shared dependency container passed to every registered feature page.

    Attributes:
        config: Global ``AppConfig`` settings.
        hills: Loaded catalog of UK hills.
        weather_service: Async weather forecast & scenario provider.
        cache: Shared general-purpose TTL cache for feature computations.
        extras: Optional dictionary for future feature-specific services
            (e.g., DEM loaders, river-gauge clients, or GPX repositories).
    """

    config: AppConfig
    hills: list[Hill]
    weather_service: WeatherService
    cache: TTLCache[str, Any]
    extras: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FeatureModule:
    """Metadata and entry point for a pluggable Hill Tool feature.

    Attributes:
        id: Unique machine-readable slug (e.g., ``"clag-inversion"``).
        name: Full human-readable feature name.
        short_name: Concise label used in the sidebar navigation.
        route: NiceGUI URL path starting with ``"/"`` (e.g., ``"/clag"``).
        icon: Material icon name rendered in navigation and dashboard cards.
        summary: One-sentence description shown on the home hub.
        category: Logical grouping (e.g., ``"Weather & Conditions"``).
        render: Callable invoked inside the NiceGUI page body to build the UI.
        badge: Optional short status tag (e.g., ``"Live"`` or ``"Beta"``).
    """

    id: str
    name: str
    short_name: str
    route: str
    icon: str
    summary: str
    category: str
    render: Callable[[AppContext], None]
    badge: str = ""

    def __post_init__(self) -> None:
        """Validate route formatting upon creation."""
        if not self.route.startswith("/"):
            raise ValueError(f"Feature route '{self.route}' must start with '/'.")


class FeatureRegistry:
    """Ordered registry of installed Hill Tool feature modules."""

    def __init__(self) -> None:
        """Initialise an empty feature registry."""
        self._by_id: dict[str, FeatureModule] = {}
        self._by_route: dict[str, FeatureModule] = {}

    def register(self, feature: FeatureModule) -> FeatureModule:
        """Register a new feature module.

        Args:
            feature: The ``FeatureModule`` instance to register.

        Returns:
            The registered ``FeatureModule`` for convenient chaining.

        Raises:
            ValueError: If another feature already uses the same ``id`` or
                ``route``.
        """
        if feature.id in self._by_id:
            raise ValueError(f"Feature id '{feature.id}' is already registered.")
        if feature.route in self._by_route:
            raise ValueError(f"Feature route '{feature.route}' is already registered.")

        self._by_id[feature.id] = feature
        self._by_route[feature.route] = feature
        return feature

    def get(self, feature_id: str) -> FeatureModule | None:
        """Look up a registered feature by its unique id.

        Args:
            feature_id: Feature slug identifier.

        Returns:
            The matching ``FeatureModule`` or ``None``.
        """
        return self._by_id.get(feature_id)

    def get_by_route(self, route: str) -> FeatureModule | None:
        """Look up a registered feature by its URL route.

        Args:
            route: Route string (e.g., ``"/clag"``).

        Returns:
            The matching ``FeatureModule`` or ``None``.
        """
        return self._by_route.get(route)

    def all(self) -> list[FeatureModule]:
        """Return all registered features in registration order.

        Returns:
            List of registered ``FeatureModule`` instances.
        """
        return list(self._by_id.values())
