"""The run tabs: closing several at once, and their width."""

import threading
from collections.abc import Iterable
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QWheelEvent
from PySide6.QtWidgets import QApplication, QMenu, QWidget
from pytestqt.qtbot import QtBot

from app.api import http
from app.services import axes_loader
from app.services.catalog import applicable_ids, load_catalog
from app.services.errors import TaskError
from app.services.registry import AxisDef, Capability, registry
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


def _open_many(workspace: TabPanel, count: int) -> None:
    """Open `count` tabs in all, from the catalog's buttons."""
    for capability in registry.get_all():
        if len(workspace.tabs) >= count:
            break
        workspace.open_tab(capability)


def _shown(workspace: TabPanel) -> list[int]:
    return [i for i, tab in enumerate(workspace.tabs) if not tab.isHidden()]


def _laid_out(workspace: TabPanel, indexes: Iterable[int]) -> bool:
    """Return whether those tabs have the width of their name."""
    return all(workspace.tabs[i].width() == workspace.tabs[i].sizeHint().width() for i in indexes)


def test_each_tab_is_as_wide_as_its_name(workspace: TabPanel, qtbot: QtBot) -> None:
    """While they fit, each tab takes the width of its name."""
    # The bold of the active one changes its width: waited for, not
    # timed, since under load the layout comes later.
    qtbot.waitUntil(lambda: _laid_out(workspace, range(len(workspace.tabs))), timeout=3000)
    assert not workspace.pager.isVisible()


