"""The brand's tab holds the machine buttons, apart from the repos."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel
from pytestqt.qtbot import QtBot

from app.services import project_store
from app.services.catalog import load_catalog
from app.services.registry import registry
from app.services.tasks import bind_all
from app.windows.main_window import MainWindow


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Iterator[MainWindow]:
    """Open the window with nothing of the user."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    QSettings().clear()
    load_catalog()
    bind_all()
    opened = MainWindow()
    qtbot.addWidget(opened)
    yield opened
    opened.close()


def _machine() -> set[str]:
    return {cap.id for cap in registry.get_all() if cap.is_machine_wide}


def _menus(window: MainWindow) -> set[str]:
    """Return the buttons the menus carry now."""
    menu = window.action_menu
    assert menu._applicable is not None
    return menu._applicable


def test_without_repos_the_brand_is_selected(window: MainWindow) -> None:
    """The window opens on the brand's tab, with the machine buttons."""
    assert window.project_tabs.brand.is_active
    assert window.current_workspace is window.brand_workspace
    assert _menus(window) == _machine()
    assert window.action_search._applicable == _machine()


def test_a_repo_tab_leaves_the_machine_buttons_out(window: MainWindow, tmp_path: Path) -> None:
    """The menus of a repo carry no machine button; the search does."""
    repo = tmp_path / "repo"
    repo.mkdir()
    window.project_tabs.open_path(str(repo))
    assert not window.project_tabs.brand.is_active
    assert not _menus(window) & _machine()
    offered = window.action_search._applicable
    assert offered is not None
    assert _machine() <= offered


def test_a_machine_button_opens_in_the_brand_tab(window: MainWindow, tmp_path: Path) -> None:
    """Asked from a repo, it selects the brand and opens there."""
    repo = tmp_path / "repo"
    repo.mkdir()
    window.project_tabs.open_path(str(repo))
    repo_workspace = window.current_workspace
    window._on_action_requested("create_avd")
    assert window.project_tabs.brand.is_active
    assert window.current_workspace is window.brand_workspace
    assert [p.capability.id for p in window.brand_workspace._params.values()] == ["create_avd"]
    assert not repo_workspace._params


def test_the_brand_has_no_repo_sections(window: MainWindow) -> None:
    """No repo form and no guards."""
    brand = window.brand_workspace
    assert brand.env_panel is None
    assert brand.security_panel is None
    assert brand.protection() is None


def test_the_brand_comes_back_selected(qtbot: QtBot, window: MainWindow, tmp_path: Path) -> None:
    """With a repo open, the brand chosen last opens selected."""
    repo = tmp_path / "repo"
    repo.mkdir()
    window.project_tabs.open_path(str(repo))
    window.project_tabs.select_brand()
    assert project_store.load_active() == ""
    again = MainWindow()
    qtbot.addWidget(again)
    assert again.project_tabs.brand.is_active
    again.close()


def test_the_repos_open_after_the_window_shows(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    """Deferred, the repos open once the window paints.

    Until then the body says so; then only the active repo's workspace
    builds, and another's on selecting it.
    """
    first, second = tmp_path / "first", tmp_path / "second"
    for repo in (first, second):
        repo.mkdir()
        window.project_tabs.open_path(str(repo))
    again = MainWindow(defer_repos=True)
    qtbot.addWidget(again)
    assert not again.project_tabs.tabs
    waiting = again.workspace_stack.currentWidget()
    assert isinstance(waiting, QLabel)
    assert waiting.text() == "Abriendo repos…"
    again.show()
    qtbot.waitUntil(lambda: len(again.project_tabs.tabs) == 2)
    assert again.project_tabs.active_project is not None
    active = project_store.identity(again.project_tabs.active_project.path)
    assert active == project_store.identity(str(second))
    assert list(again.workspaces) == [active]
    again.project_tabs.select_tab(again.project_tabs.tabs[0])
    assert len(again.workspaces) == 2
    again.close()


def test_the_keyboard_selects_it_and_opens_the_window_menu(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    """Space selects the brand; the menu key asks for its menu."""
    repo = tmp_path / "repo"
    repo.mkdir()
    window.project_tabs.open_path(str(repo))
    brand = window.project_tabs.brand
    QTest.keyClick(brand, Qt.Key.Key_Space)
    assert brand.is_active
    with qtbot.waitSignal(brand.menu_requested, timeout=1000):
        point = QPoint(4, 4)
        event = QContextMenuEvent(
            QContextMenuEvent.Reason.Keyboard, point, brand.mapToGlobal(point)
        )
        QApplication.sendEvent(brand, event)
