"""Unit tests for the plugin FeatureRegistry and default app registration."""

from __future__ import annotations

import pytest

from hill_tool.app import build_default_registry
from hill_tool.core.registry import AppContext, FeatureModule, FeatureRegistry


def _noop_render(context: AppContext) -> None:
    """Placeholder renderer for registry unit tests."""
    _ = context


def test_registry_register_and_lookup() -> None:
    """Verify features can be registered and looked up by id and route."""
    registry = FeatureRegistry()
    mod = FeatureModule(
        id="bog-meter",
        name="Bog-o-Meter",
        short_name="Bog-o-Meter",
        route="/bog",
        icon="water_drop",
        summary="Peat wetness estimator.",
        category="Terrain",
        render=_noop_render,
    )
    registry.register(mod)

    assert registry.get("bog-meter") is mod
    assert registry.get_by_route("/bog") is mod
    assert registry.all() == [mod]


def test_registry_rejects_duplicate_ids_and_routes() -> None:
    """Ensure conflicting ids or URL routes raise ValueError."""
    registry = FeatureRegistry()
    first = FeatureModule(
        id="tool-a",
        name="Tool A",
        short_name="A",
        route="/a",
        icon="terrain",
        summary="First",
        category="Test",
        render=_noop_render,
    )
    registry.register(first)

    with pytest.raises(ValueError, match="id 'tool-a'"):
        registry.register(
            FeatureModule(
                id="tool-a",
                name="Dup ID",
                short_name="Dup",
                route="/other",
                icon="terrain",
                summary="Dup",
                category="Test",
                render=_noop_render,
            )
        )

    with pytest.raises(ValueError, match="route '/a'"):
        registry.register(
            FeatureModule(
                id="tool-b",
                name="Dup Route",
                short_name="B",
                route="/a",
                icon="terrain",
                summary="Dup",
                category="Test",
                render=_noop_render,
            )
        )


def test_feature_module_requires_leading_slash() -> None:
    """Ensure routes without a leading slash fail validation immediately."""
    with pytest.raises(ValueError, match="must start with '/'"):
        FeatureModule(
            id="bad",
            name="Bad Route",
            short_name="Bad",
            route="no-slash",
            icon="error",
            summary="Invalid",
            category="Test",
            render=_noop_render,
        )


def test_default_registry_includes_clag_inversion() -> None:
    """Confirm the default app registry includes the Clag & Inversion Finder."""
    registry = build_default_registry()
    feature = registry.get("clag-inversion")
    assert feature is not None
    assert feature.route == "/clag"
