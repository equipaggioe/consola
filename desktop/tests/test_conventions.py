"""The conventions of canone: reading, marking and showing them."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from pytestqt.qtbot import QtBot

from app.services import conventions, readings
from app.services.catalog import load_catalog
from app.services.context import TaskContext
from app.services.conventions import Convention, Library
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.registry import registry
from app.services.tasks import utils
from app.widgets.conventions_view import ConventionsView
from tests.stubs import make_canone, returns


@pytest.fixture
def library(tmp_path: Path) -> Library:
    """Return a small canone, with a QSettings of its own."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "settings")
    )
    return conventions.read(make_canone(tmp_path / "canone"))


@pytest.fixture
def view(library: Library, qtbot: QtBot) -> Iterator[ConventionsView]:
    """Open the view on the small canone."""
    result = ConventionsView()
    qtbot.addWidget(result)
    result.set_library(library)
    yield result
    QGuiApplication.clipboard().clear()


def _one(library: Library, start: str) -> Convention:
    return next(c for c in library.conventions if c.body.startswith(start))


def _states(library: Library) -> dict[str, str]:
    marks = readings.compare(library.conventions, readings.load())
    return {key[2]: mark.state for key, mark in marks.items()}


# --- reading ---


def test_it_is_a_button_of_the_machine(library: Library) -> None:
    """Always in the brand's tab, and not in canone's."""
    load_catalog()
    button = registry.get_capability("read_conventions")
    assert button is not None
    assert button.is_machine_wide
    assert button.applies_to(frozenset())


def test_a_folder_that_is_not_canone_stops(library: Library, tmp_path: Path) -> None:
    """The error names the setting to change."""
    other = tmp_path / "otro"
    other.mkdir()
    with pytest.raises(TaskError, match="Carpeta de canone"):
        conventions.read(other)


def test_every_text_of_a_page_is_a_convention_or_a_note(library: Library) -> None:
    """Only the headings and «Cumplimiento» stay out."""
    for page in library.pages:
        text = (library.root / page.name).read_text(encoding="utf-8")
        wanted = [
            line
            for line in text.split("\n## Cumplimiento")[0].splitlines()
            if line.strip() and not line.startswith("#")
        ]
        held = [
            line
            for section in page.sections
            for block in [*section.notes, *(c.text for c in section.conventions)]
            for line in block.splitlines()
        ]
        assert not set(wanted) - set(held)


def test_a_page_is_read_by_blocks(library: Library) -> None:
    """A bullet holds its own list, and a tree what introduces it."""
    page = next(p for p in library.pages if p.name == "plataformas/qt.md")
    assert [s.title for s in page.sections] == ["", "Widgets", "Proyecto"]
    widgets, project = page.sections[1:]
    kinds = [c.kind for c in widgets.conventions]
    assert kinds == ["bullet", "bullet", "paragraph", "bullet"]
    assert widgets.conventions[1].text.endswith("  - Nunca `grabShortcut()`.")
    assert widgets.conventions[3].lead == "Los que quedan fuera:"
    assert widgets.has_contract
    assert [c.kind for c in project.conventions] == ["tree", "table"]
    assert project.conventions[0].text.startswith("El árbol:\n\n```text\ndesktop/\n\n")


def test_a_line_is_where_the_convention_starts(library: Library) -> None:
    """The editor opens there."""
    for item in library.conventions:
        lines = (library.root / item.page).read_text(encoding="utf-8").splitlines()
        assert lines[item.line - 1] == item.text.splitlines()[0]


def test_the_source_shows_only_its_part(library: Library) -> None:
    """From the heading that a convention cites to the next one."""
    source = _one(library, "Un atajo").sources[0]
    assert source.path == "fuentes/qt/qwidget.md"
    assert conventions.fragment(library.root, source) == [
        ("Atajos", "## Atajos\n\nUse `QAction`.")
    ]
    assert not _one(library, "La interfaz").sources


def test_an_adr_is_found_by_the_section_it_names(library: Library) -> None:
    """«Widgets» de `qt.md` leads to its section."""
    assert library.decisions == {
        ("plataformas/qt.md", "widgets"): [("adr/0001-atajos.md", "ADR-0001 · Los atajos")]
    }