def test_the_tabs_that_do_not_fit_hide(workspace: TabPanel, qtbot: QtBot) -> None:
    """Past the narrowest width, «N más» and ◂ ▸ or the wheel scroll."""
    _open_many(workspace, 20)
    qtbot.waitUntil(workspace.pager.isVisible, timeout=3000)
    # The bar lays out again with «N más» in it: waited for, not timed.
    qtbot.waitUntil(lambda: _laid_out(workspace, _shown(workspace)), timeout=3000)
    shown = _shown(workspace)
    hidden = len(workspace.tabs) - len(shown)
    assert hidden > 0
    assert workspace.more_label.text() == f"{hidden} más"
    # the last one opened is the active one, and it is in view
    assert shown[-1] == len(workspace.tabs) - 1
    assert not workspace.next_tabs_btn.isEnabled()

    workspace.prev_tabs_btn.click()
    # One tab back; how many fit depends on the width of each name.
    back = _shown(workspace)
    assert back == list(range(shown[0] - 1, shown[0] - 1 + len(back)))
    # the wheel up goes back too, down goes forward
    wheel = QWheelEvent(
        QPointF(5, 5),
        QPointF(5, 5),
        QPoint(0, 0),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(workspace.sub_bar, wheel)
    assert _shown(workspace) == shown

    # activating a hidden tab brings it into view
    workspace._activate(workspace.tabs[0])
    assert _shown(workspace)[0] == 0


def test_a_narrow_window_still_narrows(workspace: TabPanel, qtbot: QtBot) -> None:
    """The tabs never set the window's minimum width."""
    window = workspace.window()
    before = window.minimumSizeHint().width()
    _open_many(workspace, 20)
    assert window.minimumSizeHint().width() == before


def test_a_task_that_pushed_asks_the_runners_again(workspace: TabPanel, qtbot: QtBot) -> None:
    """After a push, the runs it starts may wait in GitHub's queue."""

    def task(ctx: object) -> None:
        del ctx

    def failing(ctx: object) -> None:
        raise TaskError("sonda")

    workspace.RUNS_DELAY = 10
    tab = workspace.tabs[0]
    asked: list[bool] = []
    workspace.runners_changed.connect(lambda: asked.append(True))
    for func in (failing, task):
        capability = Capability(
            id="sonda", name="Sonda", group="", kind="once", func=func, starts_runs=True
        )
        workspace._run_real(tab, workspace._consoles[tab], capability, {})
        qtbot.waitUntil(lambda: tab not in workspace._busy, timeout=10000)
        qtbot.wait(100)
        # only the one that ended well pushed
        assert asked == ([True] if func is task else [])


def _live(alone: bool, release: threading.Event, ran: list[str]) -> Capability:
    """Return a live button of two targets, whose task waits."""

    def task(ctx: object, target: str = "") -> None:
        del ctx
        ran.append(target)
        release.wait(10)

    return Capability(
        id="sonda",
        name="Sonda",
        group="",
        kind="live",
        func=task,
        alone=alone,
        fanout="target",
        axes=[AxisDef("target", ["web", "panel"], "checks", select="many")],
    )


def test_what_is_alone_runs_each_value_once(workspace: TabPanel, qtbot: QtBot) -> None:
    """Its running tab comes to the front; without it, another runs."""
    for alone in (True, False):
        release = threading.Event()
        ran: list[str] = []
        capability = _live(alone, release, ran)
        for values in (["web"], ["web", "panel"], ["web"]):
            tab, _view = workspace._open(capability)
            workspace._dispatch(tab, capability, {"variants": {"target": values}})
        qtbot.waitUntil(lambda: len(ran) == len(workspace._busy), timeout=5000)
        assert sorted(ran) == (["panel", "web"] if alone else ["panel", "web", "web", "web"])
        if alone:
            active = next(t for t in workspace.tabs if t.is_active)
            assert active.title == "Sonda web"
        release.set()
        qtbot.waitUntil(lambda: not workspace._busy, timeout=5000)
        for tab in [t for t in workspace.tabs if t.title.startswith("Sonda")]:
            workspace.close_tab(tab)


def test_the_search_does_not_run_twice_in_a_tab(workspace: TabPanel, qtbot: QtBot) -> None:
    """What runs in its tab, once or alone, is not run on top."""
    release = threading.Event()
    ran: list[str] = []
    for kind, alone in (("once", False), ("live", True)):
        release.clear()
        ran.clear()

        def task(ctx: object) -> None:
            del ctx
            ran.append("sonda")
            release.wait(10)

        capability = Capability(
            id=f"sonda_{kind}", name=f"Sonda {kind}", group="", kind=kind, func=task, alone=alone
        )
        tab, view = workspace._open(capability)
        workspace._dispatch(tab, capability, {})
        qtbot.waitUntil(lambda: bool(ran), timeout=5000)
        workspace.quick_run(capability)
        qtbot.wait(100)
        assert ran == ["sonda"]
        assert "Ya está corriendo." in view.console.toPlainText()
        release.set()
        qtbot.waitUntil(lambda: not workspace._busy, timeout=5000)


def test_a_tab_whose_parameters_fail_opens_and_says_why(
    workspace: TabPanel, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It can be chosen and closed, and its button tries again."""
    real = params_panel.for_project
    broken = [True]

    def for_project(cap: Capability, root: Path | str | None) -> Capability:
        if broken[0]:
            raise FileNotFoundError("pyproject.toml")
        return real(cap, root)

    monkeypatch.setattr(params_panel, "for_project", for_project)
    capability = Capability(id="sonda", name="Sonda", group="", kind="once")
    others = len(workspace.tabs)
    workspace.open_tab(capability)
    tab = workspace.tabs[-1]
    view = workspace._views[tab]
    assert tab.is_active
    assert workspace.content_area.currentWidget() is view
    assert "FileNotFoundError: pyproject.toml" in view.console.toPlainText()
    workspace._activate(workspace.tabs[0])
    qtbot.mouseClick(tab, Qt.MouseButton.LeftButton)
    assert workspace.content_area.currentWidget() is view

    broken[0] = False
    workspace.open_tab(capability)
    assert len(workspace.tabs) == others + 1
    again = workspace.tabs[-1]
    assert again.is_active
    assert again in workspace._params
    workspace.close_tab(again)
    assert len(workspace.tabs) == others
