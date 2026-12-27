"""Goals, the user's other marks, what is alike, and side by side."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, QUrl
from pytestqt.qtbot import QtBot

from app.services import conventions, goals, readings
from app.services.conventions import Convention, Library
from app.services.overlaps import Overlaps
from app.widgets.conventions_view import ConventionsView
from tests.stubs import make_canone

README = """# Canone

## Aplicación

Según el objetivo:

| Objetivo | Qué se lee |
| :--- | :--- |
| Escribir una pieza | [principios.md](principios.md), su «Se lee con» y [stack.md](stack.md) |
| Documentar | [documentacion.md](documentacion.md) |
| Otra cosa | [pendientes/](pendientes/) |

## Otra

| No | es |
| :--- | :--- |
| [stack.md](stack.md) | nada |
"""
PLATFORMS = """# Plataformas

## Páginas

| Página | Cubre | Se lee con |
| :--- | :--- | :--- |
| [python.md](python.md) | Lo común | — |
| [qt.md](qt.md) | Una app | `python.md` |
"""
CALLS = "- Las llamadas usan `RTCPeerConnection` y `getUserMedia` {0}, sin biblioteca.\n"


@pytest.fixture
def library(tmp_path: Path) -> Library:
    """Return a small canone with goals and a repeated convention."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(
        QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path / "settings")
    )
    root = make_canone(tmp_path / "canone")
    texts = {
        "README.md": README,
        "plataformas/README.md": PLATFORMS,
        "stack.md": "# Stack\n\n- Exacta.\n\n## Python\n\n- 3.13.\n\n## Java\n\n- 25.\n",
        "plataformas/web.md": "# Web\n\n## Llamadas\n\n" + CALLS.format("del navegador"),
        "plataformas/flutter.md": "# Flutter\n\n## Llamadas\n\n" + CALLS.format("del plugin"),
    }
    for name, text in texts.items():
        (root / name).write_text(text, encoding="utf-8", newline="\n")
    return conventions.read(root)


@pytest.fixture
def view(library: Library, qtbot: QtBot) -> ConventionsView:
    """Open the view on the small canone."""
    result = ConventionsView()
    qtbot.addWidget(result)
    result.set_library(library)
    return result


def _one(library: Library, start: str, page: str = "") -> Convention:
    return next(
        c for c in library.conventions if c.body.startswith(start) and c.page.endswith(page)
    )


# --- by goal ---


def test_the_goals_are_those_of_canone(library: Library) -> None:
    """One for each platform, with what it is read with."""
    found = {goal.name: goal for goal in goals.read(library.root, library.pages)}
    assert list(found) == ["Python: Lo común", "Qt: Una app", "Documentar"]
    taken = {c.page for c in library.conventions if found["Qt: Una app"].takes(c)}
    assert taken == {
        "principios.md",
        "stack.md",
        "plataformas/python.md",
        "plataformas/qt.md",
    }
    block = [c.body for c in library.conventions if c.page == "stack.md"]
    assert block == ["Exacta.", "3.13.", "25."]
    assert [b for b in block if found["Qt: Una app"].takes(_one(library, b))] == ["3.13."]


def test_a_goal_filters_the_tree(view: ConventionsView) -> None:
    """Following a link takes it off, as the other filters."""
    view.goal.setCurrentIndex(view.goal.findText("Documentar"))
    view._apply_filter()
    assert {c.page for c in view.model.visible()} == {"documentacion.md"}
    view.go_to("plataformas/qt.md", "widgets")
    assert view.goal.currentIndex() == 0


# --- doubtful and to discuss ---


def test_a_flag_is_apart_from_the_reading(view: ConventionsView, library: Library) -> None:
    """A read one may be doubtful, and stays the one being read."""
    item = _one(library, "La interfaz")
    readings.mark(library.conventions, [item], read=True)
    view.go_to(item.page, "widgets")
    view.refresh()
    for flag in (readings.DOUBTFUL, readings.DISCUSS):
        view.flag_btns[flag].click()
        assert readings.load(flag) == [item.key]
        assert view.current == item
    assert readings.load() == [item.key]
    view.state.setCurrentIndex(view.state.findData(readings.DOUBTFUL))
    view._apply_filter()
    assert view.model.visible() == [item]
    index = view.model.index_of(item)
    assert index.data() == "¿? ¡! La interfaz se construye en código."
    view.flag_btns[readings.DOUBTFUL].click()
    assert readings.load(readings.DOUBTFUL) == []
    assert view.model.visible() == []