# --- the marks ---


def test_a_mark_stays_while_the_text_does(library: Library) -> None:
    """Rewritten, it asks again and says what was read; moved, not."""
    interface, floating = _one(library, "La interfaz"), _one(library, "El que flota")
    readings.mark(library.conventions, [interface, floating], read=True)
    path = library.root / "plataformas/qt.md"
    text = path.read_text(encoding="utf-8")
    text = text.replace("construye en `código`.", "construye en `código`, sin `.ui`.")
    text = text.replace("- El que flota.\n", "").replace("| `main.py`", "| `main.py`")
    text = text.replace("## Cumplimiento", "- El que flota.\n\n## Cumplimiento")
    path.write_text(text, encoding="utf-8", newline="\n")

    changed = conventions.read(library.root)
    marks = readings.compare(changed.conventions, readings.load())
    assert marks[_one(changed, "La interfaz").key] == readings.Mark(
        readings.CHANGED, interface.text
    )
    assert _one(changed, "El que flota").section == "Proyecto"
    assert marks[_one(changed, "El que flota").key].state == readings.READ
    assert marks[_one(changed, "Un atajo").key].state == readings.UNREAD


def test_reading_again_forgets_the_old_text(library: Library) -> None:
    """One mark for each: the new text takes the old one's place."""
    old = _one(library, "La interfaz")
    readings.save([(old.page, old.section, old.text + " Antes decía más.")])
    assert _states(library)[old.text] == readings.CHANGED
    readings.mark(library.conventions, [old], read=True)
    assert readings.load() == [old.key]
    readings.mark(library.conventions, [old], read=False)
    assert readings.load() == []


def test_a_broken_file_stops_and_is_not_overwritten(library: Library) -> None:
    """Taking it as empty would lose every mark."""
    readings.save([])
    readings.path().write_text("{roto", encoding="utf-8")
    with pytest.raises(TaskError):
        readings.mark(library.conventions, library.conventions[:1], read=True)
    assert readings.path().read_text(encoding="utf-8") == "{roto"


def test_the_marks_stay_out_of_canone(library: Library) -> None:
    """Marking writes nothing in the repo."""
    before = {p: p.read_bytes() for p in library.root.rglob("*") if p.is_file()}
    readings.mark(library.conventions, library.conventions, read=True)
    assert {p: p.read_bytes() for p in library.root.rglob("*") if p.is_file()} == before
    assert library.root not in readings.path().parents


def test_the_changes_rebuild_both_texts() -> None:
    """What went and what came, each in its place."""
    old, new = "- Va en `a`\n  y  en b.", "- Va en `c`\n  y  en b, siempre."
    pieces = readings.changes(old, new)
    assert "".join(text for kind, text in pieces if kind != "added") == old
    assert "".join(text for kind, text in pieces if kind != "gone") == new


def test_the_task_hands_over_what_it_read(library: Library) -> None:
    """The section opens on it, and the console sums it up."""
    given: list[object] = []
    said: list[str] = []
    context = TaskContext(
        "read_conventions",
        config=Config({"CANONE_DIR": str(library.root)}),
        log_sink=lambda text, level: said.append(text),
        attach_sink=given.append,
    )
    readings.mark(library.conventions, library.conventions[:1], read=True)
    utils.read_conventions(context)
    assert given == [library]
    total = len(library.conventions)
    assert said == [f"{total} convenciones en 6 páginas: {total - 1} sin leer y 0 por releer."]


# --- the view ---


def test_marking_goes_on_to_the_next(view: ConventionsView, library: Library) -> None:
    """With only what is left in the tree, it leaves it."""
    view.state.setCurrentIndex(view.state.findData("left"))
    view._apply_filter()
    first, second = library.conventions[:2]
    assert view.current == first
    view.read_btn.click()
    assert view.current == second
    assert first not in view.model.visible()
    assert _states(library)[first.text] == readings.READ


