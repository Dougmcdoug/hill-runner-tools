"""End-to-end NiceGUI User simulation smoke tests for the Hill Tool UI."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
from nicegui.testing import user_simulation

from hill_tool.services.weather import WeatherService


async def test_home_and_clag_pages_render_cleanly(monkeypatch) -> None:
    """Verify the Toolbox Home page and Clag & Inversion Finder render in NiceGUI.

    Monkeypatches ``WeatherService`` with an offline failing transport so the
    Clag page exercises its graceful fallback to the built-in inversion demo
    without making real external HTTP calls.
    """
    orig_init = WeatherService.__init__

    def _offline_init(self, config, cache=None, http_client=None) -> None:
        def _raise_offline(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("offline in test", request=req)

        failing_transport = httpx.MockTransport(_raise_offline)
        orig_init(
            self,
            config=config,
            cache=cache,
            http_client=http_client or httpx.AsyncClient(transport=failing_transport),
        )

    monkeypatch.setattr(WeatherService, "__init__", _offline_init)

    main_file = Path(__file__).resolve().parent.parent / "main.py"
    async with user_simulation(main_file=main_file) as user:
        # 1. Verify Home Hub page renders installed tools and navigation.
        await user.open("/")
        await user.should_see("North England & Scotland Hill Toolkit")
        await user.should_see("Clag & Inversion Finder")
        await user.should_see("Installed Tools")

        # 2. Navigate to the Clag & Inversion Finder feature page.
        await user.open("/clag")
        await user.should_see("Clag & Inversion Hill Finder")
        await user.should_see("Summit Visibility Map")
        await user.should_see("Potential Inversions")
        await user.should_see("Ranked Summits")

        # 3. Allow the initial 0.1s async forecast timer + offline fallback to complete
        #    and confirm the inspector panel, markers, and table populate cleanly.
        await asyncio.sleep(0.35)
        await user.should_see("Demo: Classic Anticyclonic Inversion")
        await user.should_see("58 of 58 summits shown")
        await user.should_see("Vertical Profile")
