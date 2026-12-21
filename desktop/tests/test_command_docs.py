"""What each text of an action says (12_interfaz.md, §5).

The tooltip is the description, one sentence; «Acción» shows it, then
the details and the steps.
"""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot

from app.services import command_docs
from app.services.catalog import load_catalog
from app.services.registry import Capability, registry
from app.widgets.action_menu_bar import _tooltip
from app.widgets.command_info_panel import CommandInfoPanel

# The most a description takes: one line of the tooltip.
LONGEST = 100


@pytest.fixture(autouse=True)
def catalog(tmp_path: Path) -> None:
    """Load the catalog with a QSettings of its own."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    load_catalog()


def visible() -> list[Capability]:
    """Return the actions the menu and the search show."""
    return [cap for cap in registry.get_all() if not cap.hidden]


def test_a_description_is_one_short_sentence() -> None:
    """One sentence, with its period, that fits a tooltip's line."""
    for cap in visible():
        text = cap.description
        assert text.endswith("."), cap.id
        assert ". " not in text, cap.id
        assert len(text) <= LONGEST, (cap.id, len(text))


def test_every_action_has_its_steps() -> None:
    """«Acción» says what each visible action runs, in order."""
    for cap in visible():
        doc = command_docs.DOCS.get(cap.id)
        assert doc is not None, cap.id
        assert doc.steps, cap.id


def test_the_details_do_not_repeat_the_description() -> None:
    """The details start where the description ends."""
    for cap in visible():
        doc = command_docs.DOCS[cap.id]
        assert not doc.details.startswith(cap.description.rstrip(".")), cap.id


def test_no_two_names_differ_by_a_synonym() -> None:
    """«Compilar ejecutable» and «Construir ejecutable» read alike."""
    names = {cap.name for cap in visible()}
    assert "Construir ejecutable" not in names


def test_the_tooltip_is_the_description() -> None:
    """Nothing else, but whether it is of the machine."""
    for cap in visible():
        lines = _tooltip(cap).splitlines()
        assert lines[0] == cap.description
        assert len(lines) == (2 if cap.is_machine_wide else 1)


def test_the_sheet_starts_with_the_description(qtbot: QtBot) -> None:
    """The description, the details, then the steps."""
    panel = CommandInfoPanel()
    qtbot.addWidget(panel)
    cap = registry.get_capability("publish_release")
    assert cap is not None
    panel.set_capability(cap)
    items = [panel._lay.itemAt(n) for n in range(panel._lay.count())]
    shown = [item.widget() for item in items if item is not None]
    texts = [w.text() for w in shown if isinstance(w, QLabel)]
    doc = command_docs.get("publish_release")
    assert doc is not None
    assert texts[:2] == [cap.description, doc.details]