def test_a_section_is_marked_and_unmarked_whole(view: ConventionsView, library: Library) -> None:
    """The same button takes the marks off once all have one."""
    view.go_to("plataformas/qt.md", "widgets")
    view.section_btn.click()
    read = {text for text, state in _states(library).items() if state == readings.READ}
    assert read == {c.text for c in library.conventions if c.section == "Widgets"}
    view.section_btn.click()
    assert readings.READ not in _states(library).values()


def test_the_filters_add_up(view: ConventionsView, library: Library) -> None:
    """Origin, contract and text, each over the others."""
    view.origin.setCurrentIndex(view.origin.findData("adopted"))
    view._apply_filter()
    assert view.model.visible() == [_one(library, "Un atajo")]
    view.origin.setCurrentIndex(view.origin.findData("own"))
    view.contract.setChecked(True)
    assert {c.section for c in view.model.visible()} == {"Widgets"}
    view.needle.setText("INTERFAZ")
    assert view.model.visible() == [_one(library, "La interfaz")]
    view.needle.setText("nada de esto")
    assert view.current is None
    assert not view.read_btn.isEnabled()


def test_one_section_is_open_at_a_time(view: ConventionsView, library: Library) -> None:
    """Opening one folds the rest of its level."""
    view.go_to("plataformas/qt.md", "proyecto")
    project = view.model.index_of(_one(library, "El árbol")).parent()
    widgets = view.model.index_of(_one(library, "La interfaz")).parent()
    assert view.tree.isExpanded(project)
    view.tree.expand(widgets)
    assert not view.tree.isExpanded(project)


def test_the_links_lead_inside(
    view: ConventionsView, monkeypatch: pytest.MonkeyPatch, library: Library
) -> None:
    """A page to its section, a name in code to who names it."""
    opened: list[str] = []

    def record(url: QUrl) -> bool:
        opened.append(url.toString())
        return True

    monkeypatch.setattr(QDesktopServices, "openUrl", record)
    view.go_to("plataformas/qt.md", "widgets")
    view._follow(QUrl("python.md#tipos"))
    assert view.current == _one(library, "Todo lleva")
    view._follow(QUrl("term:QAction"))
    assert view.model.visible() == [_one(library, "Un atajo")]
    assert not opened
    view._follow(QUrl("../fuentes/qt/qwidget.md"))
    assert opened == [
        f"vscode://file/{library.root.as_posix().lstrip('/')}/fuentes/qt/qwidget.md:1"
    ]


def test_the_copy_has_the_place_and_not_the_mark(view: ConventionsView, library: Library) -> None:
    """What is pasted in a conversation does not say what was read."""
    readings.mark(library.conventions, library.conventions, read=True)
    view.refresh()
    for start in ("La interfaz", "El que flota"):
        index = view.model.index_of(_one(library, start))
        view.model.setData(index, Qt.CheckState.Checked, Qt.ItemDataRole.CheckStateRole)
    view.copy()
    assert QGuiApplication.clipboard().text() == (
        "## plataformas/qt.md, «Widgets»\n\n"
        "- La interfaz se construye en `código`.\n- El que flota.\n"
    )


def test_what_changed_in_canone_shows_on_return(view: ConventionsView, library: Library) -> None:
    """The tab reads the pages again when it shows."""
    path = library.root / "stack.md"
    path.write_text("# Stack\n\n- Exacta.\n- Una versión nueva.\n", encoding="utf-8")
    view.refresh()
    assert "- Una versión nueva." in {c.text for c in view.model.visible()}


def test_a_failed_mark_is_said(
    view: ConventionsView, monkeypatch: pytest.MonkeyPatch, qtbot: QtBot
) -> None:
    """It stays on the same one, with the error in the header."""
    monkeypatch.setattr(readings, "load", returns([]))

    def fail(*_args: object) -> None:
        raise TaskError("sin permiso")

    monkeypatch.setattr(readings, "mark", fail)
    before = view.current
    with qtbot.waitSignal(view.said, timeout=1000) as said:
        view.read_btn.click()
    assert said.args == ["sin permiso", "", True]
    assert view.current == before
