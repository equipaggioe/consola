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
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.projects import Project
from app.services.registry import Capability
from app.services.tasks import utils
from app.widgets.compliance_view import ComplianceView
from app.widgets.conventions_view import ConventionsView
from app.widgets.tab_view import TabView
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
    monkeypatch.setattr(compliance, "open_repos", returns(roots))
    result = ComplianceView(every=True)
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
    """Reading, a section says who follows it, with the last answers."""
    monkeypatch.setattr(compliance, "open_repos", returns(roots))
    monkeypatch.setattr(compliance, "_latest", {})

    def read(canone: Path, root: Path) -> Report:
        del canone
        return make_report(root, missing=root.name != "tres")

    monkeypatch.setattr(compliance, "read", read)
    canone = make_canone(tmp_path / "canone")
    tab = TabView(Capability(id="sonda", name="Sonda", group="", kind="once", view="conventions"))
    qtbot.addWidget(tab)
    reports = {root: read(canone, root) for root in roots}
    shown = ComplianceView(every=True)
    qtbot.addWidget(shown)

    def read_row(row: compliance.Row) -> None:
        tab.read_convention(canone, row)

    shown.read_requested.connect(read_row)
    shown.set_answers(compliance.Answers(canone, tuple(roots), reports, {}))
    shown.table.setCurrentIndex(shown.model.index(0, 0))
    shown.read_btn.click()
    reader = tab.conventions
    assert reader is not None
    assert reader.current is not None
    assert reader.current.section == "Widgets"
    assert "Le falta: uno, dos" in reader.context.toPlainText()

    # A convention of the map, and not the first one of its section.
    shown.table.activated.emit(shown.model.index(0, 0))
    shown.table.setCurrentIndex(shown.model.index(1, 0))
    shown.read_btn.click()
    assert reader.current.text == "- El que flota."
    assert "Ninguna herramienta la comprueba" in reader.context.toPlainText()


def test_weighing_the_sections_asks_for_the_repos_once(
    tmp_path: Path, roots: list[Path], qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What is in force in more repos goes first; none, it stops."""
    monkeypatch.setattr(compliance, "open_repos", returns(roots))
    monkeypatch.setattr(compliance, "_latest", {})
    asked: list[Path] = []

    def read(canone: Path, root: Path) -> Report:
        del canone
        asked.append(root)
        raise TaskError("se rompió")

    monkeypatch.setattr(compliance, "read", read)
    reader = ConventionsView()
    qtbot.addWidget(reader)
    canone = make_canone(tmp_path / "canone")
    reader.set_library(conventions.read(canone))
    reader.state.setCurrentIndex(reader.state.findData("weighed"))
    reader.state.activated.emit(reader.state.currentIndex())
    qtbot.waitUntil(lambda: reader._probe is None, timeout=10000)
    assert sorted(asked) == sorted(roots)
    for root in roots:
        compliance.remember(make_report(root))
    reader.refresh()
    assert reader.model.visible()[0].page == QT


def test_verifying_the_open_repos_says_each_and_fails_with_one_unread(
    tmp_path: Path, roots: list[Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The map gets the rest, and why that one has no answer."""
    canone = make_canone(tmp_path / "canone")

    def read(canone: Path, root: Path) -> Report:
        del canone
        if root.name == "dos":
            raise TaskError("se rompió")
        return make_report(root, missing=root.name == "uno")

    monkeypatch.setattr(compliance, "open_repos", returns(roots))
    monkeypatch.setattr(compliance, "read", read)
    monkeypatch.setattr(utils.canone, "script", returns(canone / "scripts" / "verificar.py"))
    said: list[str] = []
    given: list[object] = []
    ctx = TaskContext(
        "verify_repos", log_sink=lambda text, level: said.append(text), attach_sink=given.append
    )
    with pytest.raises(TaskError, match=r"Repos sin verificar: dos\."):
        utils.verify_repos(ctx)
    assert sorted(said) == [
        "dos: se rompió",
        "tres: cumple en lo comprobado.",
        "uno: secciones con faltas: 1.",
    ]
    (answers,) = given
    assert isinstance(answers, compliance.Answers)
    assert set(answers.reports) == {roots[0], roots[2]}
    assert answers.errors == {roots[1]: "se rompió"}
