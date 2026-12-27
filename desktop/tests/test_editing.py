"""Changing a convention of canone: its text, place and marks."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from pytestqt.qtbot import QtBot

from app.dialogs.edit_dialog import EditDialog
from app.dialogs.move_dialog import MoveDialog
from app.services import conventions, editing, process, readings
from app.services.conventions import Convention, Library
from app.services.errors import TaskError
from app.services.palettes import NEUTRAL
from app.widgets.conventions_view import ConventionsView
from tests.stubs import make_canone, returns

QT = "plataformas/qt.md"


@pytest.fixture
def library(tmp_path: Path) -> Library:
    """Return a small canone, with a QSettings of its own."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "settings")
    )
    return conventions.read(make_canone(tmp_path / "canone"))


@pytest.fixture
def view(library: Library, qtbot: QtBot) -> ConventionsView:
    """Open the view on the small canone."""
    result = ConventionsView()
    qtbot.addWidget(result)
    result.set_library(library)
    return result


def _one(library: Library, start: str) -> Convention:
    return next(c for c in library.conventions if c.body.startswith(start))


def _read(library: Library) -> dict[str, bytes]:
    return {page.name: (library.root / page.name).read_bytes() for page in library.pages}


# --- the text ---


@pytest.mark.parametrize("end", [b"\n", b"\r\n"])
def test_only_its_lines_change(library: Library, end: bytes) -> None:
    """The rest of the page stays, byte by byte, with its line ends."""
    path = library.root / QT
    path.write_bytes(path.read_bytes().replace(b"\n", end))
    raw = path.read_bytes()
    item = _one(library, "Un atajo")
    text = "- Un atajo es un `QShortcut`.\n  - Y nada más.  \n\n"
    change = editing.rewrite(library.root, item, text)
    assert path.read_bytes() == raw
    editing.apply(change)
    old = item.text.encode().replace(b"\n", end)
    new = b"- Un atajo es un `QShortcut`." + end + b"  - Y nada m\xc3\xa1s."
    assert path.read_bytes() == raw.replace(old, new)
    assert change.item in conventions.read(library.root).conventions
    editing.undo(change)
    assert path.read_bytes() == raw


def test_a_table_is_edited_with_what_introduces_it(library: Library) -> None:
    """What is one convention is one text."""
    tree = _one(library, "El árbol:")
    text = tree.text.replace("src/", "src/app/")
    editing.apply(editing.rewrite(library.root, tree, text))
    assert _one(conventions.read(library.root), "El árbol:").text == text


@pytest.mark.parametrize(
    "text", ["", "- Una.\n- Otra.", "Sin guion.", "- Una.\n\n## Otra sección", "- Una.\n\nSuelto."]
)
def test_what_is_not_one_convention_is_refused(library: Library, text: str) -> None:
    """It would change the page and not only the convention."""
    before = _read(library)
    with pytest.raises(TaskError):
        editing.rewrite(library.root, _one(library, "La interfaz"), text)
    assert _read(library) == before


def test_a_page_that_changed_is_not_overwritten(library: Library) -> None:
    """Neither before making the change nor before writing it."""
    item, path = _one(library, "El que flota"), library.root / QT
    change = editing.rewrite(library.root, item, "- El que vuela.")
    path.write_text("# Qt\n\n- Otra cosa.\n", encoding="utf-8")
    with pytest.raises(TaskError, match="cambió desde que se leyó"):
        editing.apply(change)
    with pytest.raises(TaskError, match="cambió desde que se leyó"):
        editing.rewrite(library.root, item, "- El que vuela.")
    assert path.read_text(encoding="utf-8") == "# Qt\n\n- Otra cosa.\n"


# --- the place ---


def test_it_moves_in_its_section(library: Library) -> None:
    """The others keep their order."""
    first, second = _one(library, "La interfaz"), _one(library, "Un atajo")
    editing.apply(editing.move(library.root, second, first, after=False))
    section = [c for c in conventions.read(library.root).conventions if c.section == "Widgets"]
    assert [c.body.split(" ")[:2] for c in section][:2] == [["Un", "atajo"], ["La", "interfaz"]]
    with pytest.raises(TaskError, match="Ya está"):
        editing.move(library.root, section[0], section[1], after=False)


def test_it_moves_to_another_page_with_its_links(library: Library) -> None:
    """A link is written from the page it is in."""
    change = editing.move(
        library.root, _one(library, "Un atajo"), _one(library, "Exacta"), after=True
    )
    editing.apply(change)
    moved = _one(conventions.read(library.root), "Un atajo")
    assert (moved.page, moved.line) == ("stack.md", change.item.line)
    assert moved.links == [("QWidget, *Atajos*", "fuentes/qt/qwidget.md")]
    editing.undo(change)
    assert _one(conventions.read(library.root), "Un atajo").page == QT


