"""The main window."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any, override

from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QCloseEvent,
    QIcon,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QResizeEvent,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.services import (
    dev_credentials,
    envfile,
    favorites,
    palettes,
    params_store,
    project_store,
    readiness,
    repo_logo,
    section_visibility,
    vault,
)
from app.services.backup_schedule import BackupSchedule
from app.services.catalog import applicable_ids
from app.services.envfile import Config
from app.services.palettes import NEUTRAL, Palette
from app.services.projects import Project
from app.services.registry import Capability, registry
from app.services.repo_logo import RepoLogo
from app.services.vault import VaultError
from app.theme import Fonts
from app.widgets.action_menu_bar import ActionMenuBar
from app.widgets.action_search import ActionSearch
from app.widgets.locked_view import LockedView
from app.widgets.project_tab_bar import ProjectTabBar
from app.widgets.tab_panel import TabPanel
from app.widgets.title_bar import TitleBar
from app.widgets.window_menu import WindowMenu
from app.widgets.workspace_status_bar import WorkspaceStatusBar

# How long to wait before recounting which actions are ready. Short: the
# time a burst of typing takes to stop, and what is recomputed is
# nothing looked at while typing (the ▶ of the search's rows).
_READINESS_MS = 200

# The window's size and position, and the state of its bars.
_GEOMETRY_KEY = "main_window/geometry"
_STATE_KEY = "main_window/state"


class _EdgeGrip(QWidget):
    """An invisible strip over an edge or corner of the window.

    It resizes with `startSystemResize`. It goes over the content
    instead of leaving a margin of its own, so the title bar touches the
    edge.
    """

    THICKNESS = 5
    CORNER = 10

    def __init__(self, window: QWidget, edges: Qt.Edge, cursor: Qt.CursorShape) -> None:
        super().__init__(window)
        self._edges = edges
        self.setCursor(cursor)

    def place(self, w: int, h: int) -> None:
        t, c = self.THICKNESS, self.CORNER
        e = self._edges
        left, right = bool(e & Qt.Edge.LeftEdge), bool(e & Qt.Edge.RightEdge)
        top, bottom = bool(e & Qt.Edge.TopEdge), bool(e & Qt.Edge.BottomEdge)
        if (left or right) and (top or bottom):
            self.setGeometry(0 if left else w - c, 0 if top else h - c, c, c)
        elif left or right:
            self.setGeometry(0 if left else w - t, c, t, h - 2 * c)
        else:
            self.setGeometry(c, 0 if top else h - t, w - 2 * c, t)
        self.raise_()

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        handle = self.window().windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle is not None:
            handle.startSystemResize(self._edges)


class _WindowFrame(QWidget):
    """The window's content: its background and its outline.

    The outline goes in Highlight while the window is active and in
    Dark without focus, and not at all maximized (`outline`).
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build it with the outline."""
        super().__init__(parent)
        self.outline = True

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        colors = self.palette()
        p = QPainter(self)
        p.fillRect(self.rect(), colors.color(QPalette.ColorRole.Window))
        if self.outline:
            role = (
                QPalette.ColorRole.Highlight if self.isActiveWindow() else QPalette.ColorRole.Dark
            )
            p.setPen(colors.color(role))
            p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        p.end()


def _lines(widgets: list[QWidget]) -> list[QWidget]:
    """Return siblings as one reads them: by lines, then rightward.

    A line gathers the siblings whose middle falls within the height of
    its first one: a short button centered beside a tall field reads
    with it, and a column of sections goes one below the other.
    """
    ordered: list[QWidget] = []
    pending = sorted(widgets, key=lambda w: (w.y(), w.x()))
    while pending:
        first, rest = pending[0], pending[1:]
        top, bottom = first.y(), first.y() + first.height()
        line = [first, *(w for w in rest if top <= w.y() + w.height() // 2 < bottom)]
        ordered += sorted(line, key=lambda w: (w.x(), w.y()))
        pending = [w for w in rest if w not in line]
    return ordered


def _reading(widget: QWidget) -> Iterator[QWidget]:
    """Yield the visible descendants of `widget` in reading order.

    Each one before its children: a band of the window, then what is in
    it.
    """
    children = [
        c
        for c in widget.children()
        if isinstance(c, QWidget) and c.isVisible() and not c.isWindow()
    ]
    for child in _lines(children):
        yield child
        yield from _reading(child)


def _proxied(widget: QWidget) -> QWidget:
    """Return the widget that takes the focus given to `widget`."""
    while (proxy := widget.focusProxy()) is not None:
        widget = proxy
    return widget


class _Opening(QLabel):
    """What the body says while the repos open: «Abriendo repos…».

    `painted` comes once, after its first paint: the window is on screen
    and the repos can build, which blocks for a second or so.
    """

    painted = Signal()

    def __init__(self) -> None:
        """Build it centered, in the hint's color."""
        super().__init__(QCoreApplication.translate("MainWindow", "Abriendo repos…"))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFont(theme.font(Fonts.SIZE_SM))
        theme.HINT.on(NEUTRAL).dress(self)
        self._fired = False

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint it and, the first time, say so after this pass."""
        super().paintEvent(event)
        if not self._fired:
            self._fired = True
            QTimer.singleShot(0, self.painted.emit)


def _machine_ids() -> set[str]:
    """Return the machine buttons: the brand's tab's (ADR-0107)."""
    return {cap.id for cap in registry.get_all() if cap.is_machine_wide}


def _tools_of(ids: set[str]) -> set[str]:
    """Return the tools of this machine those buttons run."""
    return {tool for cap in registry.get_all() if cap.id in ids for tool in cap.tools}


class MainWindow(QMainWindow):
    """The main window: repos (level 1) › runs (level 2) › views."""

    def __init__(self, *, check_tools: bool = False, defer_repos: bool = False) -> None:
        """Build the window and open the saved repos.

        With `check_tools`, entering a tab runs once the tools its
        buttons use (`WorkspaceStatusBar.show_tools`). With
        `defer_repos`, the repos open after the window first paints,
        and until then the body says «Abriendo repos…». `main.py` asks
        for both; the tests, for neither.
        """
        super().__init__()
        self._check_tools = check_tools
        self.setWindowTitle("Consola")
        self.setWindowIcon(QIcon(":/icon.png"))
        self.resize(1500, 950)
        # No system frame: the brand and repo tabs share a row with
        # minimize, maximize and close (`widgets/title_bar.py`). The
        # price is supplying the drag and the edge resizing ourselves:
        # `_EdgeGrip`, resting on `startSystemMove/Resize` so Windows
        # keeps giving its side snapping.
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)

        # It gathers in one pass the requests for recounting the
        # search's ▶ (`_refresh_readiness`).
        self._readiness_timer = QTimer(self)
        self._readiness_timer.setSingleShot(True)
        self._readiness_timer.setInterval(_READINESS_MS)
        self._readiness_timer.timeout.connect(self._do_refresh_readiness)

        # Menu bar: the whole action catalog, taking no width. With the
        # search on the same row, it emits the same signals and falls on
        # the same handlers. It is not the window's `menuBar()`, which
        # would sit above the title bar, which has to stay on top for
        # the window buttons: it is one more strip in the central
        # layout.
        self.action_menu = ActionMenuBar(self)

        self.central_widget = _WindowFrame()
        # With no repo chosen yet: the theme without a repo.
        # `_apply_palette` repaints it as soon as one is active.
        self.pal = NEUTRAL
        theme.WINDOW.on(self.pal).dress(self.central_widget, fill=False)
        self.setCentralWidget(self.central_widget)

        self.main_layout = QVBoxLayout(self.central_widget)
        # Only the outline border's pixel: the content touches the
        # window's edge. Maximized it is 0 (`changeEvent`).
        self.main_layout.setContentsMargins(1, 1, 1, 1)
        self.main_layout.setSpacing(0)

        # --- Level 1: title bar with the repo tabs ---
        #
        # Like a browser: brand, tabs and window buttons on the top
        # edge. An open repo is the context of all that shows below,
        # like a browser's tab, and the window saves a whole row of
        # height.
        self.project_tabs = ProjectTabBar()

        self.title_bar = TitleBar(self.project_tabs)
        self.title_bar.minimize_requested.connect(self.showMinimized)
        self.title_bar.maximize_requested.connect(self._toggle_maximized)
        self.title_bar.close_requested.connect(self.close)
        # The menu that moves and resizes the window with the keys: the
        # window has no system frame, and the system menu Qt shows on
        # Alt+Space does not move it. The brand opens it.
        self.window_menu = WindowMenu(self)
        self.project_tabs.brand.menu_requested.connect(self.window_menu.open)
        self.main_layout.addWidget(self.title_bar)

        # --- Level 2: menu bar and search ---
        self.main_layout.addWidget(self._build_menu_row())

        # --- Body: the active tab's workspace ---
        self.workspace_stack = QStackedWidget()
        # Indexed by the repo's normalized path, not the object's
        # identity: CPython reuses a freed one's address, so removing a
        # repo and adding another could give the new one the old
        # workspace. The path is a repo's real identity, the same its
        # parameters and `.consola/config.env` save under.
        self.workspaces: dict[str, TabPanel] = {}
        # The brand's tab: the machine buttons, which belong to no repo
        # (ADR-0107). It is also what shows with no repo open: there is
        # no factory list of repos (`services/projects.py`).
        self.brand_workspace = TabPanel(None)
        self.brand_workspace.add_requested.connect(self.project_tabs._pick_repo)
        self.workspace_stack.addWidget(self.brand_workspace)

        self.main_layout.addWidget(self.workspace_stack, 1)

        # --- status bar: only one, across the whole window ---
        #
        # It lives here and not in each TabPanel so it reaches edge to
        # edge. It reflects the active repo and refreshes when a machine
        # task touches the environment (`TabPanel.machine_changed`).
        self.status_bar = WorkspaceStatusBar(NEUTRAL)
        self.status_bar.padlock_clicked.connect(self._on_padlock_clicked)
        self.status_bar.vps_memory.connect(self._on_vps_memory)
        self.status_bar.backup_clicked.connect(self._on_backup_clicked)
        self.main_layout.addWidget(self.status_bar)

        # The backups of «Solo con Consola abierta»: `main.py` starts
        # it. The log of each one that failed, by its repo's folder.
        self.backup_schedule = BackupSchedule(
            lambda: [tab.project for tab in self.project_tabs.tabs], self
        )
        self.backup_schedule.failed.connect(self._on_backup_failed)
        self.backup_schedule.succeeded.connect(self._on_backup_kept)
        self._backup_logs: dict[str, list[tuple[str, str]]] = {}

        # Over all the content, so they are created last.
        edge = Qt.Edge
        cursor_shape = Qt.CursorShape
        self._grips = [
            _EdgeGrip(self, edges, cursor)
            for edges, cursor in (
                (edge.LeftEdge, cursor_shape.SizeHorCursor),
                (edge.RightEdge, cursor_shape.SizeHorCursor),
                (edge.TopEdge, cursor_shape.SizeVerCursor),
                (edge.BottomEdge, cursor_shape.SizeVerCursor),
                (edge.LeftEdge | edge.TopEdge, cursor_shape.SizeFDiagCursor),
                (edge.RightEdge | edge.BottomEdge, cursor_shape.SizeFDiagCursor),
                (edge.RightEdge | edge.TopEdge, cursor_shape.SizeBDiagCursor),
                (edge.LeftEdge | edge.BottomEdge, cursor_shape.SizeBDiagCursor),
            )
        ]

        # --- Connections ---
        self._connect(self.brand_workspace)
        self.project_tabs.brand_selected.connect(self._on_brand_selected)
        self.project_tabs.project_selected.connect(self._on_project_selected)
        self.project_tabs.project_added.connect(self._on_project_added)
        self.project_tabs.project_removed.connect(self._on_project_removed)
        self.project_tabs.project_retinted.connect(self._on_project_retinted)

        self.action_menu.action_requested.connect(self._on_action_requested)
        self.action_menu.only_favorites_toggled.connect(self._on_only_favorites)
        self.action_menu.section_toggled.connect(self._on_section_toggled)

        self.action_search.action_requested.connect(self._on_action_requested)
        self.action_search.run_requested.connect(self._on_run_requested)

        # Favorites: three surfaces for one set, the search row's
        # stripe, the star next to Run and the menus' pruning. Whoever
        # marks saves it, and from here the rest are told.
        self.action_search.favorites_changed.connect(self._on_favorites_changed)
        self._on_only_favorites(favorites.only_favorites(), save=False)

        self._install_shortcuts()
        self._restore_layout()

        # Only the active repo's workspace builds, when its tab is
        # selected; each other repo's builds the first time its tab is
        # (`_ensure_workspace`). Building all of them, with their saved
        # tabs, was most of the startup.
        if defer_repos:
            opening = _Opening()
            self.workspace_stack.addWidget(opening)
            self.workspace_stack.setCurrentWidget(opening)
            opening.painted.connect(self._open_repos)
        else:
            self._open_repos()

    @Slot()
    def _open_repos(self) -> None:
        """Put the saved repos on the bar and select the saved one."""
        self.project_tabs.load_projects(project_store.load())
        for opening in self.workspace_stack.findChildren(_Opening):
            self.workspace_stack.removeWidget(opening)
            opening.deleteLater()
        if vault.CONNECTED:
            dev_credentials.start(tab.project.path for tab in self.project_tabs.tabs)

    @override
    def focusNextPrevChild(self, next: bool) -> bool:
        """Move the focus of Tab as one reads: by bands, then by lines.

        Qt's focus chain follows the order of creation, and the panels
        and tabs are built in another order than they are shown: Tab
        jumped from the search to the right column, to the tabs and
        back. Qt has the window decide where the focus of its children
        goes, here (WCAG 2.4.3).
        """
        current = QApplication.focusWidget()
        order: list[QWidget] = []
        for widget in _reading(self):
            tabbable = widget.isEnabled() and bool(widget.focusPolicy() & Qt.FocusPolicy.TabFocus)
            target = _proxied(widget)
            if (tabbable or widget is current) and target not in order:
                order.append(target)
        if not order:
            return False
        index = order.index(current) if current in order else -1
        step = 1 if next else -1
        reason = Qt.FocusReason.TabFocusReason if next else Qt.FocusReason.BacktabFocusReason
        order[(index + step) % len(order)].setFocus(reason)
        return True

    def _restore_layout(self) -> None:
        # The size, position and state of the last close. The first time
        # nothing is saved, and the window keeps its default size.
        settings = QSettings()
        geometry = settings.value(_GEOMETRY_KEY)
        if geometry is not None:
            self.restoreGeometry(geometry)
        state = settings.value(_STATE_KEY)
        if state is not None:
            self.restoreState(state)

    # --- menu row ---
    def _build_menu_row(self) -> QFrame:
        """Build the action menus and the search.

        «Solo favoritos» is in the bar's Ver menu
        (`widgets/action_menu_bar.py`).
        """
        row = QFrame()
        self.menu_row = row
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 14, 0)
        lay.setSpacing(0)

        lay.addWidget(self.action_menu, 1)

        # Search: the list of matches falls from this row
        # (`widgets/action_search.py`).
        self.action_search = ActionSearch()
        lay.addWidget(self.action_search, 0, Qt.AlignmentFlag.AlignVCenter)
        return row

    # --- shortcuts ---
    def _install_shortcuts(self) -> None:
        """Set the window's shortcuts; none hangs from a menu item."""
        QShortcut(QKeySequence("Ctrl+Tab"), self).activated.connect(lambda: self._cycle(1))
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self).activated.connect(lambda: self._cycle(-1))
        QShortcut(QKeySequence("Ctrl+T"), self).activated.connect(self.project_tabs._pick_repo)
        QShortcut(QKeySequence("Ctrl+0"), self).activated.connect(self.project_tabs.select_brand)
        QShortcut(QKeySequence("Ctrl+L"), self).activated.connect(
            lambda: self.action_search.box.setFocus()
        )
        # The keypad's Enter is another key: each runs with both.
        for keys, slot in (
            (("Ctrl+Return", "Ctrl+Enter"), lambda: self._press_run(dry_run=False)),
            (("Ctrl+Shift+Return", "Ctrl+Shift+Enter"), lambda: self._press_run(dry_run=True)),
            (("Ctrl+PgDown",), lambda: self._cycle_tab(1)),
            (("Ctrl+PgUp",), lambda: self._cycle_tab(-1)),
        ):
            shortcut = QShortcut(self)
            shortcut.setKeys([QKeySequence(k) for k in keys])
            shortcut.activated.connect(slot)
        # By position on pressing: reordering tabs renumbers by itself.
        for i in range(9):
            QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self).activated.connect(
                lambda i=i: self._select_nth(i)
            )

    def _press_run(self, *, dry_run: bool) -> None:
        # Press Run or Simulacro in the active workspace's active tab.
        if not self._locked:
            self.current_workspace.press_run(dry_run=dry_run)

    def _cycle_tab(self, step: int) -> None:
        # Go to the next or previous action tab of the active workspace.
        if not self._locked:
            self.current_workspace.cycle_tab(step)

    def _select_nth(self, i: int) -> None:
        tabs = self.project_tabs.tabs
        if i < len(tabs):
            self.project_tabs.select_tab(tabs[i])

    def _cycle(self, delta: int) -> None:
        # The brand's tab is the first of the row.
        tabs = self.project_tabs.tabs
        current = self.project_tabs._active
        i = 0 if current is None else tabs.index(current) + 1
        n = (i + delta) % (len(tabs) + 1)
        if n == 0:
            self.project_tabs.select_brand()
        else:
            self.project_tabs.select_tab(tabs[n - 1])

    # --- workspaces ---
    def _connect(self, workspace: TabPanel) -> None:
        """Listen to what each workspace tells, the brand's included."""
        workspace.params_changed.connect(self._on_params_changed)
        workspace.machine_changed.connect(self.status_bar.refresh_tools)
        workspace.runners_changed.connect(self.status_bar.refresh_runners)
        workspace.favorite_changed.connect(self._on_favorites_changed)
        workspace.sections_changed.connect(self._on_sections_changed)
        workspace.machine_saved.connect(self._on_machine_saved)
        workspace.repo_ready.connect(self.project_tabs.open_path)

    def _ensure_workspace(self, project: Project) -> TabPanel:
        key = project_store.identity(project.path)
        workspace = self.workspaces.get(key)
        if workspace is None:
            workspace = TabPanel(project)
            self._connect(workspace)
            workspace.config_saved.connect(self._on_env_saved)

            def on_protection(_state: dict[str, Any], w: TabPanel = workspace) -> None:
                self._on_protection_changed(w)

            def on_logo(logo: RepoLogo, p: str = project.path) -> None:
                self._on_logo_changed(p, logo)

            workspace.protection_changed.connect(on_protection)
            workspace.logo_changed.connect(on_logo)
            self.workspaces[key] = workspace
            self.workspace_stack.addWidget(workspace)
        return workspace

    @property
    def _locked(self) -> LockedView | None:
        """Return what shows instead of a workspace, if it does."""
        w = self.workspace_stack.currentWidget()
        return w if isinstance(w, LockedView) else None

    def _lock_error(self, project: Project) -> VaultError | None:
        """Return why the repo's configuration does not open, or None.

        Also with no file yet, if there is no key to save one with.
        """
        try:
            vault.key()
            envfile.config_text(project.path)
        except VaultError as error:
            return error
        return None

    def _show_locked(self, project: Project, error: VaultError) -> None:
        """Show why the repo does not open, in place of its workspace.

        One already built goes: a task of it would run, and its form
        would save, over what cannot be read.
        """
        workspace = self.workspaces.pop(project_store.identity(project.path), None)
        if workspace is not None:
            workspace.shutdown()
            self.workspace_stack.removeWidget(workspace)
            workspace.deleteLater()
        view = LockedView(project, error)
        view.changed.connect(self._on_lock_changed)
        self._drop_locked()
        self.workspace_stack.addWidget(view)
        self.workspace_stack.setCurrentWidget(view)
        self.action_menu.set_applicable(set())
        self.action_search.set_applicable(_machine_ids())
        self._refresh_readiness()
        self._apply_palette(palettes.get(project.theme))
        self.status_bar.clear()
        self.status_bar.set_vps(None)
        self.status_bar.set_runners(Path(project.path))
        self.setWindowTitle(
            QCoreApplication.translate("MainWindow", "Consola — {0}").format(project.name)
        )

    def _drop_locked(self) -> None:
        """Take away the view of a repo that did not open."""
        for view in self.workspace_stack.findChildren(LockedView):
            self.workspace_stack.removeWidget(view)
            view.deleteLater()

    @Slot()
    def _on_lock_changed(self) -> None:
        """Look again at the repo that did not open.

        With the key there, each repo's logo can be read, and its
        development credentials written.
        """
        project = self.project_tabs.active_project
        if project is None:
            return
        self._on_project_selected(project)
        for tab in self.project_tabs.tabs:
            tab.set_logo(repo_logo.resolve(tab.project.path))
        dev_credentials.start(tab.project.path for tab in self.project_tabs.tabs)

    def _all_workspaces(self) -> list[TabPanel]:
        """Return the brand's workspace and every repo's."""
        return [self.brand_workspace, *self.workspaces.values()]

    @property
    def current_workspace(self) -> TabPanel:
        """Return the workspace of the active tab, repo or brand."""
        w = self.workspace_stack.currentWidget()
        if not isinstance(w, TabPanel):
            raise RuntimeError("the workspace stack shows no workspace")
        return w

    def _repo_workspace(self) -> TabPanel | None:
        """Return the active repo's workspace; None on the brand's."""
        project = self.project_tabs.active_project
        if project is None:
            return None
        return self.workspaces.get(project_store.identity(project.path))

    # --- frameless window: move, maximize, resize ---
    @Slot()
    def _toggle_maximized(self) -> None:
        self.showNormal() if self.isMaximized() else self.showMaximized()

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        for grip in self._grips:
            grip.place(self.width(), self.height())

    @override
    def changeEvent(self, event: QEvent) -> None:
        """Maximized, the window hits the screen's edges.

        So no grip, no maximize glyph and no outline border.
        """
        if event.type() == QEvent.Type.WindowStateChange:
            maximized = self.isMaximized()
            self.title_bar.set_maximized(maximized)
            m = 0 if maximized else 1
            self.main_layout.setContentsMargins(m, m, m, m)
            for grip in self._grips:
                grip.setVisible(not maximized)
            self._apply_window_border()
        elif event.type() == QEvent.Type.ActivationChange:
            self._apply_window_border()
        super().changeEvent(event)

    def _apply_window_border(self) -> None:
        """Paint the window's outline, since the system draws none.

        Without a system frame, Windows draws no silhouette for the
        window: without this, restored, it blends with a dark desktop.
        The border takes the active repo's color, set by
        `_apply_accent`, the same source as the title bar's background,
        and only while the window has focus, as Windows does with its
        own frame. Without focus it paints in `border`, the tinted
        separator the rest of the window uses, and does not disappear:
        so the content does not shift a pixel on activating. Maximized
        it is not needed.
        """
        theme.WINDOW.on(self.pal).dress(self.central_widget, fill=False)
        self.central_widget.outline = not self.isMaximized()
        self.central_widget.update()

    # --- the active repo's palette ---
    def _apply_palette(self, pal: Palette) -> None:
        """Apply the repo's palette to what lives outside its workspace.

        The title bar, the menu row and its open menus, the search, the
        status bar and the window's outline
        (`_apply_window_border`).
        """
        self.pal = pal
        self.title_bar.set_palette(pal)
        self.action_menu.set_palette(pal)
        self.action_search.set_palette(pal)
        self.status_bar.set_palette(pal)
        theme.MENU_BAR.on(pal).band(self.menu_row, "bottom")
        self._apply_window_border()

    # --- favorites ---
    @Slot(bool)
    def _on_only_favorites(self, value: bool, save: bool = True) -> None:
        """React to «Solo favoritos» of the Ver menu: it prunes menus.

        The search does not obey it: it always searches all actions.
        """
        if save:
            favorites.set_only_favorites(value)
        self.action_menu.set_only_favorites(value)
        self.action_menu.set_favorites(favorites.favorite_ids())

    @Slot()
    def _on_favorites_changed(self, *_args) -> None:
        """React to a favorite marked on any surface.

        The others catch up.

        Whoever marked it already saved.
        """
        ids = favorites.favorite_ids()
        self.action_menu.set_favorites(ids)
        self.action_search.set_favorites(ids)
        for workspace in self._all_workspaces():
            workspace.refresh_favorite_stars()

    # --- reactions ---
    @Slot(object)
    def _on_project_added(self, project: Project) -> None:
        self._on_project_selected(project)
        if vault.CONNECTED:
            dev_credentials.start([project.path])

    @Slot(object)
    def _on_project_retinted(self, project: Project) -> None:
        """React to a repo choosing another color from its tab's menu.

        Its workspace repaints even if not active: the neighbor cannot
        keep the old color's backgrounds waiting to be looked at.
        """
        workspace = self.workspaces.get(project_store.identity(project.path))
        pal = palettes.get(project.theme)
        if workspace is not None:
            workspace.set_palette(pal)
        locked = self._locked
        if locked is not None:
            if locked.project.path == project.path:
                locked.set_palette(pal)
                self._apply_palette(pal)
        elif workspace is not None and workspace is self.current_workspace:
            self._apply_palette(pal)
            self._refresh_protection(workspace)

    @Slot(object)
    def _on_project_removed(self, project: Project) -> None:
        workspace = self.workspaces.pop(project_store.identity(project.path), None)
        if workspace is not None:
            self.workspace_stack.removeWidget(workspace)
            workspace.deleteLater()
        self._on_backup_kept(project)
        # What was chosen in its panels will not be looked at again this
        # session: what is pending goes down to the repo and the cache
        # is released.
        params_store.forget(project.path)
        if vault.CONNECTED:
            dev_credentials.leave([project.path])

    @override
    def closeEvent(self, event: QCloseEvent) -> None:
        """Save what is pending and stop live tasks.

        Parameters write in half-second bursts
        (`services/params_store.py`): on closing, pending writes go
        down, or the last change is lost by checking a box and closing
        right away.

        It also saves the window's size, position and state, which
        `_restore_layout` reads on the next start, and stops live tasks
        of all repos: without this an SSH tunnel or a backend stayed
        running without Consola.
        """
        params_store.flush()
        settings = QSettings()
        settings.setValue(_GEOMETRY_KEY, self.saveGeometry())
        settings.setValue(_STATE_KEY, self.saveState())
        self.backup_schedule.shutdown()
        for workspace in self._all_workspaces():
            workspace.shutdown()
        self.status_bar.shutdown()
        if vault.CONNECTED:
            # Once its tasks stopped: they read them.
            dev_credentials.stop(tab.project.path for tab in self.project_tabs.tabs)
        super().closeEvent(event)

    @Slot()
    def _on_brand_selected(self) -> None:
        """Show the brand's tab: only the machine buttons (ADR-0107)."""
        self.workspace_stack.setCurrentWidget(self.brand_workspace)
        self._drop_locked()
        machine = _machine_ids()
        self.action_menu.set_applicable(machine)
        self.action_search.set_applicable(machine)
        self.status_bar.show_tools(_tools_of(machine), check=self._check_tools)
        self._refresh_readiness()
        self._apply_palette(NEUTRAL)
        self.status_bar.clear()
        self.status_bar.set_runners(None)
        self.status_bar.set_local()
        self.brand_workspace.reload_active()
        self.setWindowTitle("Consola")

    @Slot(object)
    def _on_project_selected(self, project: Project) -> None:
        if vault.CONNECTED:
            error = self._lock_error(project)
            if error is not None:
                self._show_locked(project, error)
                return
            self._drop_locked()
        workspace = self._ensure_workspace(project)
        self.workspace_stack.setCurrentWidget(workspace)

        self._refresh_applicable(project)
        self._refresh_readiness()
        self._apply_palette(palettes.get(project.theme))
        self._refresh_protection(workspace)
        self.status_bar.set_vps(Config.for_project(project.path), root=Path(project.path))
        self.status_bar.set_runners(Path(project.path))
        workspace.reload_active()
        self.setWindowTitle(
            QCoreApplication.translate("MainWindow", "Consola — {0}").format(project.name)
        )

    def _refresh_protection(self, workspace: TabPanel) -> None:
        """Show what THAT workspace's repo protects right now.

        It is for the status bar's indicator. It reads the panel
        (`security_panel.state()`), the same source the guard consults
        when running (`TabPanel._guard`): the indicator cannot say
        one thing and the guard apply another.
        """
        state = workspace.protection()
        if state is None:
            self.status_bar.clear()
        else:
            self.status_bar.set_protection(state)

    def _on_protection_changed(self, workspace: TabPanel) -> None:
        if not self._locked and workspace is self.current_workspace:
            self._refresh_protection(workspace)

    @Slot(str)
    @Slot(object)
    def _on_vps_memory(self, memory: int | None) -> None:
        """Give the active repo's configuration the RAM of its VPS.

        The watermark of «Memoria de Valkey» is computed with it
        (`EnvPanel.set_vps_memory`).
        """
        workspace = self._repo_workspace()
        if workspace is not None and workspace.env_panel is not None:
            workspace.env_panel.set_vps_memory(memory)

    def _on_padlock_clicked(self, target_id: str) -> None:
        """Protect or unprotect that target of the active repo.

        It is a click on a padlock of the status bar (`ADR-0018` §4).
        The panel saves it and tells the bar, which redraws the padlock.
        """
        workspace = self._repo_workspace()
        if workspace is not None:
            workspace.toggle_protection(target_id)

    def _workspace_for(self, capability: Capability) -> TabPanel | None:
        """Return where a button opens.

        A machine button opens in the brand's tab, which it selects:
        the search finds it from a repo's tab too (ADR-0107). A repo
        button opens in the active repo's.
        """
        if capability.is_machine_wide:
            self.project_tabs.select_brand()
            return self.brand_workspace
        return self._repo_workspace()

    @Slot(str)
    def _on_action_requested(self, capability_id: str) -> None:
        """Open or focus the action's tab; the click does not run it.

        Running is pressing Run in the parameters panel.
        """
        capability = registry.get_capability(capability_id)
        workspace = None if capability is None else self._workspace_for(capability)
        if capability is not None and workspace is not None:
            workspace.open_tab(capability)

    @Slot(str)
    def _on_run_requested(self, capability_id: str) -> None:
        """Open the tab and run at once: the search's ▶ button."""
        capability = registry.get_capability(capability_id)
        workspace = None if capability is None else self._workspace_for(capability)
        if capability is not None and workspace is not None:
            workspace.quick_run(capability)

    @Slot(object, list)
    def _on_backup_failed(self, project: Project, lines: list[tuple[str, str]]) -> None:
        """Say it on the bar, and keep its log for the click."""
        self._backup_logs[project.path] = lines
        self.status_bar.set_backup(project, ok=False)

    @Slot(object)
    def _on_backup_kept(self, project: Project) -> None:
        self._backup_logs.pop(project.path, None)
        self.status_bar.set_backup(project, ok=True)

    @Slot(object)
    def _on_backup_clicked(self, project: Project) -> None:
        """Open the repo's «Respaldos del VPS» with why it failed."""
        capability = registry.get_capability("vps_backups")
        tab = self.project_tabs.find_tab(project.path)
        if capability is None or tab is None:
            return
        self.project_tabs.select_tab(tab)
        if self._locked:
            return
        console = self._ensure_workspace(project).open_tab(capability)
        for text, level in self._backup_logs.get(project.path, []):
            console.append_log(text, level)

    def _refresh_applicable(self, project: Project) -> None:
        """Set which actions make sense in the repo just chosen.

        It recomputes on changing tab and not at startup: what decides
        is what is inside THAT repo
        (`services/catalog.py::applicable_ids`), and two repos on the
        bar need not match. The menus leave out the machine buttons,
        which are the brand's tab's; the search offers them too, and
        opens them there (ADR-0107).
        """
        machine = _machine_ids()
        repo = applicable_ids(project.path) - machine
        self.action_menu.set_applicable(repo)
        self.action_search.set_applicable(repo | machine)
        # The status bar shows what the repo's buttons run, not the
        # machine buttons': those are the brand's tab's.
        self.status_bar.show_tools(_tools_of(repo), check=self._check_tools)

    def _refresh_readiness(self) -> None:
        """Recount which actions can run now on the active repo.

        The count lives in `services/readiness.py`; the ▶ of each search
        row shows it.

        It is requested, not done: the count walks the repo for all the
        actions and, among others, each keystroke of a text field fires
        it (`widgets/params_panel.py::_persist`,
        `widgets/env_panel.py`). Computed at once, a burst of typing
        queued a pass per key and letters appeared seconds later. The
        timer gathers the burst into one pass, as
        `services/params_store.py` does with writing to disk.
        """
        self._readiness_timer.start()

    @Slot()
    def _do_refresh_readiness(self) -> None:
        ready = readiness.ready_ids(self.project_tabs.active_project)
        self.action_search.set_ready(ready)

    @Slot(str, bool)
    def _on_section_toggled(self, section_id: str, visible: bool) -> None:
        """React to a section checked or unchecked in the Ver menu."""
        section_visibility.set_section_hidden(section_id, not visible)
        self._on_sections_changed()

    @Slot()
    def _on_sections_changed(self) -> None:
        """Section visibility is global.

        Chosen from one repo, it holds for all.
        """
        for workspace in self._all_workspaces():
            workspace.apply_section_visibility()

    @Slot()
    def _on_machine_saved(self) -> None:
        """Reread the machine keys in every workspace.

        They hold for every repo: each repo's machine section shows the
        new values, and its steps check against them.
        """
        for workspace in self._all_workspaces():
            workspace.reload_machine()
        self._refresh_readiness()

    @Slot()
    def _on_params_changed(self) -> None:
        """Recount: a step turned off or on changes the keys it claims.

        So the search's ▶ recomputes.
        """
        self._refresh_readiness()

    def _on_logo_changed(self, path: str, logo: RepoLogo) -> None:
        tab = self.project_tabs.find_tab(path)
        if tab is not None:
            tab.set_logo(logo)

    @Slot()
    def _on_env_saved(self, *_args) -> None:
        """React to saved configuration changing.

        There may be new actions ready to run without opening the tab,
        or some no longer ready, and the status bar asks the VPS only
        if the config now names another.
        """
        self._refresh_readiness()
        project = self.project_tabs.active_project
        if project is not None:
            self.status_bar.set_vps(
                Config.for_project(project.path), ask=False, root=Path(project.path)
            )
