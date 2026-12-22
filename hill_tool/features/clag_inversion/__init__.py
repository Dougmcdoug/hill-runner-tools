"""Clag & Inversion Hill Finder feature module registration."""

from __future__ import annotations

from hill_tool.core.registry import FeatureModule
from hill_tool.features.clag_inversion.page import render_clag_inversion_page


def create_clag_inversion_feature() -> FeatureModule:
    """Create the ``FeatureModule`` descriptor for the Clag & Inversion Finder.

    Returns:
        Configured ``FeatureModule`` ready to register in ``FeatureRegistry``.
    """
    return FeatureModule(
        id="clag-inversion",
        name="Clag & Inversion Finder",
        short_name="Clag & Inversions",
        route="/clag",
        icon="wb_sunny",
        summary=(
            "Spot summits sitting clear below the cloud ceiling—or poking out "
            "above trapped valley mist in a cloud inversion."
        ),
        category="Weather & Conditions",
        render=render_clag_inversion_page,
        badge="New",
    )
