"""Entry point for running the Hill Tool NiceGUI web application."""

from __future__ import annotations

from nicegui import ui

from hill_tool.app import register_pages


def main() -> None:
    """Register all Hill Tool pages and start the NiceGUI web server."""
    context, _ = register_pages()
    ui.run(
        title=context.config.app_title,
        host="127.0.0.1",
        port=8080,
        reload=False,
        show=True,
    )


if __name__ in {"__main__", "__mp_main__"}:
    main()
