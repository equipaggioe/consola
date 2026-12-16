"""Closing several run tabs at once from a tab's menu or the bar's."""

import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, QTimer
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QMenu, QWidget
from pytestqt.qtbot import QtBot

from app.api import http
from app.services import axes_loader
from app.services.catalog import applicable_ids, load_catalog
from app.services.registry import registry
from app.services.tasks import bind_all
from app.widgets import params_panel
from app.widgets.tab_panel import TabPanel
from app.windows.main_window import MainWindow


@pytest.fixture
def workspace(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TabPanel:
    """Return a repo's workspace with four run tabs open."""
    for variable in ("APPDATA", "LOCALAPPDATA", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(variable, str(tmp_path / variable.lower()))
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    monkeypatch.setattr(http, "_network", None)
    http.start()
    load_catalog()
    bind_all()
    window = MainWindow()
    qtbot.addWidget(window)
    window.resize(1400, 860)
    window.show()
    repo = tmp_path / "repo"
    repo.mkdir()
    window.project_tabs.open_path(str(repo))
    panel = window.current_workspace
    opened = [
        capability
        for capability_id in sorted(applicable_ids(str(repo)))
        if (capability := registry.get_capability(capability_id)) is not None
        and capability.kind != "destructive"
    ][:4]
    for capability in opened:
        panel.open_tab(capability)
    return panel


def _choose(text: str) -> None:
    """Trigger the item `text` of the open menu, as a click would."""
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, QMenu)
    action = next(a for a in menu.actions() if a.text() == text)
    action.trigger()
    menu.close()


def _right_click(tab: QWidget) -> None:
    point = QPoint(5, 5)
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, point, tab.mapToGlobal(point))
    QApplication.sendEvent(tab, event)


@pytest.mark.parametrize(("item", "left"), [("Cerrar todas", 0), ("Cerrar las demás", 1)])
def test_a_tab_menu_closes_what_it_says(
    workspace: TabPanel, qtbot: QtBot, item: str, left: int
) -> None:
    """The right click on a tab closes what its item says."""
    assert len(workspace.tabs) == 4
    QTimer.singleShot(200, lambda: _choose(item))
    _right_click(workspace.tabs[1])
    qtbot.wait(300)
    assert len(workspace.tabs) == left


def test_the_bar_menu_closes_them_all(workspace: TabPanel, qtbot: QtBot) -> None:
    """The right click on the bar, outside the tabs, closes them all."""
    bar = workspace.sub_bar
    QTimer.singleShot(200, lambda: _choose("Cerrar todas"))
    bar.customContextMenuRequested.emit(QPoint(bar.width() - 5, 5))
    qtbot.wait(300)
    assert workspace.tabs == []


def test_closing_a_tab_still_asking_its_catalog(
    workspace: TabPanel, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tab closed while the SDK lists its images does not end Consola.

    Its query thread was a child of the panel: closing destroyed it
    running, and Qt aborts the process.
    """
    release = threading.Event()

    def slow(*_args: object, **_kwargs: object) -> tuple[list[str], dict[str, str]]:
        release.wait(5)
        return [], {}

    monkeypatch.setattr(axes_loader, "queried_values", slow)
    capability = registry.get_capability("create_avd")
    assert capability is not None
    workspace.open_tab(capability)
    qtbot.waitUntil(lambda: bool(params_panel._RUNNING), timeout=3000)
    QTimer.singleShot(200, lambda: _choose("Cerrar todas"))
    _right_click(workspace.tabs[0])
    qtbot.wait(300)
    assert workspace.tabs == []
    release.set()
    qtbot.waitUntil(lambda: not params_panel._RUNNING, timeout=5000)
