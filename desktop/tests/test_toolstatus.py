"""The tools of the status bar and the buttons that use them."""

from __future__ import annotations

from app.services import toolstatus
from app.services.catalog import load_catalog
from app.services.registry import registry


def test_each_button_names_known_tools() -> None:
    """A tool a button declares has its indicator."""
    load_catalog()
    unknown = {
        cap.id: cap.tools for cap in registry.get_all() if set(cap.tools) - set(toolstatus.KEYS)
    }
    assert unknown == {}


def test_the_bar_keeps_its_order() -> None:
    """`detect` returns the tools in the order of `KEYS`."""
    keys = [tool.key for tool in toolstatus.detect()]
    assert keys == [key for key in toolstatus.KEYS if key in keys]
