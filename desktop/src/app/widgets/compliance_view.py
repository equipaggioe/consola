"""The map of which repos follow each section of canone.

A table of sections by repo, and below it what says the state of the
chosen cell. A section opens into its conventions, in the same table.
It shows in two places: every open repo, in the section of
the conventions, and one alone, after «Verificar con canone».

It verifies when it shows, and keeps the last answer in view meanwhile.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import override
from urllib.parse import quote

from PySide6.QtCore import QCoreApplication, QModelIndex, QRect, QSize, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QGuiApplication, QPainter, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.dialogs.review_dialog import ReviewDialog
from app.models.compliance_model import ComplianceModel, place_name
from app.services import compliance, conventions, reviews
from app.services.announce import announce
from app.services.compliance import ComplianceProbe, Detail, Place, Report, Review, Row, Rule
from app.services.conventions import Convention
from app.services.palettes import NEUTRAL, Palette
from app.theme import Fonts, Metrics, Spacing
from app.widgets.elided_label import ElidedLabel
from app.widgets.link_browser import LinkBrowser
from app.widgets.splitter import Splitter

_ALL = "all"
_MISSING = "missing"
_SEVERAL = "several"
_NOBODY = "nobody"
_STALE = "stale"

# From how many repos a section that is missing is in doubt itself.
SEVERAL = 3
# Wide enough for a mark and a count of two digits.
_COLUMN = 46
# How wide the names of the rows get; the whole is in the tooltip.
_NAMES = 380


class _SideHeader(QHeaderView):
    """The names of the repos, read upwards: twenty fit in a table."""

    def __init__(self) -> None:
        """Build the header."""
        super().__init__(Qt.Orientation.Horizontal)
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.setFont(theme.font(Fonts.SIZE_XS))

    @override
    def sizeHint(self) -> QSize:
        model = self.model()
        columns = model.columnCount() if model is not None else 0
        names = [str(model.headerData(c, self.orientation())) for c in range(columns)]
        widest = max((self.fontMetrics().horizontalAdvance(name) for name in names), default=0)
        return QSize(super().sizeHint().width(), widest + 2 * Spacing.SM)

    @override
    def paintSection(self, painter: QPainter, rect: QRect, logicalIndex: int) -> None:
        colors = self.palette()
        name = str(self.model().headerData(logicalIndex, self.orientation()))
        painter.save()
        painter.fillRect(rect, colors.color(QPalette.ColorRole.Button))
        painter.setPen(colors.color(QPalette.ColorRole.Dark))
        painter.drawLine(rect.topRight(), rect.bottomRight())
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        painter.setPen(colors.color(QPalette.ColorRole.ButtonText))
        painter.translate(rect.left(), rect.bottom())
        painter.rotate(-90)
        painter.drawText(
            QRect(Spacing.SM, 0, rect.height() - Spacing.SM, rect.width()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            name,
        )
        painter.restore()


class ComplianceView(QWidget):
    """The map, its filters and the detail of a cell or of a repo."""

    # What it is doing: the text, its tooltip and whether it warns.
    said = Signal(str, str, bool)
    # All the repos answered: who shows them has more to show.
    done = Signal()
    # To read a section or a convention: its `Row`.
    read_requested = Signal(object)

    def __init__(self, reads: bool, parent: QWidget | None = None) -> None:
        """Build the map. `reads`: there is a reader to go to."""
        super().__init__(parent)
        self.setFont(theme.font(Fonts.SIZE_SM))
        self.pal = NEUTRAL
        self.reports: dict[Path, Report] = {}
        self._roots: list[Path] = []
        self._errors: dict[Path, str] = {}
        self._canone: Path | None = None
        self._probe: ComplianceProbe | None = None
        self._pending = 0
        # Those reviewed while it verified, to ask for them again.
        self._late: set[Path] = set()
        # While the map is filled, its current cell is not a choice.
        self._filling = False
        # What the detail is about: a repo, and a row or all of them.
        self._chosen: tuple[Path, Row | None] | None = None
        # The section whose conventions show, or None with all of them.
        self._opened: Place | None = None
        self._chips: list[QPushButton] = []

        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self._build_bar())
        self._split = Splitter(
            Qt.Orientation.Vertical,
            QCoreApplication.translate("ComplianceView", "Alto del mapa"),
        )
        self._split.setChildrenCollapsible(False)
        self._split.setHandleWidth(1)
        self._split.addWidget(self._build_table())
        self._split.addWidget(self._build_detail(reads))
        self._split.setSizes([500, 260])
        column.addWidget(self._split, 1)
        self._restyle()
        self._show_detail()

    # --- building ---
    def _build_bar(self) -> QWidget:
        self._bar = QFrame()
        row = QHBoxLayout(self._bar)
        row.setContentsMargins(Spacing.MD, 6, Spacing.MD, 6)
        row.setSpacing(6)
        self.back_btn = self._chip(
            QCoreApplication.translate("ComplianceView", "← Secciones"),
            QCoreApplication.translate("ComplianceView", "Volver a todas las secciones"),
            self._close_section,
        )
        self.back_btn.setVisible(False)
        self.shown = self._list(QCoreApplication.translate("ComplianceView", "Cuáles se ven"))
        for value, text in (
            (_ALL, QCoreApplication.translate("ComplianceView", "Todas")),
            (_MISSING, QCoreApplication.translate("ComplianceView", "Le faltan a algún repo")),
            (
                _SEVERAL,
                QCoreApplication.translate("ComplianceView", "Le faltan a {0} repos o más").format(
                    SEVERAL
                ),
            ),
            (_NOBODY, QCoreApplication.translate("ComplianceView", "Nadie las mira")),
            (_STALE, QCoreApplication.translate("ComplianceView", "Por revisar de nuevo")),
        ):
            self.shown.addItem(text, value)
        self.page = self._list(QCoreApplication.translate("ComplianceView", "Página"))
        self.legend = ElidedLabel(keep=0)
        self.legend.set_full(
            QCoreApplication.translate(
                "ComplianceView",
                "✓ la sigue   ✕ le falta   ≠ se aparta   ? sin comprobar   "
                "(✓) (✕) según una revisión   ↻ por revisar de nuevo   "
                "El número: de cuántas convenciones",
            )
        )
        self.legend.setFont(theme.font(Fonts.SIZE_XS))
        row.addWidget(self.back_btn)
        row.addWidget(self.shown)
        row.addWidget(self.page)
        row.addWidget(self.legend, 1)
        return self._bar

    def _build_table(self) -> QWidget:
        self.model = ComplianceModel(self)
        self.table = QTableView()
        self.table.setAccessibleName(
            QCoreApplication.translate("ComplianceView", "Convenciones por repositorio")
        )
        self.table.setModel(self.model)
        self.table.setHorizontalHeader(_SideHeader())
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        # The corner selects all the table, and here one cell is chosen.
        self.table.setCornerButtonEnabled(False)
        # Tab leaves the table; the arrows move inside it.
        self.table.setTabKeyNavigation(False)
        self.table.horizontalHeader().setMinimumSectionSize(Metrics.TARGET)
        self.table.horizontalHeader().setDefaultSectionSize(_COLUMN)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.horizontalHeader().sectionClicked.connect(self._on_repo)
        self.table.verticalHeader().setDefaultSectionSize(Metrics.TARGET)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.table.verticalHeader().setFont(theme.font(Fonts.SIZE_XS))
        self.table.verticalHeader().setTextElideMode(Qt.TextElideMode.ElideRight)
        theme.focus_frame(self.table)
        self.table.selectionModel().currentChanged.connect(self._on_cell)
        self.table.clicked.connect(self._on_cell)
        self.table.activated.connect(self._on_activated)
        self.table.verticalHeader().setSectionsClickable(True)
        self.table.verticalHeader().sectionClicked.connect(self._open_row)
        return self.table

    def _build_detail(self, reads: bool) -> QWidget:
        side = QWidget()
        column = QVBoxLayout(side)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self._head = QFrame()
        row = QHBoxLayout(self._head)
        row.setContentsMargins(Spacing.MD, 6, Spacing.MD, 6)
        row.setSpacing(6)
        self.title = ElidedLabel(keep=0)
        self.copy_btn = self._chip(
            QCoreApplication.translate("ComplianceView", "Copiar lo que falta"),
            QCoreApplication.translate(
                "ComplianceView", "Copiarlo como Markdown, para dárselo al asistente"
            ),
            self.copy,
        )
        self.open_btn = self._chip(
            QCoreApplication.translate("ComplianceView", "Ver sus convenciones"),
            QCoreApplication.translate(
                "ComplianceView", "Ver cada convención de la sección en cada repo (Enter)"
            ),
            self._open_section,
        )
        self.read_btn = self._chip(
            QCoreApplication.translate("ComplianceView", "Leer"),
            QCoreApplication.translate("ComplianceView", "Leerla en el lector"),
            self._read,
        )
        self.read_btn.setVisible(reads)
        self.review_btn = self._chip(
            QCoreApplication.translate("ComplianceView", "Revisar…"),
            QCoreApplication.translate(
                "ComplianceView", "Decir si el repo sigue la convención, y dónde se ve"
            ),
            self._review,
        )
        row.addWidget(self.title, 1)
        row.addWidget(self.open_btn)
        row.addWidget(self.read_btn)
        row.addWidget(self.review_btn)
        row.addWidget(self.copy_btn)
        self.detail = LinkBrowser(
            QCoreApplication.translate("ComplianceView", "Detalle"), Fonts.SIZE_SM
        )
        self.detail.anchorClicked.connect(self._open)
        column.addWidget(self._head)
        column.addWidget(self.detail, 1)
        return side

    def _list(self, name: str) -> QComboBox:
        combo = QComboBox()
        combo.setAccessibleName(name)
        combo.setToolTip(name)
        combo.setFixedHeight(Metrics.FIELD)
        combo.setMaxVisibleItems(20)
        combo.setMinimumWidth(64)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        combo.setItemDelegate(QStyledItemDelegate(combo))
        combo.activated.connect(self._fill)
        return combo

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

    # --- color ---
    def set_palette(self, pal: Palette) -> None:
        """Repaint with the palette of the repo."""
        self.pal = pal
        self._restyle()
        self._show_detail()

    def _restyle(self) -> None:
        table = theme.TABLE.on(self.pal)
        header = theme.TABLE_HEADER.on(self.pal)
        colors = theme.CANVAS.on(self.pal).palette()
        colors.setColor(QPalette.ColorRole.Base, table.bg)
        colors.setColor(QPalette.ColorRole.Highlight, table.hover)
        colors.setColor(QPalette.ColorRole.HighlightedText, table.fg)
        colors.setColor(QPalette.ColorRole.Mid, table.border)
        colors.setColor(QPalette.ColorRole.Button, header.bg)
        colors.setColor(QPalette.ColorRole.ButtonText, header.fg)
        colors.setColor(QPalette.ColorRole.Dark, header.border)
        self.table.setPalette(colors)
        self.detail.setPalette(theme.CANVAS.on(self.pal).palette())
        theme.TOOL_BAR.on(self.pal).band(self._bar, "bottom")
        theme.TOOL_BAR.on(self.pal).band(self._head, "bottom")
        theme.HINT.on(self.pal).dress(self.legend)
        for combo in (self.shown, self.page):
            theme.FIELD.on(self.pal).dress(combo, fill=False)
        for chip in self._chips:
            theme.CHIP.on(self.pal).dress(chip, fill=False)

    # --- verifying ---
    def set_report(self, report: Report) -> None:
        """Show one repo, with the report a task already asked for."""
        self._canone = report.canone
        self._roots = [report.root]
        self._opened = None
        self.reports = {report.root: report}
        self._chosen = (report.root, None)
        self._fill()

    def verify(self, canone: Path, roots: Sequence[Path]) -> None:
        """Ask for these repos, unless they are being asked for."""
        if self._probe is not None:
            return
        self._canone = canone
        self._roots = list(roots)
        self.reports = {root: r for root, r in self.reports.items() if root in self._roots}
        self._errors = {}
        self._pending = len(self._roots)
        self._fill()
        if not self._roots:
            self._say()
            return
        self._launch(self._roots)

    def _launch(self, roots: Sequence[Path]) -> None:
        assert self._canone is not None
        self._probe = ComplianceProbe(self._canone, roots)
        self._probe.answered.connect(self._on_report)
        self._probe.failed.connect(self._on_error)
        self._probe.finished.connect(self._on_done)
        self._probe.launch()
        self._say()

    def verify_again(self) -> None:
        """Ask again for the repos it shows."""
        if self._canone is not None:
            self.verify(self._canone, self._roots)

    def shutdown(self) -> None:
        """Forget the one that runs, as the tab closes."""
        if self._probe is not None:
            self._probe.stop()
            self._probe = None

    @Slot(object)
    def _on_report(self, report: Report) -> None:
        self.reports[report.root] = report
        self._errors.pop(report.root, None)
        self._pending -= 1
        self._fill()
        self._say()

    @Slot(object, str)
    def _on_error(self, root: Path, message: str) -> None:
        self.reports.pop(root, None)
        self._errors[root] = message
        self._pending -= 1
        self._fill()
        self._say()

    @Slot()
    def _on_done(self) -> None:
        self._probe = None
        self._pending = 0
        if self._late:
            self._ask_again(self._late.pop())
            return
        self._say()
        announce(
            self.window(),
            QCoreApplication.translate("ComplianceView", "Verificación terminada"),
            urgent=bool(self._errors),
        )
        self.done.emit()

    def _say(self) -> None:
        """Sum up in the header what it is doing or what it found."""
        if self._errors:
            text = QCoreApplication.translate("ComplianceView", "Repos sin verificar: {0}").format(
                len(self._errors)
            )
            tip = "\n".join(f"{root.name}: {error}" for root, error in self._errors.items())
            self.said.emit(text, tip, True)
        elif self._pending:
            done = len(self._roots) - self._pending
            self.said.emit(
                QCoreApplication.translate("ComplianceView", "Verificando: {0} de {1}").format(
                    done, len(self._roots)
                ),
                "",
                False,
            )
        elif not self._roots:
            self.said.emit(
                QCoreApplication.translate("ComplianceView", "No hay repos abiertos"), "", False
            )
        else:
            missing = sum(r.count(compliance.MISSING) > 0 for r in self.reports.values())
            self.said.emit(
                QCoreApplication.translate(
                    "ComplianceView", "Repos a los que les falta algo: {0} de {1}"
                ).format(missing, len(self._roots)),
                "",
                False,
            )

    # --- the table ---
    def _rows(self) -> list[Row]:
        """Return the sections or conventions the filters let through.

        One that applies to no repo here says nothing.
        """
        kind, page = self.shown.currentData(), self.page.currentData()
        reports = list(self.reports.values())
        every: list[Row] = []
        if self._opened is None:
            places = dict.fromkeys(place for report in reports for place in report.cells)
            every += [place for place in places if page in (None, _ALL, place[0])]
        else:
            cells = [r.cells[self._opened] for r in reports if self._opened in r.cells]
            rules = {rule.convention.key: rule.convention for c in cells for rule in c.rules}
            every += rules.values()
        found: list[Row] = []
        for row in every:
            states = [cell.state for r in reports if (cell := r.at(row)) is not None]
            states = [state for state in states if state != compliance.NOT_APPLICABLE]
            missing = sum(map(states.count, compliance.LACKS))
            if (
                states
                and (kind != _MISSING or missing)
                and (kind != _SEVERAL or missing >= SEVERAL)
                and (kind != _NOBODY or set(states) == {compliance.UNCHECKED})
                and (kind != _STALE or self._stale(row, reports))
            ):
                found.append(row)
        return found

    def _stale(self, row: Row, reports: Sequence[Report]) -> bool:
        """Return whether some review of it is out of date."""
        cells = [cell for report in reports if (cell := report.at(row)) is not None]
        return any(d.state == compliance.STALE for cell in cells for d in cell.details)

    @Slot()
    def _fill(self) -> None:
        """Show the map again, on the same cell if it is still there."""
        self._fill_pages()
        self._filling = True
        self.model.set_map(self._rows(), self._roots, self.reports)
        self._filling = False
        self.back_btn.setVisible(self._opened is not None)
        self.page.setVisible(self._opened is None)
        names = [
            str(self.model.headerData(row, Qt.Orientation.Vertical))
            for row in range(self.model.rowCount())
        ]
        metrics = self.table.verticalHeader().fontMetrics()
        widest = max((metrics.horizontalAdvance(name) for name in names), default=0)
        self.table.verticalHeader().setFixedWidth(min(_NAMES, widest + 2 * Spacing.MD))
        self._select()
        self._show_detail()

    def _fill_pages(self) -> None:
        pages = dict.fromkeys(place[0] for r in self.reports.values() for place in r.cells)
        if [self.page.itemData(i) for i in range(1, self.page.count())] == list(pages):
            return
        chosen = self.page.currentData() or _ALL
        self.page.clear()
        self.page.addItem(QCoreApplication.translate("ComplianceView", "Todas las páginas"), _ALL)
        for page in pages:
            self.page.addItem(page.rsplit("/", 1)[-1], page)
        self.page.setCurrentIndex(max(0, self.page.findData(chosen)))

    def _select(self) -> None:
        if self._chosen is None:
            return
        root, row = self._chosen
        if row in self.model.rows and root in self.model.roots:
            index = self.model.index(self.model.rows.index(row), self.model.roots.index(root))
            self._filling = True
            self.table.setCurrentIndex(index)
            self._filling = False

    @Slot(QModelIndex)
    def _on_cell(self, index: QModelIndex) -> None:
        if index.isValid() and not self._filling:
            self._chosen = (self.model.roots[index.column()], self.model.rows[index.row()])
            self._show_detail()

    @Slot(int)
    def _on_repo(self, column: int) -> None:
        """Show everything a repo is missing, by its name."""
        self._chosen = (self.model.roots[column], None)
        self._show_detail()

    # --- a section and its conventions ---
    @Slot(QModelIndex)
    def _on_activated(self, index: QModelIndex) -> None:
        self._on_cell(index)
        self._open_section()

    @Slot(int)
    def _open_row(self, row: int) -> None:
        """Open a section by its name."""
        root = self._chosen[0] if self._chosen is not None else self.model.roots[0]
        self._chosen = (root, self.model.rows[row])
        self._select()
        self._show_detail()
        self._open_section()

    @Slot()
    def _open_section(self) -> None:
        """Show the conventions of the chosen section."""
        if self._chosen is None or not self._can_open(self._chosen[1]):
            return
        root, row = self._chosen
        assert isinstance(row, tuple)
        self._opened = row
        self._fill()
        if self.model.rows and root in self.model.roots:
            self.table.setCurrentIndex(self.model.index(0, self.model.roots.index(root)))
        self.table.setFocus()

    def _can_open(self, row: Row | None) -> bool:
        return isinstance(row, tuple) and any(
            row in report.cells and report.cells[row].rules for report in self.reports.values()
        )

    @Slot()
    def _close_section(self) -> None:
        """Go back to the sections, on the one that was open."""
        opened, self._opened = self._opened, None
        if self._chosen is not None:
            self._chosen = (self._chosen[0], opened)
        self._fill()
        self.table.setFocus()

    # --- the detail ---
    def _show_detail(self) -> None:
        root, row = self._chosen or (None, None)
        report = self.reports.get(root) if root is not None else None
        self.read_btn.setEnabled(row is not None)
        self.open_btn.setEnabled(self._can_open(row))
        self.review_btn.setEnabled(isinstance(row, Convention) and report is not None)
        text = ""
        if root is not None and root in self._errors:
            self.title.set_full(root.name)
            self.detail.setPlainText(self._errors[root])
            self.copy_btn.setEnabled(False)
            return
        if root is None or report is None:
            self.title.set_full("")
            self.detail.setPlainText(
                QCoreApplication.translate(
                    "ComplianceView",
                    "Elige una casilla para ver qué dice su estado, el nombre de una sección para "
                    "ver sus convenciones, o el de un repo para ver todo lo que le falta.",
                )
            )
            self.copy_btn.setEnabled(False)
            return
        if row is None:
            self.title.set_full(root.name)
            text = self._repo_text(report)
        else:
            cell = report.at(row)
            state = compliance.NOT_APPLICABLE if cell is None else cell.state
            said = QCoreApplication.translate("compliance", compliance.STATES[state])
            place = (row.page, row.section) if isinstance(row, Convention) else row
            self.title.set_full(f"{root.name} · {place_name(place)} · {said}")
            text = self._row_text(row, cell.details if cell is not None else ())
        self.copy_btn.setEnabled(bool(compliance.missing_markdown(report, row)))
        self.detail.setMarkdown(text)

    def _repo_text(self, report: Report) -> str:
        parts: list[str] = []
        for place, cell in report.cells.items():
            texts = compliance.missing_texts(cell.details)
            if texts:
                parts.append(f"**{place_name(place)}**\n\n" + _bullets(texts))
        return "\n\n".join(parts) or QCoreApplication.translate(
            "ComplianceView", "No le falta nada de lo que verificar.py comprueba."
        )

    def _row_text(self, row: Row, details: Sequence[Detail]) -> str:
        parts: list[str] = []
        whole = QCoreApplication.translate("ComplianceView", "Toda la sección")
        for state, title in compliance.STATES.items():
            here = [detail for detail in details if detail.state == state]
            if not here:
                continue
            lines = []
            for detail in here:
                line = _escaped(detail.text or whole)
                if detail.review is not None:
                    line = self._review_text(detail.review)
                if detail.adr:
                    line += f" · [{detail.adr}](docs/adr/{detail.adr})"
                if detail.reason:
                    line += f" — *{_escaped(detail.reason)}*"
                lines.append(f"- {line}")
            name = QCoreApplication.translate("compliance", title)
            parts.append(f"**{name}**\n\n" + "\n".join(lines))
        if not parts:
            parts.append(
                QCoreApplication.translate("ComplianceView", "Ninguna herramienta la comprueba.")
            )
        if isinstance(row, Convention):
            parts.insert(0, _escaped(conventions.plain(row.body)))
        return "\n\n".join(parts)

    def _review_text(self, review: Review) -> str:
        """Return who said it, when, why and where they saw it."""
        who = review.author
        if review.ai:
            who = QCoreApplication.translate("ComplianceView", "{0}, una IA").format(who)
        parts = [f"**{_escaped(who)}**, {review.date}"]
        verdict = QCoreApplication.translate("reviews", reviews.VERDICTS[review.verdict])
        parts.append(f"{verdict}. {_escaped(review.note)}".strip())
        for file, piece in review.evidence:
            shown = f"[{_escaped(file)}]({quote(file)})"
            first = piece.strip().split("\n", 1)[0].replace("`", "'")
            parts.append(f"{shown}: `{first}`" if first else shown)
        if review.checkable:
            parts.append(
                QCoreApplication.translate("ComplianceView", "Lo comprobaría: {0}").format(
                    _escaped(review.checkable)
                )
            )
        return " · ".join(parts)

    # --- reviewing ---
    @Slot()
    def _review(self) -> None:
        """Ask what the chosen repo does with the chosen convention."""
        assert self._chosen is not None
        assert self._canone is not None
        root, item = self._chosen
        assert isinstance(item, Convention)
        report = self.reports[root]
        cell, rule = report.cells[item.page, item.section], report.at(item)
        dialog = ReviewDialog(
            self._canone,
            root,
            item,
            reviews.quote(item, [other.convention for other in cell.rules]),
            rule.review if isinstance(rule, Rule) else None,
            self.pal,
            self,
        )
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.accepted.connect(lambda: self._ask_again(root))
        dialog.open()

    def _ask_again(self, root: Path) -> None:
        """Verify one repo, without asking for the others."""
        if self._probe is not None:
            # The one that runs may have read it before the change.
            self._late.add(root)
            return
        self._pending = 1
        self._launch([root])

    @Slot()
    def copy(self) -> None:
        """Copy what the chosen repo is missing, there or in all."""
        if self._chosen is None:
            return
        root, row = self._chosen
        QGuiApplication.clipboard().setText(compliance.missing_markdown(self.reports[root], row))
        announce(self.window(), QCoreApplication.translate("ComplianceView", "Copiado"))

    @Slot()
    def _read(self) -> None:
        if self._chosen is not None and self._chosen[1] is not None:
            self.read_requested.emit(self._chosen[1])

    @Slot(QUrl)
    def _open(self, url: QUrl) -> None:
        """Open a file of the repo in VS Code."""
        assert self._chosen is not None
        file = url.toString(QUrl.ComponentFormattingOption.FullyDecoded)
        path = (self._chosen[0] / file).as_posix().lstrip("/")
        QDesktopServices.openUrl(QUrl(f"vscode://file/{path}"))

    def repos_text(self, item: Convention) -> str:
        """Return the repos of a convention by state, as Markdown."""
        found = [(report.name, report.at(item)) for report in self._answers()]
        cells = [(name, cell) for name, cell in found if cell is not None]
        applied = [cell for _, cell in cells if cell.state != compliance.NOT_APPLICABLE]
        if applied and not any(cell.details for cell in applied):
            return QCoreApplication.translate(
                "ComplianceView", "Repos donde rige: {0}. Ninguna herramienta la comprueba."
            ).format(len(applied))
        lines = []
        for state, title in compliance.STATES.items():
            names = [name for name, cell in cells if cell.state == state]
            if names and state != compliance.NOT_APPLICABLE:
                name = QCoreApplication.translate("compliance", title)
                lines.append(f"- **{name}:** {', '.join(names)}")
        return "\n".join(lines)

    def _answers(self) -> list[Report]:
        return [self.reports[root] for root in self._roots if root in self.reports]


def _escaped(text: str) -> str:
    # `<idioma>` is not a tag of Markdown, but what canone wrote.
    return text.replace("<", "\\<")


def _bullets(texts: list[str]) -> str:
    return "\n".join(f"- {_escaped(text)}" for text in texts)
