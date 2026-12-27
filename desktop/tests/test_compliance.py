"""Which sections of canone each repo follows: answer and map."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QGuiApplication
from pytestqt.qtbot import QtBot

from app.services import compliance, conventions, project_store
from app.services.compliance import Report
from app.services.errors import TaskError
from app.services.projects import Project
from app.widgets.compliance_view import ComplianceView
from app.widgets.conventions_view import ConventionsView
from tests.stubs import make_canone, make_report, returns

QT = "plataformas/qt.md"


@pytest.fixture(autouse=True)
def settings(tmp_path: Path) -> None:
    """Keep the preferences in a temporary INI, not the user's."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "ini"))
    QSettings().clear()


@pytest.fixture
def roots(tmp_path: Path) -> list[Path]:
    """Return three repos: only the last one follows Widgets."""
    return [tmp_path / name for name in ("uno", "dos", "tres")]


@pytest.fixture
def view(
    roots: list[Path], qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> Iterator[ComplianceView]:
    """Verify the three repos with a canone that answers at once."""

    def read(canone: Path, root: Path) -> Report:
        del canone
        return make_report(root, missing=root.name != "tres")

    monkeypatch.setattr(compliance, "read", read)
    result = ComplianceView(reads=True)
    qtbot.addWidget(result)
    with qtbot.waitSignal(result.done, timeout=10000):
        result.verify(roots[0].parent / "canone", roots)
    yield result
    result.shutdown()
    QGuiApplication.clipboard().clear()


def _answer(section: str, state: str, details: list[dict[str, object]]) -> str:
    entry = {"pagina": QT, "seccion": section, "estado": state, "detalles": details}
    return json.dumps([{"repo": "uno", "secciones": [entry]}])


def _states(tmp_path: Path, state: str, details: list[dict[str, object]]) -> list[str]:
    """Return the state of each convention of «Widgets»."""
    pages = conventions.load(make_canone(tmp_path / "canone"))
    sections = {(s.page, s.title): s for page in pages for s in page.sections}
    text = _answer("Widgets", state, details)
    report = compliance.decode(text, tmp_path, tmp_path / "uno", sections)
    return [rule.state for rule in report.cells[QT, "Widgets"].rules]


def test_each_convention_has_the_worst_of_its_checks(tmp_path: Path) -> None:
    """A check reaches those it quotes; the rest, nobody checks."""
    built, action = "La interfaz se construye", "Un atajo es"
    details: list[dict[str, object]] = [
        {"estado": "sigue", "texto": "a", "citas": [built, action]},
        {"estado": "sin_comprobar", "texto": "b", "citas": [built]},
        {"estado": "falta", "texto": "c", "citas": [action]},
        {"estado": "falta", "texto": "d", "citas": []},
    ]
    states = _states(tmp_path, "falta", details)
    assert states[:2] == ["sigue", "falta"]
    assert set(states[2:]) == {"sin_comprobar"}


def test_what_is_of_the_section_reaches_all_of_it(tmp_path: Path) -> None:
    """An ADR departs from every one, and what does not apply, too."""
    adr: list[dict[str, object]] = [{"estado": "aparta", "texto": "", "adr": "1.md", "citas": []}]
    assert set(_states(tmp_path, "aparta", adr)) == {"aparta"}
    assert set(_states(tmp_path, "no_aplica", [])) == {"no_aplica"}


def test_the_answer_is_read_as_it_comes(tmp_path: Path) -> None:
    """Each section with its state and what says it."""
    details: list[dict[str, object]] = [{"estado": "falta", "texto": "qt.md: x", "citas": []}]
    text = _answer("Red", "falta", details)
    report = compliance.decode(text, tmp_path, tmp_path / "uno", {})
    assert report.cells[QT, "Red"].details[0].text == "qt.md: x"
    assert report.count(compliance.MISSING) == 1


@pytest.mark.parametrize(
    "text",
    [
        "Traceback",
        "[]",
        '[{"repo": "uno"}]',
        '[{"secciones": [{"pagina": "a", "seccion": "b", "estado": "otro", "detalles": []}]}]',
    ],
)
def test_an_answer_it_does_not_know_stops(tmp_path: Path, text: str) -> None:
    """A state of another version is not shown as one of these."""
    with pytest.raises(TaskError, match="uno"):
        compliance.decode(text, tmp_path, tmp_path / "uno", {})


def test_canone_is_not_one_of_the_repos(tmp_path: Path) -> None:
    """The open repos, in their order, without canone."""
    names = ("b", "canone", "a")
    project_store.save([Project(n, str(tmp_path / n), "") for n in names])
    assert [p.name for p in compliance.open_repos(tmp_path / "canone")] == ["b", "a"]


def _sections(view: ComplianceView) -> list[str]:
    return [row[1] for row in view.model.rows if isinstance(row, tuple)]


def test_the_map_leaves_out_what_applies_to_none(view: ComplianceView) -> None:
    """A row for each section in force in some repo."""
    assert _sections(view) == ["Widgets", "Red", "Proyecto", "Hilos"]
    index = view.model.index(0, 0)
    assert index.data() == "✕ 1"
    assert index.data(Qt.ItemDataRole.AccessibleTextRole) == "Le falta: 1 de 2"
    assert view.model.index(0, 2).data() == "✓ 1"
    assert view.model.headerData(0, Qt.Orientation.Vertical) == "qt › Widgets (2)"


def test_a_section_opens_into_its_conventions(view: ComplianceView) -> None:
    """Each with its mark in each repo, and back to where it was."""
    view.table.setCurrentIndex(view.model.index(0, 2))
    view.table.activated.emit(view.table.currentIndex())
    names = [view.model.headerData(row, Qt.Orientation.Vertical) for row in range(2)]
    assert names == ["La interfaz se construye en código.", "El que flota."]
    assert [view.model.index(0, column).data() for column in range(3)] == ["✕", "✕", "✓"]
    assert view.model.index(1, 0).data() == "?"
    assert "@override" in view.detail.toPlainText()
    view.table.setCurrentIndex(view.model.index(1, 0))
    assert "Ninguna herramienta la comprueba" in view.detail.toPlainText()
    assert not view.open_btn.isEnabled()

    # The filters are of the conventions now.
    view.shown.setCurrentIndex(view.shown.findData("missing"))
    view._fill()
    assert view.model.rowCount() == 1
    view.table.setCurrentIndex(view.model.index(0, 1))
    view.copy()
    assert "dos/x.ui es un <ui>" in QGuiApplication.clipboard().text()

    view.back_btn.click()
    assert _sections(view) == ["Widgets"]
    assert view.table.currentIndex().row() == 0


def test_the_name_of_a_section_opens_it(view: ComplianceView) -> None:
    """One whose conventions are not known stays closed."""
    view.table.verticalHeader().sectionClicked.emit(1)
    assert len(_sections(view)) == 4
    view.table.verticalHeader().sectionClicked.emit(0)
    assert view.model.rowCount() == 2


@pytest.mark.parametrize(
    ("kind", "sections"), [("missing", ["Widgets"]), ("several", []), ("nobody", ["Hilos"])]
)
def test_the_filter_says_which_sections(
    view: ComplianceView, kind: str, sections: list[str]
) -> None:
    """Missing somewhere, in several repos, or checked by nobody."""
    view.shown.setCurrentIndex(view.shown.findData(kind))
    view._fill()
    assert _sections(view) == sections


def test_a_cell_says_why(view: ComplianceView) -> None:
    """Its details by state, with what canone wrote between < and >."""
    view.table.setCurrentIndex(view.model.index(0, 1))
    text = view.detail.toPlainText()
    assert "dos/x.ui es un <ui>" in text
    assert "@override" in text
    view.table.setCurrentIndex(view.model.index(1, 1))
    assert "0001-x.md" in view.detail.toPlainText()
    assert not view.copy_btn.isEnabled()


def test_the_name_of_a_repo_gives_all_it_is_missing(view: ComplianceView) -> None:
    """And the copy is what one gives to the assistant."""
    view.table.horizontalHeader().sectionClicked.emit(0)
    view.copy()
    assert QGuiApplication.clipboard().text() == (
        "Lo que le falta a uno según canone:\n\n"
        "## plataformas/qt.md, «Widgets»\n\n- qt.md: uno/x.ui es un <ui>\n"
    )
    view.table.horizontalHeader().sectionClicked.emit(2)
    assert not view.copy_btn.isEnabled()


def test_a_repo_that_fails_is_said_and_the_rest_show(
    view: ComplianceView, roots: list[Path], qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its old answer goes: it is not what the repo is now."""

    def read(canone: Path, root: Path) -> Report:
        del canone
        if root.name == "dos":
            raise TaskError("se rompió")
        return make_report(root)

    monkeypatch.setattr(compliance, "read", read)
    said: list[tuple[str, str, bool]] = []

    def keep(text: str, tip: str, warn: bool) -> None:
        said.append((text, tip, warn))

    view.said.connect(keep)
    with qtbot.waitSignal(view.done, timeout=10000):
        view.verify_again()
    assert set(view.reports) == {roots[0], roots[2]}
    assert said[-1] == ("Repos sin verificar: 1", "dos: se rompió", True)
    view.table.setCurrentIndex(view.model.index(0, 1))
    assert view.detail.toPlainText() == "se rompió"


def test_the_reader_uses_the_answers(
    tmp_path: Path, roots: list[Path], qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The map verifies; reading, a section says who follows it."""
    monkeypatch.setattr(compliance, "open_repos", returns(roots))

    def read(canone: Path, root: Path) -> Report:
        del canone
        return make_report(root, missing=root.name != "tres")

    monkeypatch.setattr(compliance, "read", read)
    reader = ConventionsView()
    qtbot.addWidget(reader)
    reader.set_library(conventions.read(make_canone(tmp_path / "canone")))
    assert not reader.map.reports
    with qtbot.waitSignal(reader.map.done, timeout=10000):
        reader.map_btn.click()
    assert reader.showing_map
    reader.map.table.setCurrentIndex(reader.map.model.index(0, 0))
    reader.map.read_btn.click()
    assert not reader.showing_map
    assert reader.current is not None
    assert reader.current.section == "Widgets"
    assert "Le falta: uno, dos" in reader.context.toPlainText()

    # A convention of the map, and not the first one of its section.
    reader.map_btn.click()
    qtbot.waitUntil(lambda: reader.map._probe is None, timeout=10000)
    reader.map.table.activated.emit(reader.map.model.index(0, 0))
    reader.map.table.setCurrentIndex(reader.map.model.index(1, 0))
    reader.map.read_btn.click()
    assert reader.current.text == "- El que flota."
    assert "Ninguna herramienta la comprueba" in reader.context.toPlainText()

    # What is in force in more repos goes first.
    reader.state.setCurrentIndex(reader.state.findData("weighed"))
    reader.state.activated.emit(reader.state.currentIndex())
    assert reader.current.page == QT
    assert reader.model.visible()[0].page == QT
