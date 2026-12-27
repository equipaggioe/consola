"""The view of «Leer convenciones» (ADR-0144).

A tree at left, the map: pages, sections and conventions, one section
open at a time, with its filters. At right one convention alone, with
what surrounds it below: what changed since it was read, its contract,
the ADRs that name its section and the part of its source.

What it writes of the user is which ones were read, are doubtful or are
to discuss, through `services/readings.py`. «Editar…» and «Mover…»
change canone, each through its dialog (ADR-0148).

«Mapa» changes it for the map of the open repos (`compliance_view.py`),
whose answers the reader also shows, for the section one reads, and
«Comparar», for two sections side by side (`compare_view.py`).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote, unquote

from PySide6.QtCore import QCoreApplication, QModelIndex, Qt, QUrl, Signal, Slot
from PySide6.QtGui import (
    QAction,
    QBrush,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QKeySequence,
    QPalette,
    QShortcut,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QStackedWidget,
    QStyledItemDelegate,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.dialogs.change_dialog import ChangeDialog
from app.dialogs.edit_dialog import EditDialog
from app.dialogs.move_dialog import MoveDialog
from app.models.conventions_model import FLAGS, SIGNS, STATES, ConventionsModel, section_name
from app.services import compliance, conventions, editing, goals, readings
from app.services.announce import announce
from app.services.compliance import Row
from app.services.conventions import Convention, Library, Page, Section
from app.services.errors import TaskError
from app.services.goals import Goal
from app.services.overlaps import Overlaps
from app.services.palettes import NEUTRAL, Palette
from app.theme import Colors, Fonts, Metrics, Spacing, mono
from app.widgets.browser_view import open_external
from app.widgets.compare_view import CompareView
from app.widgets.compliance_view import ComplianceView
from app.widgets.elided_label import ElidedLabel
from app.widgets.link_browser import LinkBrowser
from app.widgets.splitter import Splitter

# The values of the closed lists that are not a state or a source.
_ALL = "all"
_LEFT = "left"  # unread or changed
_CHOSEN = "chosen"
# Unread or changed, those in force in more repos first.
_WEIGHED = "weighed"
# Like another one, of another section.
_ALIKE = "alike"
_OWN = "own"
_ADOPTED = "adopted"

# A link of the view itself: the conventions that name this.
_TERM = "term:"
_MAP = "map:"
# One of `Library.conventions`, by its place, to read or to compare.
_READ = "read:"
_BESIDE = "beside:"
# A path from the root of canone, in what the view writes.
_ROOT = "/"
# A name in code, or a link, whose text is left as it is.
_CODE = re.compile(rf"(?P<link>{conventions.LINK.pattern})|`(?P<code>[^`\n]+)`")


def _with_terms(text: str) -> str:
    """Return the Markdown with each name in code as a link to it."""
    if "```" in text:
        return text

    def term(match: re.Match[str]) -> str:
        code = match["code"]
        return match[0] if code is None else f"[`{code}`]({_TERM}{quote(code, safe='')})"

    return _CODE.sub(term, text)


class ConventionsView(QWidget):
    """The tree of conventions and the one that is being read."""

    # What the header of its section sums up: the text, its tooltip and
    # whether it warns.
    said = Signal(str, str, bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        """Build the view, with no conventions yet."""
        super().__init__(parent)
        self.setFont(theme.font(Fonts.SIZE_SM))
        self.pal = NEUTRAL
        self._chips: list[QPushButton] = []
        self._library: Library | None = None
        self._marks: dict[readings.Key, readings.Mark] = {}
        self._flags: dict[str, set[readings.Key]] = {flag: set() for flag in FLAGS}
        self._overlaps = Overlaps(())
        self._goals: list[Goal] = []
        self.current: Convention | None = None
        # While the tree is rebuilt, its current row is not a choice.
        self._filling = False

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self._split = Splitter(
            Qt.Orientation.Horizontal,
            QCoreApplication.translate("ConventionsView", "Ancho del árbol"),
        )
        self._split.setChildrenCollapsible(False)
        self._split.setHandleWidth(1)
        self._split.addWidget(self._build_tree())
        self._split.addWidget(self._build_reader())
        self._split.setStretchFactor(0, 0)
        self._split.setStretchFactor(1, 1)
        self._split.setSizes([340, 860])
        self.map = ComplianceView(reads=True)
        self.map.said.connect(self._on_map_said)
        self.map.done.connect(self._on_reports)
        self.map.read_requested.connect(self._read_row)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._split)
        self.stack.addWidget(self.map)
        self.compare = CompareView()
        self.compare.closed.connect(self._show_reader)
        self.compare.followed.connect(self._leave_compare)
        self.stack.addWidget(self.compare)
        root.addWidget(self.stack)
        # It goes in the header of its section (`tab_view.py`).
        self.map_btn = self._chip("", "", self._toggle_map)
        self._name_map()
        self._add_shortcuts()
        self._restyle()
        self._show_current()

    # --- building ---
    def _build_tree(self) -> QWidget:
        self._side = QFrame()
        self._side.setMinimumWidth(240)
        column = QVBoxLayout(self._side)
        column.setContentsMargins(Spacing.SM, Spacing.SM, Spacing.SM, Spacing.SM)
        column.setSpacing(6)

        self.needle = QLineEdit()
        name = QCoreApplication.translate("ConventionsView", "Filtrar convenciones")
        self.needle.setPlaceholderText(f"{name}…")
        self.needle.setAccessibleName(name)
        self.needle.setClearButtonEnabled(True)
        # Qt's clear action has no text, so its button would have no
        # name. The object name is Qt's.
        clear = self.needle.findChild(QAction, "_q_qlineeditclearaction")
        if clear is None:
            raise RuntimeError("QLineEdit has no clear action")
        clear.setText(QCoreApplication.translate("ConventionsView", "Borrar el texto"))
        self.needle.setFixedHeight(Metrics.FIELD)
        self.needle.textChanged.connect(self._apply_filter)

        self.state = self._list(QCoreApplication.translate("ConventionsView", "Lectura"))
        for value, text in (
            (_ALL, QCoreApplication.translate("ConventionsView", "Todas")),
            (_LEFT, QCoreApplication.translate("ConventionsView", "Por leer")),
            (
                _WEIGHED,
                QCoreApplication.translate("ConventionsView", "Por leer, las más usadas primero"),
            ),
            (readings.UNREAD, QCoreApplication.translate("ConventionsView", "Sin leer")),
            (readings.CHANGED, QCoreApplication.translate("ConventionsView", "Releer")),
            (readings.READ, QCoreApplication.translate("ConventionsView", "Leídas")),
            (readings.DOUBTFUL, QCoreApplication.translate("ConventionsView", "Dudosas")),
            (readings.DISCUSS, QCoreApplication.translate("ConventionsView", "Por discutir")),
            (_ALIKE, QCoreApplication.translate("ConventionsView", "Parecidas a otra")),
            (_CHOSEN, QCoreApplication.translate("ConventionsView", "Seleccionadas")),
        ):
            self.state.addItem(text, value)
        self.state.activated.disconnect(self._apply_filter)
        self.state.activated.connect(self._start_over)
        self.origin = self._list(QCoreApplication.translate("ConventionsView", "Origen"))
        lists = QHBoxLayout()
        lists.setSpacing(6)
        lists.addWidget(self.state, 1)
        lists.addWidget(self.origin, 1)

        self.goal = self._list(QCoreApplication.translate("ConventionsView", "Objetivo"))
        self.contract = QCheckBox(
            QCoreApplication.translate("ConventionsView", "Solo secciones con contrato")
        )
        self.contract.setToolTip(
            QCoreApplication.translate(
                "ConventionsView",
                "Las que cumplen una sección de transversal.md o de autenticacion.md",
            )
        )
        self.contract.toggled.connect(self._apply_filter)

        self.model = ConventionsModel(self)
        self.model.chosen_changed.connect(self._on_chosen)
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setAccessibleName(QCoreApplication.translate("ConventionsView", "Convenciones"))
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(14)
        self.tree.setUniformRowHeights(True)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tree.header().setMinimumSectionSize(1)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setStretchLastSection(False)
        theme.focus_frame(self.tree)
        self.tree.clicked.connect(self._on_clicked)
        self.tree.expanded.connect(self._fold_others)
        self.tree.selectionModel().currentChanged.connect(self._on_row)

        self.copy_btn = self._chip("", "", self.copy)
        self.drop_btn = self._chip(
            QCoreApplication.translate("ConventionsView", "Desmarcar"),
            QCoreApplication.translate("ConventionsView", "Desmarcar todas las casillas"),
            self.model.clear_chosen,
        )
        foot = QHBoxLayout()
        foot.setSpacing(6)
        foot.addWidget(self.copy_btn)
        foot.addWidget(self.drop_btn)
        foot.addStretch(1)

        column.addWidget(self.needle)
        column.addWidget(self.goal)
        column.addLayout(lists)
        column.addWidget(self.contract)
        column.addWidget(self.tree, 1)
        column.addLayout(foot)
        return self._side

    def _build_reader(self) -> QWidget:
        side = QWidget()
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)

        self._head = QFrame()
        head = QHBoxLayout(self._head)
        head.setContentsMargins(Spacing.MD, 6, Spacing.MD, 6)
        self.place = ElidedLabel(keep=0)
        self.place.setFont(theme.font(Fonts.SIZE_SM, QFont.Weight.DemiBold))
        self.reading = ElidedLabel()
        self.reading.setFont(theme.font(Fonts.SIZE_XS))
        head.addWidget(self.place, 1)
        head.addWidget(self.reading)

        self.text = self._browser(
            QCoreApplication.translate("ConventionsView", "Convención"), Fonts.SIZE_BASE
        )
        self.context = self._browser(
            QCoreApplication.translate("ConventionsView", "Fuente y relaciones"), Fonts.SIZE_SM
        )
        self._pages = Splitter(
            Qt.Orientation.Vertical,
            QCoreApplication.translate("ConventionsView", "Alto de la convención"),
        )
        self._pages.setChildrenCollapsible(False)
        self._pages.setHandleWidth(1)
        self._pages.addWidget(self.text)
        self._pages.addWidget(self.context)
        self._pages.setSizes([400, 400])

        self._foot = QFrame()
        foot = QHBoxLayout(self._foot)
        foot.setContentsMargins(Spacing.MD, 6, Spacing.MD, 6)
        foot.setSpacing(6)
        self.back_btn = self._chip(
            "‹",
            QCoreApplication.translate("ConventionsView", "La convención anterior (Alt+←)"),
            self.go_back,
        )
        self.count = QLabel()
        self.count.setFont(theme.font(Fonts.SIZE_XS))
        self.next_btn = self._chip(
            "›",
            QCoreApplication.translate("ConventionsView", "La convención siguiente (Alt+→)"),
            self.go_next,
        )
        self.compare_btn = self._chip(
            QCoreApplication.translate("ConventionsView", "Comparar"),
            QCoreApplication.translate(
                "ConventionsView", "Ver su sección al lado de la de otra página"
            ),
            self._compare,
        )
        self.change_menu = QMenu(self)
        for text, slot in (
            (QCoreApplication.translate("ConventionsView", "Editar…"), self._edit),
            (QCoreApplication.translate("ConventionsView", "Mover…"), self._move),
            (
                QCoreApplication.translate("ConventionsView", "Abrir la página en VS Code"),
                self._open_page,
            ),
        ):
            self.change_menu.addAction(text, slot)
        self.move_action = self.change_menu.actions()[1]
        self.change_btn = self._chip(
            QCoreApplication.translate("ConventionsView", "Cambiar ▾"),
            QCoreApplication.translate(
                "ConventionsView", "Editarla, moverla o abrir su página en su línea"
            ),
            self._show_changes,
        )
        self.section_btn = self._chip("", "", self._toggle_section)
        self.flag_btns = {
            flag: self._chip(sign, "", lambda _on=False, flag=flag: self._toggle_flag(flag))
            for flag, sign in SIGNS.items()
        }
        self.read_btn = QPushButton()
        self.read_btn.setFixedHeight(Metrics.TARGET)
        self.read_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.read_btn.clicked.connect(self.toggle_read)
        for pager in (self.back_btn, self.next_btn):
            pager.setAccessibleName(pager.toolTip())
            pager.setFixedWidth(Metrics.TARGET)
        for widget in (self.back_btn, self.count, self.next_btn):
            foot.addWidget(widget)
        foot.addStretch(1)
        for flag_btn in self.flag_btns.values():
            flag_btn.setCheckable(True)
            flag_btn.setFixedWidth(Metrics.TARGET + Spacing.XS)
            foot.addWidget(flag_btn)
        foot.addWidget(self.read_btn)
        for button in (self.section_btn, self.compare_btn, self.change_btn):
            head.addWidget(button)

        column.addWidget(self._head)
        column.addWidget(self._pages, 1)
        column.addWidget(self._foot)
        return side

    def _list(self, name: str) -> QComboBox:
        combo = QComboBox()
        combo.setAccessibleName(name)
        combo.setToolTip(name)
        combo.setFixedHeight(Metrics.FIELD)
        combo.setMaxVisibleItems(18)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(9)
        combo.setItemDelegate(QStyledItemDelegate(combo))
        combo.activated.connect(self._apply_filter)
        return combo

    def _browser(self, name: str, size: int) -> LinkBrowser:
        page = LinkBrowser(name, size)
        page.anchorClicked.connect(self._follow)
        return page

    def _chip(self, text: str, tip: str, slot: Callable[[], None]) -> QPushButton:
        btn = QPushButton(text)
        btn.setToolTip(tip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFixedHeight(Metrics.TARGET)
        btn.setProperty(theme.CHIP_BUTTON, True)
        btn.setFont(theme.font(Fonts.SIZE_XS))
        self._chips.append(btn)
        btn.clicked.connect(slot)
        return btn

    def _add_shortcuts(self) -> None:
        for keys, slot in (
            ("Ctrl+M", self.toggle_read),
            ("Alt+Right", self.go_next),
            ("Alt+Left", self.go_back),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)

    # --- color ---
    def set_palette(self, pal: Palette) -> None:
        """Repaint with the palette of the repo."""
        self.pal = pal
        self._restyle()
        self._show_current()

    def _restyle(self) -> None:
        table = theme.TABLE.on(self.pal)
        colors = theme.CANVAS.on(self.pal).palette()
        colors.setColor(QPalette.ColorRole.Base, table.bg)
        colors.setColor(QPalette.ColorRole.Highlight, table.hover)
        colors.setColor(QPalette.ColorRole.HighlightedText, table.fg)
        self.tree.setPalette(colors)
        theme.TABLE_TREE.on(self.pal).dress(self._side)
        for page in (self.text, self.context):
            page.setPalette(theme.CANVAS.on(self.pal).palette())
        theme.TOOL_BAR.on(self.pal).band(self._head, "bottom")
        theme.TOOL_BAR.on(self.pal).band(self._foot, "top")
        theme.HINT.on(self.pal).dress(self.count)
        for field in (self.needle, self.goal, self.state, self.origin):
            theme.FIELD.on(self.pal).dress(field, fill=False)
        self.map.set_palette(self.pal)
        self.compare.set_palette(self.pal)
        for chip in self._chips:
            theme.CHIP.on(self.pal).dress(chip, fill=False)
        theme.ACCENT_BUTTON.on(self.pal).dress(self.read_btn, fill=False)

    # --- what it shows ---
    def set_library(self, library: Library) -> None:
        """Show what a reading of canone found."""
        self._library = library
        self._overlaps = Overlaps(library.conventions)
        self._goals = goals.read(library.root, library.pages)
        self._fill_goals()
        self._fill_origins(library)
        self.compare.set_library(library, self._overlaps)
        self._read_marks()
        self._apply_filter()

    def refresh(self) -> None:
        """Read again what changed since the tab last showed."""
        library = self._library
        if library is None:
            return
        if conventions.stamp(library.root) != library.stamp:
            self.set_library(conventions.read(library.root))
        else:
            self._read_marks()
            self._apply_filter()
        if self.showing_map:
            self._verify()

    # --- the map ---
    @property
    def showing_map(self) -> bool:
        """Return whether the map takes the place of the reader."""
        return self.stack.currentWidget() is self.map

    @Slot()
    def _toggle_map(self) -> None:
        """Change between the reader and the map, which verifies."""
        self.stack.setCurrentWidget(self._split if self.showing_map else self.map)
        self._name_map()
        if self.showing_map:
            self._verify()
        else:
            self._say_marks()

    # --- side by side ---
    @Slot()
    def _compare(self) -> None:
        if self.current is not None:
            self._open_compare(self.current)

    def _open_compare(self, item: Convention, other: Convention | None = None) -> None:
        self.compare.compare(item, other)
        self.stack.setCurrentWidget(self.compare)
        self.compare.texts[0].setFocus()

    @Slot()
    def _show_reader(self) -> None:
        self.stack.setCurrentWidget(self._split)
        self.compare_btn.setFocus()

    @Slot(str, str)
    def _leave_compare(self, page: str, target: str) -> None:
        """Follow a link of a side, in the reader if it opens here."""
        if self._open_link(page, unquote(target)):
            self.stack.setCurrentWidget(self._split)

    def _name_map(self) -> None:
        if self.showing_map:
            self.map_btn.setText(QCoreApplication.translate("ConventionsView", "Leer"))
            self.map_btn.setToolTip(
                QCoreApplication.translate("ConventionsView", "Volver a la convención")
            )
        else:
            self.map_btn.setText(QCoreApplication.translate("ConventionsView", "Mapa de repos"))
            self.map_btn.setToolTip(
                QCoreApplication.translate(
                    "ConventionsView", "Verificar qué repos abiertos siguen cada convención"
                )
            )

    def _verify(self) -> None:
        assert self._library is not None
        canone = self._library.root
        self.map.verify(canone, compliance.open_repos(canone))

    @Slot(str, str, bool)
    def _on_map_said(self, text: str, tip: str, warn: bool) -> None:
        if self.showing_map:
            self.said.emit(text, tip, warn)

    @Slot()
    def _on_reports(self) -> None:
        """Show the new answers where the reader uses them."""
        if self.state.currentData() == _WEIGHED:
            self._start_over()
        elif self.current is not None:
            self._write_context(self.current, self._marks[self.current.key])

    @Slot(object)
    def _read_row(self, row: Row) -> None:
        """Read what the map chose: a section, or one convention."""
        assert self._library is not None
        self._toggle_map()
        if not isinstance(row, Convention):
            self.go_to(row[0], conventions.slug(row[1]))
            return
        self.go_to(row.page, conventions.slug(row.section))
        # canone may have changed between the reading and the answer.
        same = (item for item in self._library.conventions if item.key == row.key)
        self.current = next(same, self.current)
        self._apply_filter()

    def _fill_goals(self) -> None:
        chosen = self.goal.currentText()
        self.goal.clear()
        self.goal.addItem(QCoreApplication.translate("ConventionsView", "Para cualquier objetivo"))
        self.goal.insertSeparator(1)
        for goal in self._goals:
            self.goal.addItem(goal.name, goal)
        self.goal.setCurrentIndex(max(0, self.goal.findText(chosen)))
        self.goal.view().setMinimumWidth(self.goal.view().sizeHintForColumn(0) + 24)

    def _fill_origins(self, library: Library) -> None:
        chosen = self.origin.currentData() or _ALL
        self.origin.clear()
        for value, text in (
            (_ALL, QCoreApplication.translate("ConventionsView", "Todo origen")),
            (_OWN, QCoreApplication.translate("ConventionsView", "Propias")),
            (_ADOPTED, QCoreApplication.translate("ConventionsView", "Adoptadas")),
        ):
            self.origin.addItem(text, value)
        self.origin.insertSeparator(self.origin.count())
        paths = {source.path for item in library.conventions for source in item.sources}
        for path in sorted(paths):
            self.origin.addItem(path.removeprefix(conventions.SOURCES), path)
        # A source that no convention cites any more is no filter.
        self.origin.setCurrentIndex(max(0, self.origin.findData(chosen)))
        self.origin.view().setMinimumWidth(self.origin.view().sizeHintForColumn(0) + 24)

    def _read_marks(self) -> None:
        assert self._library is not None
        items = self._library.conventions
        try:
            self._marks = readings.compare(items, readings.load())
            # One that was rewritten keeps them: the doubt may stay.
            self._flags = {
                flag: {
                    key
                    for key, mark in readings.compare(items, readings.load(flag)).items()
                    if mark.state != readings.UNREAD
                }
                for flag in FLAGS
            }
        except TaskError as error:
            self._fail(str(error))
            return
        self._say_marks()

    def _fail(self, text: str) -> None:
        self.said.emit(text, "", True)
        announce(self.window(), text, urgent=True)

    def _say_marks(self) -> None:
        """Sum up what is left to read, unless the map shows."""
        if self.showing_map:
            return
        states = [mark.state for mark in self._marks.values()]
        unread, changed = states.count(readings.UNREAD), states.count(readings.CHANGED)
        text = QCoreApplication.translate("ConventionsView", "{0} sin leer").format(
            self.locale().toString(unread)
        )
        if changed:
            text += " · " + QCoreApplication.translate("ConventionsView", "{0} por releer").format(
                self.locale().toString(changed)
            )
        self.said.emit(text, "", False)

    # --- the filter ---
    def _matches(self, item: Convention, needle: str) -> bool:
        state, origin = self.state.currentData(), self.origin.currentData()
        mark = self._marks[item.key].state
        goal = self.goal.currentData()
        if goal is not None and not goal.takes(item):
            return False
        if state == _CHOSEN:
            if item.key not in self.model.chosen:
                return False
        elif state in FLAGS:
            if item.key not in self._flags[state]:
                return False
        elif state == _ALIKE:
            if not self._overlaps.of(item):
                return False
        elif state in (_LEFT, _WEIGHED):
            if mark == readings.READ:
                return False
        elif state != _ALL and mark != state:
            return False
        sources = item.sources if origin != _ALL else []
        if origin == _OWN:
            if sources:
                return False
        elif origin == _ADOPTED:
            if not sources:
                return False
        elif origin != _ALL and all(source.path != origin for source in sources):
            return False
        return needle in item.text.casefold()

    @Slot()
    def _apply_filter(self) -> None:
        """Fill the tree with what the filters let through.

        The one being read stays if it is still there; if not, the
        first one shows.
        """
        library = self._library
        if library is None or not self._marks:
            return
        needle = self.needle.text().strip().casefold()
        shown = {
            item.key
            for page in library.pages
            for section in page.sections
            if section.has_contract or not self.contract.isChecked()
            for item in section.conventions
            if self._matches(item, needle)
        }
        self._filling = True
        self.model.set_pages(self._ordered(library.pages), shown, self._marks, self._flags)
        self._filling = False
        visible = self.model.visible()
        if self.current is None or self.current.key not in shown:
            self.current = visible[0] if visible else None
        self._select_current()
        self._show_current()
        self._on_chosen()

    @Slot()
    def _start_over(self) -> None:
        """Read the first one, in the order that says what to read."""
        if self.state.currentData() == _WEIGHED:
            self.current = None
        self._apply_filter()

    def _ordered(self, pages: list[Page]) -> list[Page]:
        """Return the pages in order, or those most in force first.

        Without the answers of the repos yet, it asks for them.
        """
        if self.state.currentData() != _WEIGHED:
            return pages
        reports = list(self.map.reports.values())
        if not reports:
            self._verify()
            return pages

        def weight(section: Section) -> int:
            return -compliance.applied(reports, (section.page, section.title))

        ordered = [Page(p.name, p.title, sorted(p.sections, key=weight)) for p in pages]
        return sorted(ordered, key=lambda page: min(map(weight, page.sections)))

    def _select_current(self) -> None:
        """Open the tree where the one being read is."""
        if self.current is None:
            return
        index = self.model.index_of(self.current)
        self._filling = True
        self.tree.expand(index.parent().parent())
        self.tree.expand(index.parent())
        self.tree.setCurrentIndex(index)
        self.tree.scrollTo(index)
        self._filling = False

    @Slot(QModelIndex)
    def _fold_others(self, index: QModelIndex) -> None:
        """Keep one page and one section open: the rest is the map."""
        for row in range(self.model.rowCount(index.parent())):
            if row != index.row():
                self.tree.collapse(self.model.index(row, 0, index.parent()))
        # A convention has no count: its text takes that column too.
        for row in range(self.model.rowCount(index)):
            if self.model.convention(self.model.index(row, 0, index)) is not None:
                self.tree.setFirstColumnSpanned(row, index, True)

    @Slot(QModelIndex)
    def _on_clicked(self, index: QModelIndex) -> None:
        # A click on a group opens it; its arrow folds it.
        if self.model.convention(index) is None:
            self.tree.expand(index.siblingAtColumn(0))

    @Slot(QModelIndex)
    def _on_row(self, index: QModelIndex) -> None:
        item = self.model.convention(index)
        if item is not None and not self._filling:
            self.current = item
            self._show_current()

    # --- the one being read ---
    @Slot()
    def go_next(self) -> None:
        """Read the next one of the tree."""
        self._step(1)

    @Slot()
    def go_back(self) -> None:
        """Read the previous one of the tree."""
        self._step(-1)

    def _step(self, by: int) -> None:
        visible = self.model.visible()
        at = self._position(visible)
        if at is not None and 0 <= at + by < len(visible):
            self.current = visible[at + by]
            self._select_current()
            self._show_current()

    def _position(self, visible: list[Convention]) -> int | None:
        keys = [item.key for item in visible]
        key = self.current.key if self.current is not None else None
        return keys.index(key) if key in keys else None

    def _show_current(self) -> None:
        item = self.current
        visible = self.model.visible()
        at = self._position(visible) if item is not None else None
        for button in (
            self.compare_btn,
            self.change_btn,
            self.section_btn,
            self.read_btn,
        ):
            button.setEnabled(item is not None)
        self._show_flags(item)
        # The order of the rest is part of what they say.
        self.move_action.setEnabled(item is not None and editing.can_move(item))
        self.back_btn.setEnabled(at is not None and at > 0)
        self.next_btn.setEnabled(at is not None and at + 1 < len(visible))
        self.count.setText(
            ""
            if at is None
            else QCoreApplication.translate("ConventionsView", "{0} de {1}").format(
                self.locale().toString(at + 1), self.locale().toString(len(visible))
            )
        )
        if item is None:
            self.place.set_full("")
            self.reading.set_full("")
            self.context.clear()
            empty = QCoreApplication.translate(
                "ConventionsView", "Ninguna convención con este filtro."
            )
            self.text.setPlainText("" if self._library is None else empty)
            self._name_buttons("", True)
            return
        mark = self._marks[item.key]
        place = f"{item.page} › {section_name(item.section)}"
        if item.heading and item.heading != item.section:
            place += f" › {conventions.plain(item.heading)}"
        self.place.set_full(place)
        self.reading.set_full(QCoreApplication.translate("conventions_model", STATES[mark.state]))
        theme.ink(
            self.reading,
            Colors.WARNING if mark.state == readings.CHANGED else Colors.ON_SURFACE_VARIANT,
        )
        lead = f"> {_with_terms(item.lead)}\n\n" if item.lead else ""
        self._write(self.text, lead + _with_terms(item.body))
        self._write_context(item, mark)
        self._name_buttons(mark.state, self._section_left(item))

    def _show_flags(self, item: Convention | None) -> None:
        """Fill the chips of the marks that this one has."""
        for flag, button in self.flag_btns.items():
            on = item is not None and item.key in self._flags[flag]
            button.setEnabled(item is not None)
            button.setChecked(on)
            (theme.CHIP_ON if on else theme.CHIP).on(self.pal).dress(button, fill=False)
            name = QCoreApplication.translate("conventions_model", FLAGS[flag])
            button.setAccessibleName(name)
            does = (
                QCoreApplication.translate("ConventionsView", "{0}: quitarle esta marca")
                if on
                else QCoreApplication.translate(
                    "ConventionsView", "{0}: marcarla, sin cambiar si está leída"
                )
            )
            button.setToolTip(does.format(name))

    def _name_buttons(self, state: str, left: bool) -> None:
        """Name the marking buttons by what a click does now."""
        read = state == readings.READ
        self.read_btn.setText(
            QCoreApplication.translate("ConventionsView", "Quitar marca")
            if read
            else QCoreApplication.translate("ConventionsView", "Leída ›")
        )
        self.read_btn.setToolTip(
            QCoreApplication.translate("ConventionsView", "Volver a dejarla sin leer (Ctrl+M)")
            if read
            else QCoreApplication.translate(
                "ConventionsView", "Marcarla como leída y pasar a la siguiente (Ctrl+M)"
            )
        )
        self.section_btn.setText(
            QCoreApplication.translate("ConventionsView", "Sección leída")
            if left
            else QCoreApplication.translate("ConventionsView", "Quitar marca de la sección")
        )
        self.section_btn.setToolTip(
            QCoreApplication.translate(
                "ConventionsView", "Marcar como leídas todas las de esta sección"
            )
            if left
            else QCoreApplication.translate(
                "ConventionsView", "Volver a dejar sin leer todas las de esta sección"
            )
        )

    def _write(self, page: LinkBrowser, text: str) -> None:
        """Show Markdown, with the names in code as links to them."""
        page.setMarkdown(text)
        self._paint_links(page.document())

    def _paint_links(self, document: QTextDocument) -> None:
        """Paint the links in the accent of the repo.

        Qt gives them that of the app. A name in code is not underlined
        or a page would be all lines.
        """
        found: list[tuple[int, int, str]] = []
        block = document.begin()
        while block.isValid():
            piece = block.begin()
            while not piece.atEnd():
                fragment = piece.fragment()
                href = fragment.charFormat().anchorHref()
                if href:
                    term = fragment.text() if href.startswith(_TERM) else ""
                    found.append((fragment.position(), fragment.length(), term))
                piece += 1
            block = block.next()
        cursor = QTextCursor(document)
        for start, length, term in found:
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            look = QTextCharFormat()
            look.setForeground(QBrush(self.pal.accent))
            look.setFontUnderline(not term)
            if term:
                look.setToolTip(
                    QCoreApplication.translate(
                        "ConventionsView", "Ver las convenciones que nombran «{0}»"
                    ).format(term)
                )
            cursor.mergeCharFormat(look)

    # --- what surrounds it ---
    def _write_context(self, item: Convention, mark: readings.Mark) -> None:
        assert self._library is not None
        self.context.clear()
        cursor = self.context.textCursor()
        if mark.state == readings.CHANGED:
            self._title(cursor, QCoreApplication.translate("ConventionsView", "Lo que cambió"))
            self._write_changes(cursor, mark.before, item.text)
        section = next(
            s
            for page in self._library.pages
            if page.name == item.page
            for s in page.sections
            if s.title == item.section
        )
        anchor = conventions.slug(item.section)
        decisions = self._library.decisions.get((item.page, anchor), [])
        notes = [*section.notes] if item.text not in section.notes else []
        if decisions:
            label = QCoreApplication.translate("ConventionsView", "ADR que nombran esta sección:")
            links = "\n".join(f"- [{title}]({_ROOT}{path})" for path, title in decisions)
            notes.append(f"{label}\n\n{links}")
        repos = self.map.repos_text(item)
        if not self.map.reports:
            ask = QCoreApplication.translate("ConventionsView", "ver el mapa")
            repos = f"[{ask}]({_MAP})"
        if repos:
            self._title(cursor, QCoreApplication.translate("ConventionsView", "Repositorios"))
            cursor.insertMarkdown(repos)
        if like := self._overlaps.of(item):
            self._title(
                cursor,
                QCoreApplication.translate("ConventionsView", "Parecidas, por sus palabras"),
            )
            cursor.insertMarkdown("\n".join(map(self._like_text, like)))
        if notes:
            self._title(cursor, QCoreApplication.translate("ConventionsView", "Relaciones"))
            cursor.insertMarkdown("\n\n".join(notes))
        for source in item.sources:
            for part, text in conventions.fragment(self._library.root, source):
                self._title(cursor, "")
                name = f"**[{source.name}]({_ROOT}{source.path})**"
                cursor.insertMarkdown(f"{name} · {part}" if len(source.parts) > 1 else name)
                self._write_plain(
                    cursor,
                    text
                    or QCoreApplication.translate(
                        "ConventionsView", "No se encontró esa parte en el archivo."
                    ),
                )
        self._paint_links(self.context.document())
        self.context.moveCursor(QTextCursor.MoveOperation.Start)
        if self.context.document().isEmpty():
            self.context.setPlainText(
                QCoreApplication.translate(
                    "ConventionsView", "Convención propia, sin relaciones escritas."
                )
            )

    def _like_text(self, item: Convention) -> str:
        """Name one that is alike, with a link to it and to both."""
        assert self._library is not None
        at = next(i for i, c in enumerate(self._library.conventions) if c.key == item.key)
        place = f"{item.page} › {section_name(item.section)}"
        beside = QCoreApplication.translate("ConventionsView", "lado a lado")
        text = conventions.plain(item.body.split("\n", 1)[0])
        return f"- [{place}]({_READ}{at}) · [{beside}]({_BESIDE}{at}): {text}"

    def _title(self, cursor: QTextCursor, text: str) -> None:
        """Start a part of the context, under its title."""
        cursor.movePosition(QTextCursor.MoveOperation.End)
        space = QTextBlockFormat()
        if not self.context.document().isEmpty():
            space.setTopMargin(Spacing.LG)
            cursor.insertBlock(space, QTextCharFormat())
        else:
            cursor.setBlockFormat(space)
        if text:
            look = QTextCharFormat()
            look.setFont(theme.caption())
            look.setForeground(self.palette().color(QPalette.ColorRole.PlaceholderText))
            cursor.insertText(text.upper(), look)
            cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())

    def _write_plain(self, cursor: QTextCursor, text: str) -> None:
        """Write a source as it is, in its own lines."""
        cursor.movePosition(QTextCursor.MoveOperation.End)
        look = QTextCharFormat()
        look.setFont(mono(theme.font(Fonts.SIZE_XS)))
        space = QTextBlockFormat()
        space.setTopMargin(Spacing.XS)
        cursor.insertBlock(space, look)
        # One block with line breaks: it wraps, and takes one margin.
        cursor.insertText(text.replace("\n", "\u2028"), look)

    def _write_changes(self, cursor: QTextCursor, before: str, after: str) -> None:
        """Write both texts in one: struck what went, bold what came."""
        for kind, piece in readings.changes(before, after):
            look = QTextCharFormat()
            if kind == "gone":
                look.setFontStrikeOut(True)
                look.setForeground(QBrush(Colors.ERROR))
            elif kind == "added":
                look.setFontWeight(QFont.Weight.Bold)
                look.setForeground(QBrush(Colors.SUCCESS))
            cursor.insertText(piece.replace("\n", "\u2028"), look)

    # --- marking ---
    @Slot()
    def toggle_read(self) -> None:
        """Mark it as read and go on, or take its mark off and stay."""
        item = self.current
        if item is None:
            return
        read = self._marks[item.key].state != readings.READ
        visible = self.model.visible()
        at = self._position(visible)
        if self._mark([item], read) and read and at is not None and at + 1 < len(visible):
            self.current = visible[at + 1]
        self._apply_filter()

    def _toggle_flag(self, flag: str) -> None:
        """Put or take off a mark; it stays on the same one."""
        item = self.current
        if item is None or self._library is None:
            return
        on = item.key not in self._flags[flag]
        try:
            readings.mark(self._library.conventions, [item], on, flag)
        except (TaskError, OSError) as error:
            self._show_flags(item)
            self._fail(str(error))
            return
        self._read_marks()
        self._apply_filter()
        name = QCoreApplication.translate("conventions_model", FLAGS[flag])
        gone = QCoreApplication.translate("ConventionsView", "Marca quitada")
        announce(self.window(), name if on else gone)

    def _section_left(self, item: Convention) -> bool:
        return any(self._marks[c.key].state != readings.READ for c in self._section_of(item))

    def _section_of(self, item: Convention) -> list[Convention]:
        assert self._library is not None
        place = (item.page, item.section)
        return [c for c in self._library.conventions if (c.page, c.section) == place]

    @Slot()
    def _toggle_section(self) -> None:
        """Mark the whole section, or take its marks off if all have."""
        if self.current is not None:
            left = self._section_left(self.current)
            self._mark(self._section_of(self.current), left)
            self._apply_filter()

    def _mark(self, chosen: list[Convention], read: bool) -> bool:
        assert self._library is not None
        try:
            readings.mark(self._library.conventions, chosen, read)
        except (TaskError, OSError) as error:
            self._fail(str(error))
            return False
        self._read_marks()
        announce(
            self.window(),
            QCoreApplication.translate("ConventionsView", "Marcada como leída")
            if read
            else QCoreApplication.translate("ConventionsView", "Marca quitada"),
        )
        return True

    # --- changing canone ---
    @Slot()
    def _show_changes(self) -> None:
        """Offer what to do with the text, under its button."""
        self.change_menu.popup(self.change_btn.mapToGlobal(self.change_btn.rect().bottomLeft()))

    @Slot()
    def _edit(self) -> None:
        if self.current is not None and self._library is not None:
            self._change(EditDialog(self._library.root, self.current, self.pal, self))

    @Slot()
    def _move(self) -> None:
        if self.current is not None and self._library is not None:
            self._change(MoveDialog(self._library, self.current, self.pal, self))

    def _change(self, dialog: ChangeDialog) -> None:
        old = self.current
        assert old is not None
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.accepted.connect(lambda: self._on_changed(old, dialog.item))
        dialog.open()

    def _on_changed(self, old: Convention, new: Convention | None) -> None:
        """Read canone again, and stay in the one that changed."""
        assert self._library is not None
        if new is None:
            return
        try:
            readings.carry(old, new)
        except (TaskError, OSError) as error:
            self._fail(str(error))
        self.current = new
        self.set_library(conventions.read(self._library.root))
        done = QCoreApplication.translate("ConventionsView", "Canone cambió: falta el commit")
        announce(self.window(), done)

    # --- copying ---
    @Slot()
    def _on_chosen(self) -> None:
        count = len(self.model.chosen)
        self.copy_btn.setText(
            QCoreApplication.translate("ConventionsView", "Copiar {0}").format(count)
            if count
            else QCoreApplication.translate("ConventionsView", "Copiar esta")
        )
        self.copy_btn.setToolTip(
            QCoreApplication.translate(
                "ConventionsView", "Copiar como Markdown, con su página y su sección"
            )
        )
        self.copy_btn.setEnabled(bool(count) or self.current is not None)
        self.drop_btn.setEnabled(bool(count))

    @Slot()
    def copy(self) -> None:
        """Copy the checked ones, or the one being read, as Markdown.

        Without their marks: they are only of the reader.
        """
        if self._library is None:
            return
        chosen = [c for c in self._library.conventions if c.key in self.model.chosen]
        if not chosen and self.current is not None:
            chosen = [self.current]
        QGuiApplication.clipboard().setText(conventions.to_markdown(chosen))
        announce(self.window(), QCoreApplication.translate("ConventionsView", "Copiado"))

    # --- links ---
    @Slot(QUrl)
    def _follow(self, url: QUrl) -> None:
        """Go where a link leads: a term, a page here or a file."""
        target = url.toString(QUrl.ComponentFormattingOption.FullyEncoded)
        if target.startswith(_MAP):
            self._toggle_map()
            return
        if target.startswith(_TERM):
            self.state.setCurrentIndex(self.state.findData(_ALL))
            self.needle.setText(unquote(target.removeprefix(_TERM)))
            return
        assert self._library is not None
        assert self.current is not None
        if target.startswith((_READ, _BESIDE)):
            kind, _, at = target.partition(":")
            item = self._library.conventions[int(at)]
            if f"{kind}:" == _BESIDE:
                self._open_compare(self.current, item)
            else:
                self._read_one(item)
            return
        self._open_link(self.current.page, unquote(target))

    def _open_link(self, page: str, target: str) -> bool:
        """Open a link of a page; return whether the reader shows it."""
        assert self._library is not None
        if target.startswith(_ROOT):
            path, anchor = target.removeprefix(_ROOT), ""
        else:
            path, anchor = conventions.resolve(page, target)
        if "://" in path:
            open_external(path)
        elif self.go_to(path, anchor):
            return True
        else:
            self._open_file(self._library.root / path, 1)
        return False

    def _read_one(self, item: Convention) -> None:
        """Read one, without the filters that would hide it."""
        self.go_to(item.page, conventions.slug(item.section))
        self.current = item
        self._apply_filter()

    def go_to(self, page: str, anchor: str) -> bool:
        """Read the first convention of a section; False if not here.

        The filters go: they would hide it.
        """
        assert self._library is not None
        here = [c for c in self._library.conventions if c.page == page]
        if anchor:
            here = [
                c
                for c in here
                if anchor in (conventions.slug(c.heading), conventions.slug(c.section))
            ]
        if not here:
            return False
        self.state.setCurrentIndex(self.state.findData(_ALL))
        self.goal.setCurrentIndex(0)
        self.origin.setCurrentIndex(self.origin.findData(_ALL))
        self.contract.setChecked(False)
        self.current = here[0]
        self.needle.clear()
        self._apply_filter()
        return True

    @Slot()
    def _open_page(self) -> None:
        if self.current is not None and self._library is not None:
            self._open_file(self._library.root / self.current.page, self.current.line)

    def _open_file(self, path: Path, line: int) -> None:
        """Open a file in VS Code, which answers to its own address."""
        address = QUrl(f"vscode://file/{path.as_posix().lstrip('/')}:{line}")
        if not QDesktopServices.openUrl(address):
            text = QCoreApplication.translate("ConventionsView", "No se pudo abrir {0}").format(
                path
            )
            self._fail(text)
