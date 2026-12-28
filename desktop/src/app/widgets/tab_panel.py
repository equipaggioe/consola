"""The workspace of one repository, or of the machine buttons."""

from __future__ import annotations

import time
import traceback
from functools import partial
from pathlib import Path
from typing import Any, override

from PySide6.QtCore import (
    QCoreApplication,
    QEvent,
    QObject,
    QPoint,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QBrush,
    QContextMenuEvent,
    QEnterEvent,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpacerItem,
    QStackedLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.dialogs.blocked_dialog import BlockedDialog
from app.dialogs.reminder_dialog import ReminderDialog
from app.services import (
    android,
    context,
    layout_store,
    palettes,
    params_store,
    protection,
    repo_logo,
    section_visibility,
    settings,
)
from app.services.announce import announce
from app.services.catalog import SECRETS
from app.services.compliance import Row
from app.services.palettes import Palette
from app.services.projects import Project
from app.services.registry import Capability, registry
from app.services.section_visibility import title as section_title
from app.services.task_runner import TaskRunner
from app.theme import Colors, Fonts, Metrics, Spacing, tint
from app.widgets.accordion_section import AccordionSection
from app.widgets.command_info_panel import CommandInfoPanel
from app.widgets.console_view import ConsoleView
from app.widgets.elided_label import ElidedLabel
from app.widgets.env_panel import EnvPanel, label_width_for
from app.widgets.machine_panel import MachinePanel
from app.widgets.params_panel import ParamsPanel
from app.widgets.reorderable_bar import ReorderableBar
from app.widgets.reorderable_tab import ReorderableTab
from app.widgets.repo_logo_view import RepoLogoView
from app.widgets.security_panel import SecurityPanel
from app.widgets.splitter import Splitter
from app.widgets.tab_view import TabView


class _SubTabButton(ReorderableTab):
    """A second-level tab: one run inside the active repo.

    A folder tab, like the repo tabs of the title bar: the active one
    paints in the console's background and opens into it, with no line
    below, so the console and the right column read as its content. Its
    name goes in white and bold. The others carry the repo's hue on the
    bar's step, with an outline and their name dimmed. No icon: the
    name already says which action it is.
    """

    close_requested = Signal()
    # The right click or the menu key: where to open the tab's menu.
    menu_requested = Signal(QPoint)

    HEIGHT = 34

    def __init__(self, title: str, pal: Palette, parent: QWidget | None = None) -> None:
        """Build the tab."""
        super().__init__(parent)
        self.title = title
        self.pal = pal
        self.is_active = False
        self._hovered = False

        self.setFixedHeight(self.HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 10, 0)
        layout.setSpacing(7)

        self.title_label = ElidedLabel()

        self.close_btn = QPushButton("×")
        self.close_btn.setFont(theme.font(Fonts.SIZE_LG))
        theme.glyph(self.close_btn, Colors.ON_SURFACE_VARIANT, "transparent", Colors.ERROR)
        self.close_btn.setFixedSize(Metrics.TARGET, Metrics.TARGET)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.clicked.connect(self.close_requested.emit)

        layout.addWidget(self.title_label)
        layout.addWidget(self.close_btn)

        self._init_reorder()
        self.rename(title)

    def rename(self, title: str) -> None:
        """Show another title, also to assistive technology."""
        self.title = title
        self.title_label.set_full(title)
        self.setAccessibleName(title)
        # With several tabs open, «Cerrar pestaña» did not say which.
        self.close_btn.setAccessibleName(
            QCoreApplication.translate("_SubTabButton", "Cerrar {0}").format(title)
        )
        self._sync_text()

    def set_palette(self, pal: Palette) -> None:
        """Repaint with the palette of the repo."""
        self.pal = pal
        self._sync_text()
        self.update()

    def set_active(self, active: bool) -> None:
        """Set whether it is the active tab."""
        self.is_active = active
        self._sync_text()
        self.update()
        self._announce_active()

    def _sync_text(self) -> None:
        f = QFont(self.title_label.font())
        f.setPixelSize(Fonts.SIZE_SM)
        f.setBold(self.is_active)
        self.title_label.setFont(f)
        # Active: in bold.
        color = (
            theme.RUN_TAB_ACTIVE.on(self.pal).fg
            if self.is_active
            else (Colors.ON_SURFACE if self._hovered else theme.RUN_TAB.on(self.pal).fg)
        )
        theme.ink(self.title_label, color)

    @override
    def enterEvent(self, event: QEnterEvent) -> None:
        self._hovered = True
        self._sync_text()
        self.update()
        super().enterEvent(event)

    @override
    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._sync_text()
        self.update()
        super().leaveEvent(event)

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            self._reorder_press(event)
        elif event.button() == Qt.MouseButton.MiddleButton:
            self.close_requested.emit()
        super().mousePressEvent(event)

    @override
    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """Ask for the tab's menu: right click or the menu key."""
        self.menu_requested.emit(event.globalPos())
        event.accept()

    @override
    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        self._reorder_move(event)
        super().mouseMoveEvent(event)

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._reorder_release(event)
        super().mouseReleaseEvent(event)

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the tab.

        It reaches the bar's bottom edge: the active one covers the
        bar's line with the console's background, and that gap in the
        line is what joins it to what is below.
        """
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 0.5, -1.5, 0)
        # Rounded on top and open below: it goes on into the content.
        path = QPainterPath()
        path.moveTo(r.left(), r.bottom() + 1)
        path.lineTo(r.left(), r.top() + 7)
        path.quadTo(r.left(), r.top(), r.left() + 7, r.top())
        path.lineTo(r.right() - 7, r.top())
        path.quadTo(r.right(), r.top(), r.right(), r.top() + 7)
        path.lineTo(r.right(), r.bottom() + 1)

        if self.is_active:
            active = theme.RUN_TAB_ACTIVE.on(self.pal)
            p.fillPath(path, QBrush(active.bg))
            edge = active.border
        else:
            # Its fill stops one row short: the bar's line runs on
            # under it, and only the active one breaks it.
            tab = theme.RUN_TAB.on(self.pal)
            p.save()
            p.setClipRect(QRectF(self.rect()).adjusted(0, 0, 0, -1))
            p.fillPath(path, QBrush(tab.bg))
            p.restore()
            edge = tint(
                tab.border, 200 / 255 if (self._hovered or self.is_dragging) else 110 / 255
            )
        pen = QPen(edge)
        pen.setWidthF(1.0)
        if self.is_dragging:
            pen.setStyle(Qt.PenStyle.DotLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        if self.hasFocus():
            # In the color of its name, which reads over its fill.
            name = self.title_label.palette().color(self.title_label.foregroundRole())
            theme.ring(p, r.adjusted(0, 0, 0, -1), name, 7)
        p.end()


def _config_tab() -> Capability:
    """Return the tab of «Configuración del repo».

    It is no catalog action: nothing runs it, so it is not registered;
    it only gives the tab its name, icon and tooltip.
    """
    return Capability(
        id="repo_config",
        name=QCoreApplication.translate("tab_panel", "Configuración del repo"),
        group="",
        kind="once",
        icon="⚙️",
        description=QCoreApplication.translate(
            "tab_panel",
            "Lo que hicieron los botones de Configuración del repo: guardar e importar.",
        ),
    )


class _CurrentPageLayout(QStackedLayout):
    """A stacked layout that is as big as the page showing.

    A `QStackedLayout` asks for the size of its largest page. The height
    for a width is asked to the layout, not to its widget, so a stacked
    widget cannot answer for the page showing.
    """

    @override
    def sizeHint(self) -> QSize:
        page = self.currentWidget()
        return super().sizeHint() if page is None else page.sizeHint()

    @override
    def minimumSize(self) -> QSize:
        page = self.currentWidget()
        return super().minimumSize() if page is None else page.minimumSizeHint()

    @override
    def hasHeightForWidth(self) -> bool:
        page = self.currentWidget()
        return page is not None and page.hasHeightForWidth()

    @override
    def heightForWidth(self, width: int) -> int:
        page = self.currentWidget()
        return -1 if page is None else page.heightForWidth(width)


class _CurrentPageStack(QWidget):
    """A stack of pages as tall as the one showing, not the tallest.

    With a panel per open action, the section of a short one would keep
    the height of the longest.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the empty stack."""
        super().__init__(parent)
        self._pages = _CurrentPageLayout(self)
        self._pages.currentChanged.connect(self._on_page)

    def add_page(self, page: QWidget) -> None:
        """Add a page; the first one shows."""
        self._pages.addWidget(page)

    def remove_page(self, page: QWidget) -> None:
        """Take a page out of the stack."""
        self._pages.removeWidget(page)

    def current_page(self) -> QWidget | None:
        """Return the page showing."""
        return self._pages.currentWidget()

    def show_page(self, page: QWidget) -> None:
        """Show a page."""
        self._pages.setCurrentWidget(page)

    def show_index(self, index: int) -> None:
        """Show the page at an index."""
        self._pages.setCurrentIndex(index)

    @Slot(int)
    def _on_page(self, _index: int) -> None:
        self._pages.invalidate()
        self.updateGeometry()


class _ColumnScroll(QScrollArea):
    """The right column's scroll, as wide as its content needs.

    A `QScrollArea` reports a tiny minimum, so the splitter let the
    column narrower than its fields and the horizontal scroll, off,
    cut them.
    """

    @override
    def minimumSizeHint(self) -> QSize:
        content = self.widget()
        if content is None:
            return super().minimumSizeHint()
        bar = self.verticalScrollBar().sizeHint().width()
        return QSize(content.minimumSizeHint().width() + bar, super().minimumSizeHint().height())

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # A section's header or field changed what its content asks for.
        if watched is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()
        return super().eventFilter(watched, event)


class TabPanel(ReorderableBar):
    """The workspace of ONE repository, or of the machine buttons.

    It holds the second level of tabs, that repo's runs, the console
    area and the views bar. Each repo has its own instance, so sub-tabs
    never mix between repos.

    With no project it is the workspace of the brand's tab: it opens the
    `scope='machine'` buttons, which belong to no repo (ADR-0107). It
    has no «Configuración del repo» and no «Seguridad», whose guards
    are per repo.
    """

    params_changed = Signal()  # some panel saved new parameters
    # a favorite was marked or unmarked from a footer's star
    favorite_changed = Signal()
    # a button of the Runners group ended, and where the jobs run may
    # differ; or one that pushed, RUNS_DELAY later: runs may be queued
    runners_changed = Signal()
    # GitHub takes a moment to queue the runs a push starts
    # (`Capability.starts_runs`).
    RUNS_DELAY = 5000  # ms
    machine_changed = (
        Signal()
        # a machine task changed the environment (SDK installed, AVD
        # created)
    )
    # a section of the side column was shown or hidden a task left a new
    # repo on disk (clone): its folder, to open it as a tab
    sections_changed = Signal()
    # The machine keys were saved, from its section or from this repo's
    # form: `MainWindow` rereads them in every workspace.
    machine_saved = Signal()
    repo_ready = Signal(str)
    # config.env was reread: the `RepoLogo`, for the repo's tab
    logo_changed = Signal(object)
    # the repo's form saved `config.env`: its values
    config_saved = Signal(dict)
    # a guard was touched: the whole state, `{target_id: bool}`
    protection_changed = Signal(dict)
    # the «Añadir repositorio» of the brand's welcome
    add_requested = Signal()

    # The gap above the run tabs: it sets them apart from the menu row.
    SUB_BAR_TOP = 8
    # Each run tab is as wide as its name. When they do not all fit, the
    # ones beyond hide, «N más» counts them and ◂ ▸ or the wheel brings
    # them in.
    TAB_GAP = 2
    # between the box of tabs and «N más»
    SUB_BAR_GAP = 2

    def __init__(self, project: Project | None, parent: QWidget | None = None) -> None:
        """Build the workspace and reopen its saved tabs.

        `project` is None for the brand's tab, the machine buttons'.
        """
        super().__init__(parent)
        self.project = project
        # The repo's folder, or None: what the services take to look at
        # the repo and to save in it.
        self.root = None if project is None else project.path
        self.pal = palettes.NEUTRAL if project is None else palettes.get(project.theme)
        self.logo = None if project is None else repo_logo.resolve(project.path)

        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(0, 0, 0, 0)
        self.root_layout.setSpacing(0)

        # --- sub-tabs bar ---
        self.sub_bar = QFrame()
        self.sub_bar.setFixedHeight(_SubTabButton.HEIGHT + self.SUB_BAR_TOP)
        sub_bar_layout = QHBoxLayout(self.sub_bar)
        # No bottom margin: the tabs reach the bar's line
        # (`_SubTabButton`).
        sub_bar_layout.setContentsMargins(10, self.SUB_BAR_TOP, 10, 0)
        sub_bar_layout.setSpacing(self.SUB_BAR_GAP)
        # The right click on the bar, outside the tabs: «Cerrar todas».
        self.sub_bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.sub_bar.customContextMenuRequested.connect(self._on_bar_menu)

        # The tabs go in a box of no minimum width: those that do not
        # fit hide (`_fit_tabs`) and never stop the window narrowing.
        self.tabs_box = QWidget()
        self.tabs_box.setMinimumWidth(1)
        self.tabs_box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.tabs_box.setFixedHeight(_SubTabButton.HEIGHT)
        self.tabs_box.installEventFilter(self)
        self.tabs_layout = QHBoxLayout(self.tabs_box)
        self.tabs_layout.setContentsMargins(0, 0, 0, 0)
        self.tabs_layout.setSpacing(self.TAB_GAP)
        # After the tabs, which go in before it (`_insert_tab`).
        self.tabs_layout.addStretch()
        # Stretch 1: the box takes the width, not the end stretch.
        sub_bar_layout.addWidget(self.tabs_box, 1)
        # The first tab in view when not all fit.
        self._first_tab = 0
        self.pager = self._build_pager()
        sub_bar_layout.addWidget(self.pager)
        self.sub_bar.installEventFilter(self)

        self.empty_hint = QLabel(
            QCoreApplication.translate(
                "TabPanel", "sin acciones abiertas — elige una del panel izquierdo"
            )
        )
        self.empty_hint.setFont(theme.font(Fonts.SIZE_XS))
        theme.HINT.on(self.pal).dress(self.empty_hint)
        sub_bar_layout.addWidget(self.empty_hint)
        sub_bar_layout.addStretch()
        self.tabs_box.setVisible(False)

        # --- content area ---
        self.content_area = QStackedWidget()

        self.welcome_widget = self._build_welcome()
        self.content_area.addWidget(self.welcome_widget)

        # --- right column: an accordion of sections ---
        #
        # An accordion and not tabs because the three read together: a
        # `ParamsPanel` block may say config keys are missing, «VPS_IP»,
        # and that key is in the section below. With tabs, the message
        # would point at something out of view. See
        # `widgets/accordion_section.py`.
        self.params_stack = _CurrentPageStack()
        self.params_stack.add_page(self._build_params_placeholder())
        # What the open action will use without it being chosen: one
        # page per panel (`ParamsPanel.deduced`), like Parameters.
        self.deduced_stack = _CurrentPageStack()
        self.deduced_stack.add_page(self._build_deduced_placeholder())

        # The repo's form and guards; the brand's tab has neither.
        self.env_panel: EnvPanel | None = None
        self.security_panel: SecurityPanel | None = None
        if project is not None:
            self.env_panel = EnvPanel(project)
            self.env_panel.values_changed.connect(self._on_env_changed)
            self.env_panel.reloaded.connect(self._on_env_reloaded)
            self.env_panel.saved.connect(self._refresh_logo)
            self.env_panel.saved.connect(self._refresh_previews)
            self.env_panel.saved.connect(self.config_saved)
            # Guards do not come from `config.env`: they live in
            # `.consola/params.json` and save on touching them, without
            # going through Settings's Save button
            # (`widgets/security_panel.py`).
            self.security_panel = SecurityPanel(project)
            self.security_panel.changed.connect(self._refresh_security_summary)
            self.security_panel.changed.connect(self.protection_changed)
        # The labels column of the parameters and of the machine keys:
        # the repo form's, and without a repo the schema's alone.
        self.label_width = (
            label_width_for(()) if self.env_panel is None else self.env_panel.label_width
        )

        # The key each section saves under in
        # `services/section_visibility.py`, in the column's order.
        self._section_ids: dict[AccordionSection, str] = {}
        # The repo's sections; the brand's tab has neither.
        self.security_section: AccordionSection | None = None
        self.config_section: AccordionSection | None = None

        # Top section: the open action's long description and its steps.
        # Its header always says «Acción»; folded, that is all that
        # shows.
        self.info_panel = CommandInfoPanel()
        self.info_section = AccordionSection(
            section_title("accion"),
            self.info_panel,
            expanded=layout_store.expanded("accion", False),
        )
        self._section_ids[self.info_section] = "accion"
        if self.security_panel is not None:
            # Folded at first: its header already sums up how many
            # targets are protected (`_refresh_security_summary`), so
            # opening it is only to touch the guards, not to find out.
            self.security_section = AccordionSection(
                section_title("seguridad"),
                self.security_panel,
                expanded=layout_store.expanded("seguridad", False),
            )
            self._section_ids[self.security_section] = "seguridad"
        # Open at first and without folding by itself: it is the section
        # used on each run, and opening an action only to have to open
        # this too is one click too many.
        self.params_section = AccordionSection(
            section_title("parametros"),
            self.params_stack,
            expanded=layout_store.expanded("parametros", True),
        )
        self._section_ids[self.params_section] = "parametros"
        self.deduced_section = AccordionSection(
            section_title("deducido"),
            self.deduced_stack,
            expanded=layout_store.expanded("deducido", True),
        )
        self._section_ids[self.deduced_section] = "deducido"
        if self.env_panel is not None:
            self.config_section = AccordionSection(
                section_title("configuracion"),
                self.env_panel,
                expanded=layout_store.expanded("configuracion", True),
            )
            self._section_ids[self.config_section] = "configuracion"
            # config.env's state goes in the section's label, not on a
            # separate line of its footer.
            self.env_panel.file_status_changed.connect(self._show_file_status)
            self.env_panel.notice.connect(self._on_env_notice)
            self._show_file_status()
        # The machine keys: the only place they edit. Last, below the
        # repo's, and hidden until the Ver menu shows it.
        self.machine_panel = MachinePanel(self.pal, self.label_width)
        self.machine_panel.saved.connect(self.machine_saved.emit)
        self.machine_section = AccordionSection(
            section_title("maquina"),
            self.machine_panel,
            expanded=layout_store.expanded("maquina", True),
        )
        self._section_ids[self.machine_section] = "maquina"
        self._all_sections = tuple(self._section_ids)
        # What the user opens or folds stays for the next session
        # (`services/layout_store.py`); what the app opens by itself
        # goes without `announce` and is not saved.
        for section, sid in self._section_ids.items():

            def on_toggled(value: bool, s: str = sid) -> None:
                layout_store.set_expanded(s, value)

            section.toggled.connect(on_toggled)
            section.expanded_changed.connect(self._fit_column)
            section.may_fold = partial(self._another_open, section)

        # One scroll for the whole column: an open section shows
        # whole, and a long one is seen by scrolling the column.
        self.right_column = QWidget()
        self._column = QVBoxLayout(self.right_column)
        self._column.setContentsMargins(0, 0, 0, 0)
        self._column.setSpacing(0)
        for section in self._all_sections:
            section.header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

            def on_section_menu(pos: QPoint, h: QWidget = section.header) -> None:
                self._show_sections_menu(h.mapToGlobal(pos))

            section.header.customContextMenuRequested.connect(on_section_menu)
            self._column.addWidget(section, 0)
        # What is left of the height, right below the last open section:
        # it reads as that section's, which has the same background, and
        # the folded ones below it go to the bottom (`_fit_column`).
        self._filler = QSpacerItem(0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Expanding)
        self._column.addItem(self._filler)
        self._column.setStretch(self._column.count() - 1, 1)
        self.right_scroll = _ColumnScroll()
        self.right_scroll.setWidgetResizable(True)
        self.right_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # No frame and no focus of its own: the controls inside take it.
        self.right_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.right_scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.right_scroll.setWidget(self.right_column)

        # A tab is a box with the console and, when the action publishes
        # an endpoint, a browser next to it (`widgets/tab_view.py`,
        # ADR-0008). `_consoles` exists because almost all this file
        # speaks to the console and not the box.
        self._views: dict[_SubTabButton, TabView] = {}
        self._consoles: dict[_SubTabButton, ConsoleView] = {}
        self._params: dict[_SubTabButton, ParamsPanel] = {}
        self.apply_section_visibility()

        # Fixed footer with Run and Dry run: outside the accordion, so
        # the button does not fold with the Parameters section or need
        # scrolling to. A stack with one footer per open action
        # (`ParamsPanel.footer`), plus a disabled placeholder for when
        # there is none.
        self.run_footer = QStackedWidget()
        self.run_footer.addWidget(self._build_footer_placeholder())

        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        right_layout.addWidget(self.right_scroll, 1)
        right_layout.addWidget(self.run_footer)

        self.splitter = Splitter(
            Qt.Orientation.Horizontal,
            QCoreApplication.translate("TabPanel", "Ancho de la columna derecha"),
        )
        # A line of 1 px between the two, as it always was; the arrows
        # still move it with the focus.
        self.splitter.setHandleWidth(1)
        self.splitter.addWidget(self.content_area)
        self.splitter.addWidget(right_container)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        # The width the user left last time, which the column's minimum
        # still bounds (`_ColumnScroll.minimumSizeHint`).
        self.splitter.setSizes([880, layout_store.right_width() or 330])
        self.splitter.splitterMoved.connect(self._save_right_width)

        # `MainWindow` builds the single status bar across the whole
        # window, below the workspace (`windows/main_window.py`). This
        # panel only tells it, with `machine_changed`, when a machine
        # task touches the environment.

        self.root_layout.addWidget(self.sub_bar)
        self.root_layout.addWidget(self.splitter, 1)

        self.tabs: list[_SubTabButton] = []
        self._runners: set[TaskRunner] = (
            set()
        )  # live references: without this Qt collects them mid-thread
        # which tab has a running task
        self._busy: dict[_SubTabButton, TaskRunner] = {}
        # While saved tabs reopen they should not be saved step by step:
        # it saves once when the loop ends.
        self._restoring = False
        # The tab where «Configuración del repo» writes what its buttons
        # did, as an action's tab; None until one of them is pressed.
        self._config_tab: _SubTabButton | None = None

        # The whole workspace is born with the repo's color: the
        # accordion's headers and panels build in gray and their first
        # palette comes from here, the same a theme change applies.
        self.set_palette(self.pal)
        if self.security_panel is not None:
            self._refresh_security_summary(self.security_panel.state())
        self._restore_tabs()

    def _restore_tabs(self) -> None:
        """Reopen the action tabs left open last time, in their order.

        From `services/params_store.py`. None runs anything: opening a
        tab is only that. A machine button opens only in the brand's
        tab, and a repo's only in its repo's.
        """
        self._restoring = True
        try:
            for cap_id in params_store.load_tabs(self.root):
                capability = registry.get_capability(cap_id)
                if capability is not None and capability.is_machine_wide == (self.root is None):
                    self.open_tab(capability)
        finally:
            self._restoring = False
        # The tab that was active when Consola closed; each `open_tab`
        # activated its own, so without it the last would stay.
        active = params_store.load_active_tab(self.root)
        match = (t for t, p in self._params.items() if p.capability.id == active)
        tab = next(match, None)
        if tab is not None:
            self._activate(tab)
        # Rewrite the cleaned list: if the catalog lost a button, its
        # saved id does not drag on.
        self._persist_tabs()

    @Slot()
    def _save_right_width(self) -> None:
        """Keep the width the user gave the right column."""
        layout_store.set_right_width(self.splitter.sizes()[1])

    def _persist_tabs(self) -> None:
        """Note which tabs stay open, in order, and the active one.

        A tab without a panel, half closed, is skipped, and so is the
        settings tab, which has none either.
        """
        if self._restoring:
            return
        ids = [self._params[t].capability.id for t in self.tabs if t in self._params]
        active = next((self._params[t].capability.id for t in self._params if t.is_active), "")
        params_store.save_tabs(self.root, ids, active)

    @override
    def tabs_reordered(self) -> None:
        self._persist_tabs()
        self._fit_tabs()

    # --- the tabs' width and the ones out of view -----------------
    def _build_pager(self) -> QWidget:
        """Return «N más» and its arrows, hidden while all tabs fit."""
        pager = QWidget()
        row = QHBoxLayout(pager)
        row.setContentsMargins(4, 0, 0, 0)
        row.setSpacing(0)
        self.more_label = QLabel()
        # The size of the tabs' names.
        self.more_label.setFont(theme.font(Fonts.SIZE_SM))
        # As wide with 9 as with 99: «N más» does not move the arrows.
        self.more_label.setMinimumWidth(
            self.more_label.fontMetrics().horizontalAdvance(
                QCoreApplication.translate("TabPanel", "{0} más").format(99)
            )
        )
        theme.ink(self.more_label, Colors.ON_SURFACE_VARIANT)
        row.addWidget(self.more_label)
        row.addSpacing(4)
        self.prev_tabs_btn = self._pager_button(
            "◂", QCoreApplication.translate("TabPanel", "Pestañas anteriores"), -1
        )
        self.next_tabs_btn = self._pager_button(
            "▸", QCoreApplication.translate("TabPanel", "Pestañas siguientes"), 1
        )
        row.addWidget(self.prev_tabs_btn)
        row.addWidget(self.next_tabs_btn)
        pager.setVisible(False)
        return pager

    def _pager_button(self, glyph: str, name: str, step: int) -> QPushButton:
        button = QPushButton(glyph)
        # The glyph is a third of its font: at the size of the names it
        # reads as a dot.
        button.setFont(theme.font(Fonts.SIZE_XXL))
        button.setFixedSize(_SubTabButton.HEIGHT - 4, _SubTabButton.HEIGHT - 4)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.clicked.connect(lambda: self.scroll_tabs(step))
        return button

    def _restyle_pager(self) -> None:
        for button in (self.prev_tabs_btn, self.next_tabs_btn):
            theme.glyph(button, Colors.ON_SURFACE, tint(self.pal.accent, 0.16))

    def _insert_tab(self, tab: _SubTabButton) -> None:
        """Add the tab at the end, before the box's stretch."""
        self.tabs_layout.insertWidget(len(self.tabs), tab)
        self.tabs.append(tab)
        self.tabs_box.setVisible(True)

    def _room(self) -> tuple[int, int]:
        """Return the width for the tabs: all of it, and beside «N más».

        The box and «N más» share the bar's row: when «N más» shows, its
        width and the gap before it come back to the first figure.
        """
        room = self.tabs_box.width()
        pager = self.pager.sizeHint().width() + self.SUB_BAR_GAP
        if not self.pager.isHidden():
            room += pager
        return room, room - pager

    def _count_from(self, first: int, room: int) -> int:
        """Return how many tabs from `first` fit in `room`, or one."""
        used = 0
        count = 0
        for tab in self.tabs[first:]:
            used += tab.sizeHint().width() + (self.TAB_GAP if count else 0)
            if used > room:
                break
            count += 1
        return max(1, count)

    def _in_view(self) -> int:
        """Return how many tabs show from the first in view.

        All, if they fit at the width of their names; if not, as many as
        fit beside «N más». Widening the bar brings back the ones before
        the first, while they fit.
        """
        n = len(self.tabs)
        if n == 0:
            return 0
        room, beside = self._room()
        if self._count_from(0, room) == n:
            self._first_tab = 0
            return n
        self._first_tab = max(0, min(self._first_tab, n - 1))
        while (
            self._first_tab > 0
            and self._first_tab - 1 + self._count_from(self._first_tab - 1, beside) >= n
        ):
            self._first_tab -= 1
        return self._count_from(self._first_tab, beside)

    def _fit_tabs(self) -> None:
        """Show the tabs that fit, each as wide as its name.

        Those that do not fit hide and «N más» says how many.
        """
        n = len(self.tabs)
        shown = self._in_view()
        hidden = n - shown
        self.more_label.setText(QCoreApplication.translate("TabPanel", "{0} más").format(hidden))
        self.prev_tabs_btn.setEnabled(self._first_tab > 0)
        self.next_tabs_btn.setEnabled(self._first_tab + shown < n)
        self.pager.setVisible(hidden > 0)
        # Those leaving hide first: for a moment the box would hold one
        # tab more, and the bar would widen.
        in_view = range(self._first_tab, self._first_tab + shown)
        for i, tab in enumerate(self.tabs):
            if i not in in_view:
                tab.setVisible(False)
        for i in in_view:
            self.tabs[i].setVisible(True)

    def scroll_tabs(self, step: int) -> None:
        """Bring in the tab before (-1) or after (1) those in view."""
        shown = self._in_view()
        if step < 0 and self._first_tab > 0:
            self._first_tab -= 1
        elif step > 0 and self._first_tab + shown < len(self.tabs):
            self._first_tab += 1
        self._fit_tabs()

    @override
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Refit the tabs on resizing; scroll them with the wheel."""
        if watched is self.tabs_box and event.type() == QEvent.Type.Resize:
            self._fit_tabs()
        elif (
            watched in (self.tabs_box, self.sub_bar)
            and event.type() == QEvent.Type.Wheel
            and isinstance(event, QWheelEvent)
        ):
            delta = event.angleDelta()
            turn = delta.y() or delta.x()
            if self.pager.isVisible() and turn:
                self.scroll_tabs(-1 if turn > 0 else 1)
            return True
        return super().eventFilter(watched, event)

    def _reveal(self, tab: _SubTabButton) -> None:
        """Scroll the tabs so that `tab` is in view."""
        if tab not in self.tabs:
            return
        index = self.tabs.index(tab)
        shown = self._in_view()
        if index < self._first_tab:
            self._first_tab = index
        elif index >= self._first_tab + shown:
            # the first from which the tabs up to it fit
            _room, beside = self._room()
            first = index
            while first > 0 and first - 1 + self._count_from(first - 1, beside) > index:
                first -= 1
            self._first_tab = first
        self._fit_tabs()

    # --- building ------------------------------------------------
    @Slot()
    def _show_file_status(self) -> None:
        """Show config.env's state in its section's header."""
        env = self.env_panel
        if env is not None and self.config_section is not None:
            self.config_section.set_summary(env.file_status, env.file_detail, env.file_warn)

    @Slot(str, str)
    def _on_env_notice(self, text: str, level: str) -> None:
        """Write what a settings button did in the settings tab.

        Saving and importing leave their result in their tab, which
        opens without taking the view: the form stays where it is. A
        screen reader hears it too: the focus stays on the button.
        """
        tab = self._config_tab
        if tab is None:
            tab = self._open_config_tab()
        self._consoles[tab].append_log(text, level)
        announce(self.window(), text, urgent=level == "error")

    def _open_config_tab(self) -> _SubTabButton:
        """Open the tab of «Configuración del repo».

        It has a console and no parameters: showing it, the settings
        section shows the whole file, unfiltered. It is not reopened at
        start, since it only holds a log (`_persist_tabs` skips it). It
        does not take the view: a click on a settings button is not a
        request to leave the form.
        """
        config = _config_tab()
        tab = _SubTabButton(config.name, self.pal)
        tab.setToolTip(config.description)
        self._insert_tab(tab)
        view = TabView(config, self.project, self.content_area)
        view.set_palette(self.pal)
        view.console.append_log(f"─── {config.name} ───", "info")
        self.content_area.addWidget(view)
        self._views[tab] = view
        self._consoles[tab] = view.console
        view.cleared.connect(lambda t=tab: self._on_cleared(t))
        view.section_toggled.connect(self._set_section_visible)
        tab.clicked.connect(lambda t=tab: self._activate(t))
        tab.close_requested.connect(lambda t=tab: self.close_tab(t))
        self._config_tab = tab
        self.empty_hint.setVisible(False)
        return tab

    def refresh_favorite_stars(self) -> None:
        """Catch the stars up when another surface marked an action."""
        for panel in self._params.values():
            panel.refresh_favorite()

    def _build_welcome(self) -> QWidget:
        # The brand's tab has no project and no logo.
        if self.project is None or self.logo is None:
            return self._build_brand_welcome()
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(6)

        self.welcome_logo = RepoLogoView(64, self.logo)

        self.welcome_title = QLabel(self.project.name.upper())
        heading = theme.font(Fonts.SIZE_XXL, QFont.Weight.Light)
        heading.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, Fonts.REPO_SPACING)
        self.welcome_title.setFont(heading)
        self.welcome_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        subtitle = QLabel(
            QCoreApplication.translate("TabPanel", "Selecciona una accion del panel izquierdo")
        )
        theme.HINT.on(self.pal).dress(subtitle)
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.path_label = QLabel(self.project.path)
        self.path_label.setFont(theme.font(Fonts.SIZE_SM))
        theme.HINT.on(self.pal).dress(self.path_label)
        self.path_label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        lay.addWidget(self.welcome_logo, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(8)
        lay.addWidget(self.welcome_title, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(subtitle, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(18)
        lay.addWidget(self.path_label, 0, Qt.AlignmentFlag.AlignHCenter)
        return w

    def _build_brand_welcome(self) -> QWidget:
        """Build what the brand's tab shows with no action open.

        It is also the window's first screen, with no repo yet: it says
        what is here and offers to add one.
        """
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setSpacing(6)

        diamond = QLabel("◇")
        diamond.setFont(theme.font(Fonts.SIZE_HERO))
        theme.ACCENT_TEXT.on(self.pal).dress(diamond)
        diamond.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel("CONSOLA")
        heading = theme.font(Fonts.SIZE_XXL, QFont.Weight.Light)
        heading.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, Fonts.TITLE_SPACING)
        title.setFont(heading)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        subtitle = QLabel(
            QCoreApplication.translate(
                "TabPanel",
                "Los botones de este equipo: SDKs, emuladores, runners y clonar repositorios",
            )
        )
        theme.HINT.on(self.pal).dress(subtitle)
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)

        add_btn = QPushButton(QCoreApplication.translate("TabPanel", "+  Añadir repositorio"))
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setFixedHeight(38)
        add_btn.setProperty(theme.VARIANT, "primary")
        add_btn.setFont(theme.font(Fonts.SIZE_SM, QFont.Weight.DemiBold))
        add_btn.clicked.connect(self.add_requested.emit)

        lay.addWidget(diamond, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(title, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addWidget(subtitle, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(16)
        lay.addWidget(add_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        return w

    def _build_params_placeholder(self) -> QWidget:
        w = QWidget()
        w.setAutoFillBackground(True)
        self._params_placeholder = w
        lay = QVBoxLayout(w)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setContentsMargins(20, Spacing.SM, 20, Spacing.SM)
        hint = QLabel(
            QCoreApplication.translate("TabPanel", "Los parámetros de la acción\naparecen aquí")
        )
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setFont(theme.font(Fonts.SIZE_XS))
        theme.HINT.on(self.pal).dress(hint)
        lay.addWidget(hint)
        return w

    def _build_deduced_placeholder(self) -> QWidget:
        w = QWidget()
        w.setAutoFillBackground(True)
        self._deduced_placeholder = w
        lay = QVBoxLayout(w)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setContentsMargins(20, Spacing.SM, 20, Spacing.SM)
        hint = QLabel(
            QCoreApplication.translate("TabPanel", "Lo que la acción deduce\naparece aquí")
        )
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setFont(theme.font(Fonts.SIZE_XS))
        theme.HINT.on(self.pal).dress(hint)
        lay.addWidget(hint)
        return w

    def _build_footer_placeholder(self) -> QFrame:
        """Show Run visible but disabled, with no action open.

        So the bar does not change height on opening the first action.
        """
        foot = QFrame()
        self._footer_placeholder = foot
        lay = QHBoxLayout(foot)
        lay.setContentsMargins(16, 10, 16, 10)
        lay.setSpacing(8)
        lay.addStretch()
        btn = QPushButton(QCoreApplication.translate("TabPanel", "Ejecutar"))
        btn.setFixedHeight(28)
        btn.setEnabled(False)
        btn.setFont(theme.font(Fonts.SIZE_SM, QFont.Weight.DemiBold))
        self._footer_placeholder_btn = btn
        lay.addWidget(btn)
        return foot

    # --- reorder by dragging ---------------------------------------
    @override
    def _tab_layout(self) -> QHBoxLayout:
        return self.tabs_layout

    # --- API ---------------------------------------------------------
    def quick_run(self, capability: Capability) -> None:
        """Open or reuse the tab and run at once: the search's ▶.

        With that tab's parameters: on opening they are those saved for
        this button in this repo (`services/params_store`), and the
        defaults only if never touched.
        """
        tab, view = self._open(capability)
        console = view.console
        panel = self._params.get(tab)
        if panel is None:
            return
        if tab in self._busy:
            # What ends reuses its tab, and what is `alone` goes to the
            # one that runs: neither runs twice at once.
            console.append_log(
                QCoreApplication.translate("TabPanel", "Ya está corriendo."), "warn"
            )
            return
        if not panel.try_run():
            # The search thought it could run: say why not, in the same
            # console where the result would have appeared.
            for reason in panel.blockers():
                console.append_log(
                    QCoreApplication.translate("TabPanel", "no se puede correr: {0}").format(
                        reason
                    ),
                    "warn",
                )

    def open_tab(self, capability: Capability, axis_value: str = "") -> ConsoleView:
        """Open or focus an action's tab. **It runs nothing**.

        Running is pressing Run in the parameters panel.
        """
        return self._open(capability, axis_value)[1].console

    def _open(self, capability: Capability, axis_value: str = "") -> tuple[_SubTabButton, TabView]:
        """Do the same as `open_tab`, also returning the tab.

        A `fanout` axis's sharing into tabs (ADR-0010) needs to run a
        task *in* the tab just opened, and that takes the button, not
        only its console.
        """
        title = f"{capability.name} {axis_value}".strip()

        for tab in self.tabs:
            if tab.title != title:
                continue
            # A tab busy with something running live is not reused:
            # another opens. That allows two emulators at once without
            # waiting for the first to close. Not one that is `alone`:
            # its tab comes to the front (ADR-0158).
            if capability.kind == "live" and not capability.alone and tab in self._busy:
                title = self._next_title(title)
                break
            if tab in self._params:
                self._activate(tab)
                return tab, self._views[tab]
            # Its parameters could not be read: opening it tries again.
            self.close_tab(tab)
            break

        view = TabView(capability, self.project, self.content_area)
        # The tab is born with the repo's color, not the grays: without
        # this it only had it on changing theme.
        view.set_palette(self.pal)
        console = view.console
        console.append_log(f"─── {capability.name} ───", "info")
        if capability.description:
            console.append_log(capability.description, "info")
        self.content_area.addWidget(view)

        tab = _SubTabButton(title, self.pal)
        tab.setToolTip(capability.description)
        self._views[tab] = view
        self._consoles[tab] = console
        self._insert_tab(tab)
        view.cleared.connect(lambda t=tab: self._on_cleared(t))
        view.section_toggled.connect(self._set_section_visible)
        view.read_requested.connect(self._read_convention)
        view.verify_requested.connect(self._verify_repos)

        tab.clicked.connect(lambda t=tab: self._activate(t))
        tab.close_requested.connect(lambda t=tab: self.close_tab(t))

        def on_menu(pos: QPoint, t: _SubTabButton = tab) -> None:
            self._show_tab_menu(pos, t)

        tab.menu_requested.connect(on_menu)

        try:
            self._add_params(tab, view, capability)
        except Exception as error:
            # Whatever it is, the tab opens and says it: without this it
            # was drawn, and could be neither chosen nor closed.
            traceback.print_exc()
            console.append_log(
                QCoreApplication.translate(
                    "TabPanel",
                    "No se pudieron abrir los parámetros: {0}. Elige otra vez la acción en el "
                    "menú para volver a intentarlo.",
                ).format(f"{type(error).__name__}: {error}"),
                "error",
            )

        self.empty_hint.setVisible(False)
        self._activate(tab)
        self._persist_tabs()
        return tab, view

    def _add_params(self, tab: _SubTabButton, view: TabView, capability: Capability) -> None:
        """Build the parameters of a tab, which reads the repo."""
        fields = () if self.env_panel is None else self.env_panel.fields
        panel = ParamsPanel(capability, self.project, self.label_width, fields)
        panel.set_env(self._env_values())

        def on_execute(payload: dict[str, Any], t: _SubTabButton = tab) -> None:
            self._run(t, payload)

        def on_stop(serial: str, t: _SubTabButton = tab) -> None:
            self._stop_live(t, serial)

        panel.execute_requested.connect(on_execute)
        panel.params_changed.connect(self.params_changed.emit)
        panel.params_changed.connect(lambda p=panel: self._refilter_env(p))
        panel.stop_requested.connect(on_stop)
        panel.clear_requested.connect(view.clear_console)
        panel.favorite_changed.connect(self.favorite_changed.emit)
        self.params_stack.add_page(panel)
        self.deduced_stack.add_page(panel.deduced)
        self.run_footer.addWidget(panel.footer)
        self._params[tab] = panel

    @Slot(object, object)
    def _read_convention(self, canone: Path, row: Row) -> None:
        """Read in «Leer convenciones» what the map of repos chose."""
        capability = registry.get_capability("read_conventions")
        assert capability is not None
        self._open(capability)[1].read_convention(canone, row)

    @Slot()
    def _verify_repos(self) -> None:
        """Run «Verificar repos abiertos», from the reader."""
        capability = registry.get_capability("verify_repos")
        assert capability is not None
        self.quick_run(capability)

    def _retitle(self, tab: _SubTabButton, title: str) -> None:
        """Rename an open tab.

        `fanout`'s sharing uses it: the generic «SPA Vite» tab becomes
        «SPA Vite panel» when known which one started. One tab per live
        process, and the name says which (ADR-0010).
        """
        used = {t.title for t in self.tabs if t is not tab}
        if title in used:
            title = self._next_title(title)
        tab.rename(title)

    def _next_title(self, title: str) -> str:
        """Return the first free title: `Emulador`, `Emulador 2`..."""
        used = {t.title for t in self.tabs}
        n = 2
        while f"{title} {n}" in used:
            n += 1
        return f"{title} {n}"

    def _stop_live(self, tab: _SubTabButton, serial: str) -> None:
        """Stop something left running: the status header's ✕.

        It runs the hidden `stop_emulator` capability like any other
        task, same console and same log, instead of touching adb from
        the interface.
        """
        capability = registry.get_capability("stop_emulator")
        console = self._consoles.get(tab)
        if capability is None or capability.func is None or console is None:
            return
        self._run_real(tab, console, capability, {"serial": serial}, track=False)

    def _on_cleared(self, tab: _SubTabButton) -> None:
        """Clear closes the tab's SSH tunnels.

        A tunnel belongs to its task, since the explorer or the backend
        connects through it, so the task stops and it closes the tunnel.
        What has no tunnel keeps running.
        """
        runner = self._busy.get(tab)
        if runner is not None and runner.has_tunnel:
            runner.cancel()

    def shutdown(self, timeout_ms: int = 5000) -> None:
        """Stop each task as closing its tab would: Consola is closing.

        It waits for their clean shutdowns to end (the tunnel, `adb emu
        kill`). What does not get to close in that time the Job Object
        kills (`services/process.py::bind_to_app`). What outlives
        Consola, an emulator with «Seguir abierto al cerrar Consola», is
        let go (ADR-0111).
        """
        runners = list(self._runners)
        for runner in runners:
            runner.cancel(quitting=True)
        for tab in list(self._views):
            self._views[tab].shutdown()
        deadline = time.monotonic() + timeout_ms / 1000
        for runner in runners:
            runner.wait(max(0, int((deadline - time.monotonic()) * 1000)))

    def close_tab(self, tab: _SubTabButton) -> None:
        """Close a tab and stop what runs in it."""
        if tab not in self.tabs:
            return
        # Closing the tab stops what was running in it: for the
        # emulator, that is `adb emu kill` and not killing its process
        # (`services/tasks/emulators.py`). Signals cut first because the
        # console is destroyed in this very method and the task stays
        # alive a few moments more.
        runner = self._busy.pop(tab, None)
        if runner is not None:
            try:
                runner.logged.disconnect()
                runner.noted.disconnect()
                runner.finished_ok.disconnect()
                runner.ask_requested.disconnect()
                runner.serve_requested.disconnect()
            except (RuntimeError, TypeError):
                pass
            runner.cancel()
        idx = self.tabs.index(tab)
        was_active = tab.is_active

        self._consoles.pop(tab, None)
        view = self._views.pop(tab)
        view.shutdown()
        self.content_area.removeWidget(view)
        view.deleteLater()

        panel = self._params.pop(tab, None)
        if panel is not None:
            self.params_stack.remove_page(panel)
            self.deduced_stack.remove_page(panel.deduced)
            self.run_footer.removeWidget(panel.footer)
            panel.deduced.deleteLater()
            panel.footer.deleteLater()
            panel.deleteLater()

        if tab is self._config_tab:
            self._config_tab = None
        self.tabs.remove(tab)
        self.tabs_layout.removeWidget(tab)
        tab.setParent(None)
        tab.deleteLater()
        self._persist_tabs()
        self.tabs_box.setVisible(bool(self.tabs))
        self._fit_tabs()

        if self.tabs:
            if was_active:
                self._activate(self.tabs[min(idx, len(self.tabs) - 1)])
        else:
            self.empty_hint.setVisible(True)
            self.content_area.setCurrentWidget(self.welcome_widget)
            self.params_stack.show_index(0)
            self.deduced_stack.show_index(0)
            self.run_footer.setCurrentIndex(0)
            self._filter_config(None)
            self.info_panel.set_capability(None)
            self.info_section.set_expanded(False, announce=False)
            # Parameters stays open: it is its default state, even if it
            # only shows the placeholder now.

    @Slot(QPoint)
    def _on_bar_menu(self, pos: QPoint) -> None:
        """Open the menu of the bar, outside the tabs, where clicked."""
        self._show_tab_menu(self.sub_bar.mapToGlobal(pos), None)

    def _show_tab_menu(self, global_pos: QPoint, tab: _SubTabButton | None) -> None:
        """Open the menu of a tab, or of the bar outside them.

        On a tab: «Cerrar», «Cerrar las demás» and «Cerrar todas», as in
        a browser; on the bar, only «Cerrar todas». The two that close
        several leave open the tabs with a task running, which the × of
        each one stops: closing several at once should not cut an
        emulator or a deploy unseen. Their text says so when there are.
        """
        if not self.tabs:
            return
        menu = QMenu(self)
        running = [t for t in self.tabs if t in self._busy]
        if tab is not None:
            menu.addAction(
                QCoreApplication.translate("TabPanel", "Cerrar"), lambda: self.close_tab(tab)
            )
            others = [t for t in self.tabs if t is not tab]
            if others:
                text = (
                    QCoreApplication.translate("TabPanel", "Cerrar las demás que no corren")
                    if any(t in self._busy for t in others)
                    else QCoreApplication.translate("TabPanel", "Cerrar las demás")
                )
                menu.addAction(text, lambda: self.close_idle(keep=tab))
        text = (
            QCoreApplication.translate("TabPanel", "Cerrar todas las que no corren")
            if running
            else QCoreApplication.translate("TabPanel", "Cerrar todas")
        )
        close_all = menu.addAction(text, lambda: self.close_idle())
        close_all.setEnabled(len(running) < len(self.tabs))
        menu.exec(global_pos)

    def close_idle(self, keep: _SubTabButton | None = None) -> None:
        """Close every tab but `keep` and those with a task running."""
        for tab in [t for t in self.tabs if t is not keep and t not in self._busy]:
            self.close_tab(tab)

    def current_console(self) -> ConsoleView | None:
        """Return the active tab's console.

        It resolves by the tab and not the visible widget: with the
        browser on top, the visible widget is not the console, but the
        console is still that tab's and where it has to write.
        """
        for tab in self.tabs:
            if tab.is_active:
                return self._consoles.get(tab)
        return None

    def current_view(self) -> TabView | None:
        """Return the active tab's view."""
        w = self.content_area.currentWidget()
        return w if isinstance(w, TabView) else None

    def current_params(self) -> ParamsPanel | None:
        """Return the active tab's parameters panel."""
        w = self.params_stack.current_page()
        return w if isinstance(w, ParamsPanel) else None

    def press_run(self, *, dry_run: bool) -> None:
        """Press Run, or Simulacro, of the active tab, as a click would.

        A button that is disabled, or a tab with no Simulacro, does
        nothing: the same as clicking it.
        """
        panel = self.current_params()
        button = None if panel is None else (panel.dry_btn if dry_run else panel.run_btn)
        if button is not None:
            button.click()

    def cycle_tab(self, step: int) -> None:
        """Activate the next or previous action tab, wrapping around."""
        if not self.tabs:
            return
        current = next((i for i, t in enumerate(self.tabs) if t.is_active), 0)
        self._activate(self.tabs[(current + step) % len(self.tabs)])

    def set_palette(self, pal: Palette) -> None:
        """Repaint the whole workspace: the repo chose another color.

        The accent is not enough: the palette is each panel's
        backgrounds, and each keeps the style sheet dictated when built.
        """
        self.pal = pal
        self._restyle()
        for tab in self.tabs:
            tab.set_palette(pal)
        for panel in self._params.values():
            panel.set_palette(pal)
        for console in self._consoles.values():
            console.set_palette(pal)
        for view in self._views.values():
            view.set_palette(pal)
        if self.env_panel is not None:
            self.env_panel.set_palette(pal)
        if self.security_panel is not None:
            self.security_panel.set_palette(pal)
        self.machine_panel.set_palette(pal)
        self.info_panel.set_palette(pal)
        for section in self._all_sections:
            section.set_palette(pal)
        theme.SECTION_BODY.on(pal).dress(self.right_column)
        theme.SECTION_BODY.on(pal).dress(self.right_scroll.viewport())

    def _restyle(self) -> None:
        """Paint the backgrounds THIS panel sets.

        The runs sub-bar, the console's canvas and the two placeholders.
        Each panel repaints what is inside it.
        """
        self._restyle_pager()
        theme.workspace(self, self.pal)
        theme.RUN_BAR.on(self.pal).band(self.sub_bar, "bottom")
        theme.CANVAS.on(self.pal).dress(self.content_area)
        theme.SECTION_BODY.on(self.pal).dress(self._params_placeholder)
        theme.SECTION_BODY.on(self.pal).dress(self._deduced_placeholder)
        theme.FOOTER.on(self.pal).band(self._footer_placeholder, "top")
        theme.RUN_BUTTON_OFF.on(self.pal).dress(self._footer_placeholder_btn, fill=False)

    # --- internal ---
    def _activate(self, tab: _SubTabButton) -> None:
        for t in self.tabs:
            t.set_active(t is tab)
        self._reveal(tab)
        self._persist_tabs()
        view = self._views.get(tab)
        if view is not None:
            self.content_area.setCurrentWidget(view)
            view.on_shown()
        panel = self._params.get(tab)
        if panel is not None:
            self.params_stack.show_page(panel)
            self.deduced_stack.show_page(panel.deduced)
            self.run_footer.setCurrentWidget(panel.footer)
            # Showing the tab IS the request to see the list up to date:
            # queried axes (the SDK's AVDs, the VPS's services) reread
            # here and not with a reload button. It goes without
            # `refresh`, so what expires fast is asked again and the
            # SDK's large catalogs stay from the cache.
            panel.reload_catalogs()
            self._filter_config(panel)
            self.info_panel.set_capability(panel.capability)
            # Opening an action opens its parameters; if it was folded
            # by hand, it opens again: it is what the click went looking
            # for.
            self.params_section.set_expanded(True, announce=False)
        else:
            # The settings tab: no parameters and the whole file.
            self.params_stack.show_index(0)
            self.deduced_stack.show_index(0)
            self.run_footer.setCurrentIndex(0)
            self._filter_config(None)
            self.info_panel.set_capability(None)

    def _filter_config(self, panel: ParamsPanel | None) -> None:
        """Filter both configurations by what the open action reads.

        The repo's also takes the apps it works on: the build folders'
        watermarks follow them (`EnvPanel.set_apps`). None is no action.
        """
        keys = None if panel is None else panel.relevant_keys()
        if self.env_panel is not None:
            self.env_panel.filter_for(keys)
            self.env_panel.set_apps([] if panel is None else panel.chosen_apps())
        self.machine_panel.filter_for(keys)

    def _env_values(self) -> dict[str, str]:
        """Return what the steps' checks look at: form and machine keys.

        Without a repo, only the machine keys.
        """
        if self.env_panel is None:
            return params_store.machine_env()
        return self.env_panel.values()

    def protection(self) -> dict[str, Any] | None:
        """Return the repo's guards, `{target_id: bool}`, or None."""
        return None if self.security_panel is None else self.security_panel.state()

    def toggle_protection(self, target_id: str) -> None:
        """Protect or unprotect that target of the repo."""
        if self.security_panel is not None:
            self.security_panel.toggle(target_id)

    def _refilter_env(self, panel: ParamsPanel) -> None:
        """Refilter the settings when a value is marked or unmarked.

        That can add or remove keys of the settings panel
        (`AxisDef.uses_env`), and it only matters on the tab being
        looked at.
        """
        if self.current_params() is panel:
            self._filter_config(panel)

    def reload_machine(self) -> None:
        """Reread the machine keys that another form saved."""
        self.machine_panel.reload()
        if self.env_panel is not None:
            self.env_panel.reload_machine()
        else:
            self._on_env_changed(self._env_values())

    def apply_section_visibility(self) -> None:
        """Show or hide the sections by the saved preference."""
        hidden = section_visibility.hidden_sections()
        for section in self._all_sections:
            section.setHidden(self._section_ids[section] in hidden)
        self._fit_column()
        for view in self._views.values():
            view.fit_sections()

    def reload_active(self) -> None:
        """Reread what the open action queries: its repo came to view.

        Coming back to a repo is looking at the list again, as coming
        back to an action tab is (`_activate`).
        """
        tab = next((t for t in self.tabs if t.is_active), None)
        panel = None if tab is None else self._params.get(tab)
        if panel is not None:
            panel.reload_catalogs()

    def _another_open(self, section: AccordionSection) -> bool:
        """Return whether a section other than this one shows open.

        The only open section does not fold: the space it fills would be
        left empty.
        """
        return any(
            s is not section and not s.isHidden() and s.is_expanded() for s in self._all_sections
        )

    @Slot()
    def _fit_column(self) -> None:
        """Put what is left of the height right below the last open one.

        With none open, which happens when the Ver menu hides the only
        open one or when they were saved folded, the last one showing
        opens, without saving it.
        """
        shown = [s for s in self._all_sections if not s.isHidden()]
        if shown and not any(s.is_expanded() for s in shown):
            shown[-1].set_expanded(True, announce=False)
            return  # it fits again on `expanded_changed`
        # Out first: while it is in, the sections below it count one
        # more, and it would go back in one place too low.
        self._column.removeItem(self._filler)
        last = max(
            (self._column.indexOf(s) for s in shown if s.is_expanded()),
            default=self._column.count() - 1,
        )
        self._column.insertItem(last + 1, self._filler)
        # Only the filler grows: the sections keep their height.
        self._column.setStretch(last + 1, 1)

    def _show_sections_menu(self, global_pos: QPoint) -> None:
        menu = QMenu(self)
        menu.addSection(QCoreApplication.translate("TabPanel", "Secciones visibles"))
        for section in self._all_sections:
            sid = self._section_ids[section]
            item = menu.addAction(section.header.title.text().capitalize())
            item.setCheckable(True)
            item.setChecked(not section.isHidden())

            def on_toggled(visible: bool, s: str = sid) -> None:
                self._set_section_visible(s, visible)

            item.toggled.connect(on_toggled)
        menu.exec(global_pos)

    def _set_section_visible(self, section_id: str, visible: bool) -> None:
        section_visibility.set_section_hidden(section_id, not visible)
        self.sections_changed.emit()

    @Slot(dict)
    def _refresh_security_summary(self, state: dict[str, Any]) -> None:
        """Show how many targets are protected in the section's header.

        So closing it costs no information: folded it still says the one
        datum it opens for.
        """
        if self.security_section is None:
            return
        protected = len(protection.repo_protections(state))
        total = len(protection.TARGETS)
        self.security_section.set_summary(
            QCoreApplication.translate("TabPanel", "{0} de {1} protegidos").format(
                protected, total
            )
            if protected
            else QCoreApplication.translate("TabPanel", "sin seguros")
        )

    @Slot(dict)
    def _on_env_changed(self, values: dict[str, Any]) -> None:
        for panel in self._params.values():
            panel.set_env(values)

    @Slot()
    def _on_env_reloaded(self) -> None:
        """Reload the parameters too when reloading `config.env`.

        It is no courtesy: queried axes come from asking the repo's VPS,
        and `config.env` says which VPS. Rereading the file without
        rereading the axes would leave the list answered by the previous
        machine. It is forced, skipping the cache, because this is the
        «I want the state right now» path.
        """
        for panel in self._params.values():
            panel.refresh_machine()
        self._refresh_logo()

    @Slot()
    def _refresh_previews(self, *_args) -> None:
        """Ask again what each open action will do.

        A preview reads the saved `config.env`, so saving can change it:
        `DB_EXTENSIONS` or `TURN` change the packages. The secrets to
        generate read it too.
        """
        for panel in self._params.values():
            reads = any(a.source == SECRETS for a in panel.capability.axes)
            if panel.capability.preview or reads:
                panel.reload_catalogs()

    @Slot()
    def _refresh_logo(self, *_args) -> None:
        """Reread the logo: `BRAND_ICON` may have changed.

        Only a repo's form calls it: the brand's tab has no logo.
        """
        if self.root is None:
            return
        self.logo = repo_logo.resolve(self.root)
        self.welcome_logo.set_logo(self.logo)
        self.logo_changed.emit(self.logo)

    def _run(self, tab: _SubTabButton, payload: dict[str, Any]) -> None:
        """Run for real what has a body: the single point of «Ejecutar».

        What has `func` runs; what has none stays simulated, so the rail
        and panel work the same while writing (ADR-0002). The capability
        itself builds the kwargs from its declaration (ADR-0003).
        """
        console = self._consoles.get(tab)
        if console is None:
            return

        capability = registry.get_capability(payload["capability_id"])
        if capability is None:
            self._run_stub(console, payload)
            return

        # The guard goes here and not in the parameters panel because
        # this is the only point BOTH ways of running pass through: the
        # Run button and the rail's run button (`quick_run`). Placing it
        # in the panel would leave the second path with no net.
        self._guard(tab, capability, payload, console)

    def _dispatch(
        self, tab: _SubTabButton, capability: Capability, payload: dict[str, Any]
    ) -> None:
        """Run what the guard let pass, by the capability's shape."""
        console = self._consoles[tab]
        # A concurrent composite runs nothing itself: it shares out its
        # steps, which are capabilities, one per tab (ADR-0011).
        if capability.concurrent:
            self._run_concurrent(tab, capability, payload)
            return

        if capability.func is None:
            self._run_stub(console, payload)
            return

        values = self._fanout_values(capability, payload)
        if values:
            self._run_fanout(tab, capability, payload, values)
        else:
            self._run_real(tab, console, capability, capability.kwargs_from(payload))

    # --- guard by target type ---
    def _guard(
        self,
        tab: _SubTabButton,
        capability: Capability,
        payload: dict[str, Any],
        console: ConsoleView,
    ) -> None:
        """Let pass, warn or block, by `services/protection.decide`.

        What decides is not «it is destructive» but «what it breaks,
        with THESE parameters, and whether that is protected in THIS
        repo»: a dry run of `clean_artifacts` asks nothing,
        `teardown_db` against `local` does not decide the same as
        against `remote`, and a protected target does not open a door to
        skip the guard: it closes it.

        The notices open with `open()`, so the run goes on from the
        reminder's `accepted`.
        """
        project = self.project
        if self.security_panel is None or project is None:
            # The brand's tab: no target of the guards belongs to the
            # machine (`services/protection.py`).
            self._dispatch(tab, capability, payload)
            return
        decision, targets = protection.decide(self.security_panel.state(), capability.id, payload)
        if decision == protection.Decision.ALLOW:
            self._dispatch(tab, capability, payload)
            return

        if decision == protection.Decision.BLOCK:
            blocked = BlockedDialog(project, capability.name, targets, self)
            blocked.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            blocked.open()
            which = ", ".join(QCoreApplication.translate("protection", t.label) for t in targets)
            console.append_log(
                QCoreApplication.translate(
                    "TabPanel",
                    "Bloqueado: {0} toca {1} y este repo lo tiene protegido. El seguro se "
                    "quita en Configuracion, seccion Seguridad.",
                ).format(capability.name, which),
                "error",
            )
            return

        reminder = ReminderDialog(project, capability.name, targets, self)
        reminder.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        def on_accepted() -> None:
            self._dispatch(tab, capability, payload)

        def on_rejected() -> None:
            console.append_log(
                QCoreApplication.translate(
                    "TabPanel", "Cancelado: {0} no llego a correr sobre {1}."
                ).format(capability.name, project.name),
                "warn",
            )

        reminder.accepted.connect(on_accepted)
        reminder.rejected.connect(on_rejected)
        reminder.open()

    # --- sharing into tabs ---
    def _fanout_values(self, capability: Capability, payload: dict[str, Any]) -> list[str]:
        """Return the values of the axis shared into tabs, if any.

        Only for what runs live: a `many` axis of a capability that ends
        (`build_vite`) loops inside its own console, because seeing the
        builds in a row is right. Three dev servers in one console are
        not (ADR-0010).
        """
        if capability.kind != "live" or not capability.fanout:
            return []
        return list((payload.get("variants") or {}).get(capability.fanout) or [])

    def _run_fanout(
        self,
        tab: _SubTabButton,
        capability: Capability,
        payload: dict[str, Any],
        values: list[str],
    ) -> None:
        """Run one tab per checked value, each with its live process.

        The first stays in the tab Run was pressed from, only changing
        name: so the normal case, a repo with one SPA, looks the same,
        without an extra tab.
        """

        def _payload_for(value: str) -> dict[str, Any]:
            variants = dict(payload.get("variants") or {})
            variants[capability.fanout] = [value]
            return {**payload, "variants": variants}

        if capability.alone:
            running = {
                value: other
                for value in values
                for other in self._busy
                if other.title == f"{capability.name} {value}"
            }
            for value in running:
                self._consoles[tab].append_log(
                    QCoreApplication.translate(
                        "TabPanel", "{0} ya está corriendo en su pestaña."
                    ).format(value),
                    "warn",
                )
            values = [value for value in values if value not in running]
            if not values:
                self._activate(next(iter(running.values())))
                return
        first, rest = values[0], values[1:]
        self._retitle(tab, f"{capability.name} {first}")
        if rest:
            self._consoles[tab].append_log(
                QCoreApplication.translate(
                    "TabPanel", "{0} apps marcadas: una pestaña por cada una ({1})."
                ).format(len(values), ", ".join(values)),
                "info",
            )
        self._run_real(
            tab, self._consoles[tab], capability, capability.kwargs_from(_payload_for(first))
        )

        for value in rest:
            other, view = self._open(capability, value)
            self._run_real(
                other, view.console, capability, capability.kwargs_from(_payload_for(value))
            )
        self._activate(tab)

    def _run_concurrent(
        self, tab: _SubTabButton, capability: Capability, payload: dict[str, Any]
    ) -> None:
        """Run a concurrent composite: launch each step in its own tab.

        There is no `func` to call. Its steps are capabilities with
        their own button, and each starts with the parameters already
        saved for this repo: exactly what the rail's run button does, so
        `quick_run` is reused instead of rebuilding a payload by hand.

        The list's order is the dispatch's, and all that matters is that
        the backend goes first: the others wait for its endpoint from
        inside (`launchers.backend_url(wait=...)`), not by an interface
        `sleep`.
        """
        console = self._consoles[tab]
        console.append_log(
            QCoreApplication.translate(
                "TabPanel", "{0}: cada paso va a su propia pestaña."
            ).format(capability.name),
            "info",
        )
        launched = []
        for step_id in payload.get("steps") or []:
            sub_cap = registry.get_capability(step_id)
            if sub_cap is None:
                console.append_log(
                    QCoreApplication.translate("TabPanel", "paso desconocido: {0}").format(
                        step_id
                    ),
                    "warn",
                )
                continue
            # Of one shared into tabs, `alone`, only the values that run
            # are left out (`_run_fanout`).
            shared = sub_cap.alone and sub_cap.fanout
            if not shared and any(self._views[t].capability.id == step_id for t in self._busy):
                console.append_log(
                    QCoreApplication.translate("TabPanel", "{0} ya está corriendo.").format(
                        sub_cap.name
                    ),
                    "info",
                )
                continue
            console.append_log(f"→ {sub_cap.name}", "info")
            self.quick_run(sub_cap)
            launched.append(sub_cap.name)
        self._activate(tab)
        if launched:
            console.append_log(
                QCoreApplication.translate("TabPanel", "Lanzados: {0}.").format(
                    ", ".join(launched)
                ),
                "ok",
            )
        elif not payload.get("steps"):
            console.append_log(
                QCoreApplication.translate("TabPanel", "Ningún paso marcado."), "warn"
            )

    def _run_real(
        self,
        tab: _SubTabButton,
        console: ConsoleView,
        capability: Capability,
        kwargs: dict[str, Any],
        track: bool = True,
    ) -> None:
        """Run a capability for real.

        `track=False` is for what runs *inside* a foreign tab: the ✕
        stopping an orphan emulator must not pass as the tab's owner, or
        closing it would stop the shutdown and not the emulator that tab
        launched.
        """
        console.append_log("─" * 46, "info")
        # The start and the end reach a screen reader wherever the focus
        # is: a task runs while one looks at something else.
        announce(
            self.window(),
            QCoreApplication.translate("TabPanel", "Ejecutando {0}").format(tab.title),
        )
        panel = self._params.get(tab)
        if panel is not None:
            panel.run_btn.setEnabled(False)
            if panel.dry_btn is not None:
                panel.dry_btn.setEnabled(False)

        assert capability.func is not None
        runner = TaskRunner(capability.id, self.project, capability.func, kwargs)
        if track:
            self._busy[tab] = runner
        runner.logged.connect(console.append_log)
        # What the task publishes with `ctx.serve()`: the bar with the
        # URL and, if the capability declares `view='web'`, the browser
        # of this same tab.
        view = self._views.get(tab)
        if view is not None:
            runner.serve_requested.connect(view.set_endpoint)
            runner.attached.connect(view.show_attached)

        # The log book does not exist yet (`services/store.py`,
        # docs/arquitectura/30_riesgos_y_pendientes.md): until it does,
        # a note is not lost but left marked in the console.
        def on_note(entry: str) -> None:
            console.append_log(f"✱ {entry}", "ok")

        def on_ask(question: str, shape: str, danger: bool, expect: str) -> None:
            self._answer_task(runner, question, shape, danger, expect)

        runner.noted.connect(on_note)
        runner.ask_requested.connect(on_ask)

        def _on_done(ok: bool) -> None:
            console.append_log(
                QCoreApplication.translate("TabPanel", "Hecho")
                if ok
                else QCoreApplication.translate("TabPanel", "Terminó con errores"),
                "ok" if ok else "error",
            )
            ending = (
                QCoreApplication.translate("TabPanel", "{0}: hecho")
                if ok
                else QCoreApplication.translate("TabPanel", "{0}: terminó con errores")
            )
            announce(self.window(), ending.format(tab.title), urgent=not ok)
            # The process died: the URL stops being offered as alive and
            # the tab returns to the console, where the reason is.
            if view is not None:
                view.endpoint_down()
            self._runners.discard(runner)
            if self._busy.get(tab) is runner:
                self._busy.pop(tab, None)
            if panel is not None:
                panel.refresh_run_state()
            # What the task delivered is a repo
            # (`Capability.opens_repo`): the window opens it as a tab.
            # The capability declares that its result is a repo folder
            # and the interface does the rest: no button id is written
            # here.
            if ok and capability.opens_repo and runner.result:
                self.repo_ready.emit(str(runner.result))
            # A task that wrote `config.env` leaves the form showing the
            # old value, and Save would write it back.
            # One that failed may have written it before failing.
            if capability.writes_config and self.env_panel is not None:
                if ok:
                    self.env_panel.reload()
                else:
                    self.env_panel.take_written()
            if capability.group == "Runners":
                self.runners_changed.emit()
            elif ok and capability.starts_runs:
                QTimer.singleShot(self.RUNS_DELAY, self.runners_changed.emit)
            if capability.group == "SDKs" and "android" in capability.tools:
                # The SDK changed: its catalogs of devices and images
                # are asked again (`services/cache.py`).
                android.forget_catalogs()
            if capability.is_machine_wide:
                # Installing an SDK changes the machine's environment:
                # the bar's indicators have to reflect it now, not on
                # the next start.
                self.machine_changed.emit()
            # A task changes exactly what its group's panels list:
            # creating an AVD, the AVDs; choosing the machines of the
            # runners, the one each system has. They reread, skipping
            # the cache.
            for other in self._params.values():
                if other.capability.group == capability.group:
                    other.refresh_machine()
            # Creating or deleting the distro changes where it is.
            self.machine_panel.refresh_defaults()

        runner.finished_ok.connect(_on_done)
        # live reference while the thread runs
        self._runners.add(runner)
        runner.start()

    def _answer_task(
        self, runner: TaskRunner, question: str, shape: str, danger: bool, expect: str
    ) -> None:
        """Answer a task's question, on the interface thread.

        Four dialogs, chosen by what the task expects back
        (`services/context.py::ASK_*`) and not by how the question
        looks:

        - `expect`: an exact text has to be typed (deleting a database,
          overwriting a folder). A text field: the friction is the
          point.
        - `ASK_SECRET`: a datum that should not show while typing.
        - `ASK_TEXT`: a datum the task cannot deduce and that belongs
          neither to this repo nor this machine, so it has nowhere to be
          saved: a new SPA's folder name differs each time.
        - the rest: yes/no, with the dangerous button not the default,
          so one Enter too many discards nothing.

        It always calls `provide_answer`, also when the dialog closes
        with the X: without that the task stays waiting for an answer
        that never comes. An empty answer is a «no» for `confirm`. The
        dialogs open with `open()`, and the answer goes from their
        `finished`.
        """
        if expect or shape in (context.ASK_SECRET, context.ASK_TEXT):
            dialog = QInputDialog(self)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.setWindowTitle(
                QCoreApplication.translate("TabPanel", "Confirmar")
                if expect
                else QCoreApplication.translate("TabPanel", "Dato requerido")
            )
            dialog.setLabelText(question)
            if not expect and shape == context.ASK_SECRET:
                dialog.setTextEchoMode(QLineEdit.EchoMode.Password)
            # Cancelling is not answering empty: for some questions
            # empty means «use the derived value»
            # (`services/context.py::ASK_CANCELLED`).
            cancelled = "" if expect else context.ASK_CANCELLED

            def on_text(result: int) -> None:
                accepted = result == QDialog.DialogCode.Accepted.value
                runner.provide_answer(dialog.textValue() if accepted else cancelled)

            dialog.finished.connect(on_text)
            dialog.open()
            return

        box = QMessageBox(self)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.setIcon(QMessageBox.Icon.Warning if danger else QMessageBox.Icon.Question)
        box.setWindowTitle(
            QCoreApplication.translate("TabPanel", "Confirmar")
            if danger
            else QCoreApplication.translate("TabPanel", "Pregunta")
        )
        box.setText(question)
        yes = box.addButton(
            QCoreApplication.translate("TabPanel", "Sí"), QMessageBox.ButtonRole.YesRole
        )
        no = box.addButton(
            QCoreApplication.translate("TabPanel", "No"), QMessageBox.ButtonRole.NoRole
        )
        box.setDefaultButton(no)

        def on_button(_result: int) -> None:
            # Only «Sí» is a yes: closing it any other way is a no.
            runner.provide_answer("si" if box.clickedButton() is yes else "no")

        box.finished.connect(on_button)
        box.open()

    def _run_stub(self, console: ConsoleView, payload: dict[str, Any]) -> None:
        """Simulate the run: report exactly what would run.

        A stub, ADR-0002.
        """
        console.append_log("─" * 46, "info")

        variants = {k: v for k, v in payload["variants"].items() if v}
        for name, values in variants.items():
            console.append_log(f"{name}: {', '.join(values)}", "info")
        for name, value in payload["options"].items():
            console.append_log(f"{name}: {value}", "info")

        combos = 1
        for values in variants.values():
            combos *= max(1, len(values))
        steps = payload["steps"]
        console.append_log(
            QCoreApplication.translate("TabPanel", "{0} paso(s) × {1} variante(s)").format(
                len(steps), combos
            ),
            "info",
        )

        for step_id in steps:
            for _ in range(combos):
                pass
            console.append_log(
                QCoreApplication.translate(
                    "TabPanel", "paso «{0}» — no implementado (stub)"
                ).format(step_id),
                "warn",
            )

        if payload["missing_env"]:
            ending = QCoreApplication.translate("TabPanel", "faltan claves: {0}").format(
                settings.names(payload["missing_env"])
            )
            console.append_log(ending, "error")
        else:
            ending = QCoreApplication.translate("TabPanel", "Simulación completada")
            console.append_log(ending, "ok")
        announce(self.window(), ending, urgent=bool(payload["missing_env"]))
