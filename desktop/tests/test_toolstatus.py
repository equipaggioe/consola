"""The tools of the status bar and the buttons that use them."""

from __future__ import annotations

from app.services import toolstatus
from app.services.catalog import load_catalog
from app.services.host import HOST
from app.services.registry import registry


def test_each_button_names_known_tools() -> None:
    """A tool a button declares has its indicator."""
    load_catalog()
    unknown = {
        cap.id: cap.tools for cap in registry.get_all() if set(cap.tools) - set(toolstatus.KEYS)
    }
    assert unknown == {}


# The buttons that use no tool of the bar. A new button declares its
# tools in `Capability.tools` or goes here: the test that follows fails
# until one of the two is done, so it is never forgotten.
NO_TOOLS = frozenset(
    {
        "clean_artifacts",
        "dev_env",
        "export_settings",
        "import_settings",
        "migrate_db",
        "read_conventions",
        "render_shots",
        "sync_common_files",
        "update_cloudflare",
        # Registered only on Windows.
        *(["set_page_file"] if HOST.system == "Windows" else []),
    }
)


def test_each_button_says_its_tools() -> None:
    """A button declares its tools, or is listed as using none."""
    load_catalog()
    caps = registry.get_all()
    silent = {cap.id for cap in caps if not cap.tools}
    assert silent - NO_TOOLS == set(), "declare its tools or add it to NO_TOOLS"
    # one that now declares them leaves the list
    assert NO_TOOLS - silent == set()


def test_the_bar_keeps_its_order() -> None:
    """`detect` returns the tools in the order of `KEYS`."""
    keys = [tool.key for tool in toolstatus.detect()]
    assert keys == [key for key in toolstatus.KEYS if key in keys]
