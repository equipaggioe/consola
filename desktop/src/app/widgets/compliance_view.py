"""The map of which repos follow each section of canone.

A table of sections by repo, and below it what says the state of the
chosen cell. It shows in two places: every open repo, in the section of
the conventions, and one alone, after «Verificar con canone».

It verifies when it shows, and keeps the last answer in view meanwhile.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import override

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
from app.models.compliance_model import ComplianceModel, place_name
from app.services import compliance
from app.services.announce import announce
from app.services.compliance import ComplianceProbe, Place, Report
from app.services.palettes import NEUTRAL, Palette
from app.theme import Fonts, Metrics, Spacing
from app.widgets.elided_label import ElidedLabel
from app.widgets.link_browser import LinkBrowser
from app.widgets.splitter import Splitter

_ALL = "all"
_MISSING = "missing"
_SEVERAL = "several"
_NOBODY = "nobody"

# From how many repos a section that is missing is in doubt itself.
SEVERAL = 3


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
    # To read a section: its page and its title.
    read_requested = Signal(str, str)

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
        # While the map is filled, its current cell is not a choice.
        self._filling = False
        # What the detail is about: a repo, and a section or all.
        self._chosen: tuple[Path, Place | None] | None = None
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
        self.shown = self._list(QCoreApplication.translate("ComplianceView", "Qué secciones"))
        for value, text in (
            (_ALL, QCoreApplication.translate("ComplianceView", "Todas las secciones")),
            (_MISSING, QCoreApplication.translate("ComplianceView", "Le faltan a algún repo")),
            (
                _SEVERAL,
                QCoreApplication.translate("ComplianceView", "Le faltan a {0} repos o más").format(
                    SEVERAL
                ),
            ),
            (_NOBODY, QCoreApplication.translate("ComplianceView", "Nadie las comprueba")),
        ):
            self.shown.addItem(text, value)
        self.page = self._list(QCoreApplication.translate("ComplianceView", "Página"))
        self.legend = ElidedLabel(keep=0)
        self.legend.set_full(
            QCoreApplication.translate(
                "ComplianceView",
                "✓ la sigue   ✕ le falta   ≠ se aparta   ? sin comprobar",
            )
        )
        self.legend.setFont(theme.font(Fonts.SIZE_XS))
        row.addWidget(self.shown)
        row.addWidget(self.page)
        row.addWidget(self.legend, 1)
        return self._bar

    def _build_table(self) -> QWidget:
        self.model = ComplianceModel(self)
        self.table = QTableView()
        self.table.setAccessibleName(
            QCoreApplication.translate("ComplianceView", "Secciones por repositorio")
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
        self.table.horizontalHeader().setDefaultSectionSize(30)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.horizontalHeader().sectionClicked.connect(self._on_repo)
        self.table.verticalHeader().setDefaultSectionSize(Metrics.TARGET)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )
        self.table.verticalHeader().setFont(theme.font(Fonts.SIZE_XS))
        theme.focus_frame(self.table)
        self.table.selectionModel().currentChanged.connect(self._on_cell)
        self.table.clicked.connect(self._on_cell)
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
        self.read_btn = self._chip(
            QCoreApplication.translate("ComplianceView", "Leer la sección"),
            QCoreApplication.translate("ComplianceView", "Leer sus convenciones"),
            self._read,
        )
        self.read_btn.setVisible(reads)
        row.addWidget(self.title, 1)
        row.addWidget(self.read_btn)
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
        self._probe = ComplianceProbe(canone, self._roots)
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
    def _places(self) -> list[Place]:
        """Return the sections the filters let through.

        One that applies to no repo here says nothing.
        """
        kind, page = self.shown.currentData(), self.page.currentData()
        reports = list(self.reports.values())
        found: list[Place] = []
        for place in dict.fromkeys(place for report in reports for place in report.cells):
            states = [r.cells[place].state for r in reports if place in r.cells]
            states = [state for state in states if state != compliance.NOT_APPLICABLE]
            missing = states.count(compliance.MISSING)
            if (
                states
                and page in (None, _ALL, place[0])
                and (kind != _MISSING or missing)
                and (kind != _SEVERAL or missing >= SEVERAL)
                and (kind != _NOBODY or set(states) == {compliance.UNCHECKED})
            ):
                found.append(place)
        return found

    @Slot()
    def _fill(self) -> None:
        """Show the map again, on the same cell if it is still there."""
        self._fill_pages()
        self._filling = True
        self.model.set_map(self._places(), self._roots, self.reports)
        self._filling = False
        rows = [place_name(place) for place in self.model.places]
        metrics = self.table.verticalHeader().fontMetrics()
        widest = max((metrics.horizontalAdvance(row) for row in rows), default=0)
        self.table.verticalHeader().setFixedWidth(min(320, widest + 2 * Spacing.MD))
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
        root, place = self._chosen
        if place in self.model.places and root in self.model.roots:
            index = self.model.index(self.model.places.index(place), self.model.roots.index(root))
            self._filling = True
            self.table.setCurrentIndex(index)
            self._filling = False

    @Slot(QModelIndex)
    def _on_cell(self, index: QModelIndex) -> None:
        if index.isValid() and not self._filling:
            self._chosen = (self.model.roots[index.column()], self.model.places[index.row()])
            self._show_detail()

    @Slot(int)
    def _on_repo(self, column: int) -> None:
        """Show everything a repo is missing, by its name."""
        self._chosen = (self.model.roots[column], None)
        self._show_detail()

    # --- the detail ---
    def _show_detail(self) -> None:
        root, place = self._chosen or (None, None)
        report = self.reports.get(root) if root is not None else None
        self.read_btn.setEnabled(place is not None)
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
                    "Elige una casilla para ver qué dice su estado, o el nombre de un repo para "
                    "ver todo lo que le falta.",
                )
            )
            self.copy_btn.setEnabled(False)
            return
        if place is None:
            self.title.set_full(root.name)
            text = self._repo_text(report)
        else:
            cell = report.cells.get(place)
            state = compliance.NOT_APPLICABLE if cell is None else cell.state
            said = QCoreApplication.translate("compliance", compliance.STATES[state])
            self.title.set_full(f"{root.name} · {place_name(place)} · {said}")
            text = self._cell_text(report, place)
        self.copy_btn.setEnabled(bool(compliance.missing_markdown(report, place)))
        self.detail.setMarkdown(text)

    def _repo_text(self, report: Report) -> str:
        parts: list[str] = []
        for place, cell in report.cells.items():
            texts = [d.text for d in cell.details if d.state == compliance.MISSING]
            if texts:
                parts.append(f"**{place_name(place)}**\n\n" + _bullets(texts))
        return "\n\n".join(parts) or QCoreApplication.translate(
            "ComplianceView", "No le falta nada de lo que verificar.py comprueba."
        )

    def _cell_text(self, report: Report, place: Place) -> str:
        cell = report.cells.get(place)
        parts: list[str] = []
        for state, title in compliance.STATES.items():
            details = [d for d in cell.details if d.state == state] if cell is not None else []
            if not details:
                continue
            lines = []
            for detail in details:
                line = _escaped(detail.text or place[1])
                if detail.adr:
                    line += f" · [{detail.adr}](docs/adr/{detail.adr})"
                if detail.reason:
                    line += f" — *{_escaped(detail.reason)}*"
                lines.append(f"- {line}")
            name = QCoreApplication.translate("compliance", title)
            parts.append(f"**{name}**\n\n" + "\n".join(lines))
        return "\n\n".join(parts) or QCoreApplication.translate(
            "ComplianceView",
            "Ninguna herramienta comprueba esta sección: «Cumplimiento» de su página no la "
            "nombra.",
        )

    @Slot()
    def copy(self) -> None:
        """Copy what the chosen repo is missing, there or in all."""
        if self._chosen is None:
            return
        root, place = self._chosen
        QGuiApplication.clipboard().setText(compliance.missing_markdown(self.reports[root], place))
        announce(self.window(), QCoreApplication.translate("ComplianceView", "Copiado"))

    @Slot()
    def _read(self) -> None:
        if self._chosen is not None and self._chosen[1] is not None:
            self.read_requested.emit(*self._chosen[1])

    @Slot(QUrl)
    def _open(self, url: QUrl) -> None:
        """Open an ADR of the repo in VS Code."""
        assert self._chosen is not None
        path = (self._chosen[0] / url.toString()).as_posix().lstrip("/")
        QDesktopServices.openUrl(QUrl(f"vscode://file/{path}"))

    def repos_text(self, place: Place) -> str:
        """Return a section's repos by state, as Markdown."""
        lines = []
        for state, title in compliance.STATES.items():
            names = [
                root.name
                for root in self._roots
                if (report := self.reports.get(root)) is not None
                and place in report.cells
                and report.cells[place].state == state
            ]
            if names and state != compliance.NOT_APPLICABLE:
                name = QCoreApplication.translate("compliance", title)
                lines.append(f"- **{name}:** {', '.join(names)}")
        return "\n".join(lines)


def _escaped(text: str) -> str:
    # `<idioma>` is not a tag of Markdown, but what canone wrote.
    return text.replace("<", "\\<")


def _bullets(texts: list[str]) -> str:
    return "\n".join(f"- {_escaped(text)}" for text in texts)
