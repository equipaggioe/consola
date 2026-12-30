"""The right column leaves no empty space under a folded header."""

import itertools
from typing import Protocol

from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from app.services import section_visibility
from app.widgets.accordion_section import AccordionSection
from app.widgets.tab_panel import TabPanel
from app.windows.main_window import MainWindow


class _Screen(Protocol):
    """The `screen` fixture of `conftest.py`: its main window."""

    window: MainWindow


def _check(panel: TabPanel, what: str) -> None:
    """Assert the layout: open ones on top, the folded below go down.

    From the top to the last open section they go one after another;
    the folded ones after it go one after another down to the bottom of
    the column, and the space between is the last open one's.
    """
    for _ in range(3):
        QApplication.processEvents()
    shown = [s for s in panel._all_sections if not s.isHidden()]
    opened = [i for i, s in enumerate(shown) if s.is_expanded()]
    assert opened, what
    last = opened[-1]
    for above, below in itertools.pairwise(shown[: last + 1]):
        assert below.y() == above.y() + above.height(), what
    for above, below in itertools.pairwise(shown[last + 1 :]):
        assert below.y() == above.y() + above.height(), what
    if last + 1 < len(shown):
        assert shown[-1].y() + shown[-1].height() == panel.right_column.height(), what


def test_folded_sections_go_down(screen: _Screen) -> None:
    """Every click, in every order, keeps the column filled."""
    window = screen.window
    window.resize(1400, 2600)
    panel = window.current_workspace
    assert isinstance(panel, TabPanel)
    section_visibility.set_section_hidden("maquina", False)
    panel.apply_section_visibility()
    sections = [s for s in panel._all_sections if not s.isHidden()]
    _check(panel, "al abrir")
    # Each pair of sections, clicked in both orders, from every state
    # the earlier clicks left: a folded one below an open one that
    # opens, the last one that folds, the only open one that does not.
    for first, second in itertools.permutations(range(len(sections)), 2):
        for index in (first, second, first):
            sections[index].header.clicked.emit()
            names = panel._section_ids[sections[index]]
            _check(panel, f"clic en {names}")


def test_hiding_a_section_keeps_the_column_filled(screen: _Screen) -> None:
    """Hiding the only open one opens another; any keeps the order."""
    window = screen.window
    window.resize(1400, 2600)
    panel = window.current_workspace
    assert isinstance(panel, TabPanel)
    for sid in section_visibility.SECTIONS:
        section_visibility.set_section_hidden(sid, True)
        panel.apply_section_visibility()
        if any(not s.isHidden() for s in panel._all_sections):
            _check(panel, f"oculta {sid}")
        section_visibility.set_section_hidden(sid, False)
        panel.apply_section_visibility()
        _check(panel, f"vuelve {sid}")


def test_a_long_summary_shortens_instead_of_widening(qtbot: QtBot) -> None:
    """Its section asks for no more; the tooltip keeps all it said."""
    section = AccordionSection("Datos", QWidget())
    qtbot.addWidget(section)
    before = section.minimumSizeHint().width()
    text = "no existe — " + "carpeta/" * 20
    section.set_summary(text, "Créalo.")
    label = section.header.summary
    assert section.minimumSizeHint().width() < before + label.fontMetrics().horizontalAdvance("no")
    section.resize(200, 60)
    section.show()
    assert label.text().endswith("…")
    assert label.toolTip() == f"{text}\n\nCréalo."
    section.resize(label.sizeHint().width() + 300, 60)
    assert (label.text(), label.toolTip()) == (text, "Créalo.")