def test_a_flag_stays_when_the_text_changes(view: ConventionsView, library: Library) -> None:
    """The doubt may be about what did not change."""
    item = _one(library, "La interfaz")
    readings.mark(library.conventions, [item], True, readings.DOUBTFUL)
    path = library.root / item.page
    text = path.read_text(encoding="utf-8").replace("en `código`.", "en `código`, sin `.ui`.")
    path.write_text(text, encoding="utf-8", newline="\n")
    view.refresh()
    assert view._flags[readings.DOUBTFUL] == {
        _one(conventions.read(library.root), "La interfaz").key
    }


# --- what is alike ---


def test_the_same_in_two_pages_is_alike(library: Library) -> None:
    """Both name each other, and nothing else is like them."""
    overlaps = Overlaps(library.conventions)
    web, flutter = (_one(library, "Las llamadas", page) for page in ("web.md", "flutter.md"))
    assert overlaps.of(web) == [flutter]
    assert overlaps.of(flutter) == [web]
    assert overlaps.of(_one(library, "Exacta")) == []


def test_a_reference_is_not_a_repeat(library: Library) -> None:
    """The one that links to the other page already says so."""
    path = library.root / "plataformas/web.md"
    text = path.read_text(encoding="utf-8").replace("biblioteca.", "biblioteca ([f](flutter.md)).")
    path.write_text(text, encoding="utf-8", newline="\n")
    changed = conventions.read(library.root)
    assert Overlaps(changed.conventions).of(_one(changed, "Las llamadas", "web.md")) == []


def test_the_alike_ones_filter_and_link(view: ConventionsView, library: Library) -> None:
    """The context leads to the other one, alone or side by side."""
    view.state.setCurrentIndex(view.state.findData("alike"))
    view._apply_filter()
    assert {c.page for c in view.model.visible()} == {
        "plataformas/web.md",
        "plataformas/flutter.md",
    }
    web, flutter = (_one(library, "Las llamadas", page) for page in ("web.md", "flutter.md"))
    view._read_one(web)
    at = library.conventions.index(flutter)
    assert f"beside:{at}" in view.context.document().toMarkdown()
    view._follow(QUrl(f"beside:{at}"))
    assert view.stack.currentWidget() is view.compare
    assert view.compare.pages[1].currentData() == flutter.page
    view.compare.back_btn.click()
    view._follow(QUrl(f"read:{at}"))
    assert view.current == flutter


# --- side by side ---


def test_it_opens_on_the_same_section_of_another_page(
    view: ConventionsView, library: Library
) -> None:
    """What both say alike is marked on both sides."""
    view._read_one(_one(library, "Las llamadas", "web.md"))
    view.compare_btn.click()
    compare = view.compare
    assert [combo.currentData() for combo in compare.pages] == [
        "plataformas/web.md",
        "plataformas/flutter.md",
    ]
    assert [combo.currentData() for combo in compare.sections] == ["Llamadas", "Llamadas"]
    assert all("≈" in text.toPlainText() for text in compare.texts)
    compare.pages[1].setCurrentIndex(compare.pages[1].findData("plataformas/qt.md"))
    compare._on_page(1)
    assert not any("≈" in text.toPlainText() for text in compare.texts)


def test_a_link_of_a_side_goes_to_the_reader(view: ConventionsView, library: Library) -> None:
    """From the page of its side, not from the one being read."""
    view._read_one(_one(library, "Las llamadas", "web.md"))
    view.compare_btn.click()
    view.compare.followed.emit("plataformas/qt.md", "python.md#tipos")
    assert view.stack.currentIndex() == 0
    assert view.current == _one(library, "Todo lleva")