@pytest.mark.parametrize(
    ("target", "page", "other", "wanted"),
    [
        ("#tipos", "plataformas/a.md", "plataformas/b.md", "a.md#tipos"),
        ("b.md#tipos", "plataformas/a.md", "plataformas/b.md", "#tipos"),
        ("../adr/1.md", "plataformas/a.md", "stack.md", "adr/1.md"),
        ("plataformas/a.md", "stack.md", "plataformas/b.md", "a.md"),
        ("../plantilla/infra/", "plataformas/a.md", "stack.md", "plantilla/infra/"),
        ("https://x.dev/a#b", "plataformas/a.md", "stack.md", "https://x.dev/a#b"),
    ],
)
def test_a_link_leads_to_the_same_place(target: str, page: str, other: str, wanted: str) -> None:
    """Wherever the text that has it goes."""
    assert editing.relocate(f"- [x]({target}).", page, other) == f"- [x]({wanted})."


def test_the_only_one_of_a_list_stays(library: Library) -> None:
    """Its section, or what introduces it, would say nothing."""
    with pytest.raises(TaskError, match="única de su lista"):
        editing.move(
            library.root, _one(library, "El que flota"), _one(library, "La interfaz"), after=True
        )
    assert not editing.can_move(_one(library, "1. Uno."))


# --- what canone says ---


def test_only_what_fails_is_a_failure(library: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """The versions to try again do not count."""
    with pytest.raises(TaskError, match="No está"):
        editing.failures(library.root)
    program = library.root / "scripts" / "verificar.py"
    program.parent.mkdir()
    program.touch()
    none: list[str] = []
    old = "\n\nComprobaciones por volver a probar, que no cuentan: 1\n  - vieja\n"
    for head, wanted in (
        ("\ncanone: 0 incumplimientos\n", none),
        ("\ncanone: 2 incumplimientos\n  - una\n  - dos", ["una", "dos"]),
    ):
        monkeypatch.setattr(process, "capture", returns(head + old))
        assert editing.failures(library.root) == wanted
    monkeypatch.setattr(process, "capture", returns("Traceback"))
    with pytest.raises(TaskError, match="Traceback"):
        editing.failures(library.root)


def test_the_dialog_closes_when_canone_passes(
    library: Library, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What is not one convention stays in the dialog, unwritten."""
    monkeypatch.setattr(editing, "failures", returns([]))
    dialog = EditDialog(library.root, _one(library, "El que flota"), NEUTRAL)
    qtbot.addWidget(dialog)
    dialog.text.setPlainText("")
    dialog.save_btn.click()
    assert dialog.said.text()
    assert dialog.item is None
    dialog.text.setPlainText("- El que vuela.")
    with qtbot.waitSignal(dialog.accepted, timeout=5000):
        dialog.save_btn.click()
    assert _one(conventions.read(library.root), "El que vuela") == dialog.item


def test_what_canone_does_not_pass_can_be_undone(
    library: Library, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The dialog says why, and leaves the page as it was."""
    monkeypatch.setattr(editing, "failures", returns(["qt.md: una cita no nombra nada"]))
    before = _read(library)
    dialog = MoveDialog(library, _one(library, "Un atajo"), NEUTRAL)
    qtbot.addWidget(dialog)
    dialog.show()
    assert (dialog.page.currentData(), dialog.section.currentData()) == (QT, "Widgets")
    dialog.page.setCurrentIndex(dialog.page.findData("documentacion.md"))
    dialog._fill_sections()
    dialog.save_btn.click()
    qtbot.waitUntil(dialog.undo_btn.isVisible, timeout=5000)
    assert "una cita no nombra nada" in dialog.said.text()
    assert _read(library) != before
    dialog.undo_btn.click()
    assert _read(library) == before
    assert dialog.item is None
    assert dialog.save_btn.isEnabled()


# --- the marks and the view ---


def test_its_marks_go_with_it(view: ConventionsView, library: Library) -> None:
    """The user who wrote it does not have to read it again."""
    old = _one(library, "La interfaz")
    readings.mark(library.conventions, [old], read=True)
    readings.mark(library.conventions, [old], True, readings.DOUBTFUL)
    change = editing.rewrite(library.root, old, "- Todo distinto.")
    editing.apply(change)
    view.current = old
    view._on_changed(old, change.item)
    assert view.current == change.item
    assert readings.load() == readings.load(readings.DOUBTFUL) == [change.item.key]
    assert view.flag_btns[readings.DOUBTFUL].isChecked()


def test_only_a_bullet_can_be_moved(view: ConventionsView) -> None:
    """The order of a numbered list is part of what it says."""
    view.go_to("repositorio.md", "")
    assert not view.move_action.isEnabled()
    assert view.change_btn.isEnabled()
    view.go_to(QT, "widgets")
    assert view.move_action.isEnabled()
