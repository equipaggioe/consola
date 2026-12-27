"""The model of the map: canone by repo.

By section, or by the conventions of one of them.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path, PurePosixPath
from typing import Any, override

from PySide6.QtCore import (
    QAbstractTableModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
)
from PySide6.QtGui import QBrush

from app.models.conventions_model import summary
from app.services import compliance, conventions
from app.services.compliance import Cell, Place, Report, Row, Rule
from app.services.conventions import Convention
from app.theme import Colors

# Each state by its shape and its color: the color alone does not say
# it.
_LOOKS = {
    compliance.MISSING: ("✕", Colors.ERROR),
    compliance.DEPARTS: ("≠", Colors.WARNING),
    compliance.SAID_MISSING: ("(✕)", Colors.ERROR),
    compliance.FOLLOWS: ("✓", Colors.SUCCESS),
    compliance.SAID_FOLLOWS: ("(✓)", Colors.SUCCESS),
    compliance.STALE: ("↻", Colors.WARNING),
    compliance.UNCHECKED: ("?", Colors.ON_SURFACE_VARIANT),
    compliance.NOT_APPLICABLE: ("", Colors.ON_SURFACE_VARIANT),
}

# The states whose cells say of how many conventions, with those that
# count together: what a tool says and what a review says.
_FOLLOWED = (compliance.FOLLOWS, compliance.SAID_FOLLOWS)
_COUNTED = {
    compliance.MISSING: compliance.LACKS,
    compliance.DEPARTS: (compliance.DEPARTS,),
    compliance.SAID_MISSING: compliance.LACKS,
    compliance.FOLLOWS: _FOLLOWED,
    compliance.SAID_FOLLOWS: _FOLLOWED,
    compliance.STALE: (compliance.STALE,),
}


def place_name(place: Place) -> str:
    """Return a section after its page, as the map names it."""
    return f"{PurePosixPath(place[0]).stem} › {place[1]}"


def row_name(row: Row) -> str:
    """Return how a row shows: a convention, by its first line."""
    return summary(row) if isinstance(row, Convention) else place_name(row)


class ComplianceModel(QAbstractTableModel):
    """A row for each section or convention, a column for each repo."""

    def __init__(self, parent: QObject | None = None) -> None:
        """Start empty."""
        super().__init__(parent)
        self.rows: list[Row] = []
        self.roots: list[Path] = []
        self._reports: Mapping[Path, Report] = {}

    def set_map(
        self, rows: list[Row], roots: Sequence[Path], reports: Mapping[Path, Report]
    ) -> None:
        """Show these rows and repos. A repo may have no report yet."""
        self.beginResetModel()
        self.rows, self.roots, self._reports = rows, list(roots), reports
        self.endResetModel()

    def cell(self, index: QModelIndex | QPersistentModelIndex) -> Cell | Rule | None:
        """Return what a cell shows, or None without a report."""
        report = self._reports.get(self.roots[index.column()])
        return report.at(self.rows[index.row()]) if report is not None else None

    def _total(self, place: Place) -> int:
        """Return how many conventions a section has."""
        cells = (report.cells.get(place) for report in self._reports.values())
        return max((len(cell.rules) for cell in cells if cell is not None), default=0)

    # --- QAbstractTableModel ---
    @override
    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.rows)

    @override
    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.roots)

    @override
    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if orientation == Qt.Orientation.Vertical:
            row = self.rows[section]
            if role == Qt.ItemDataRole.ToolTipRole and isinstance(row, Convention):
                return conventions.plain(row.body)
            if role not in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
                return None
            if isinstance(row, Convention):
                return row_name(row)
            return f"{row_name(row)} ({self._total(row)})"
        root = self.roots[section]
        if role == Qt.ItemDataRole.DisplayRole:
            return root.name
        report = self._reports.get(root)
        if role == Qt.ItemDataRole.ToolTipRole and report is not None:
            return QCoreApplication.translate(
                "ComplianceModel",
                "{0}: le faltan {1} secciones, sigue {2} y {3} están sin comprobar",
            ).format(
                root.name,
                sum(map(report.count, compliance.LACKS)),
                sum(map(report.count, _FOLLOWED)),
                report.count(compliance.UNCHECKED),
            )
        return None

    @override
    def data(
        self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if not index.isValid():
            return None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignCenter)
        cell = self.cell(index)
        if cell is None:
            return "…" if role == Qt.ItemDataRole.DisplayRole else None
        glyph, color = _LOOKS[cell.state]
        # How many conventions its mark is of; of «?», the others.
        counts = (
            {state: cell.count(state) for state in _COUNTED.get(cell.state, ())}
            if isinstance(cell, Cell)
            else {}
        )
        count = sum(counts.values())
        if role == Qt.ItemDataRole.DisplayRole:
            return f"{glyph} {count}" if count else glyph
        if role == Qt.ItemDataRole.ForegroundRole:
            return QBrush(color)
        state = QCoreApplication.translate("compliance", compliance.STATES[cell.state])
        if isinstance(cell, Cell) and count:
            state = " · ".join(
                QCoreApplication.translate("ComplianceModel", "{0}: {1} de {2}").format(
                    QCoreApplication.translate("compliance", compliance.STATES[one]),
                    many,
                    len(cell.rules),
                )
                for one, many in counts.items()
                if many
            )
        if role == Qt.ItemDataRole.AccessibleTextRole:
            return state
        if role in (Qt.ItemDataRole.ToolTipRole, Qt.ItemDataRole.AccessibleDescriptionRole):
            where = row_name(self.rows[index.row()])
            return f"{self.roots[index.column()].name} · {where}: {state}"
        return None
