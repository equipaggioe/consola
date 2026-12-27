"""The model of the map: sections of canone by repo."""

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

from app.services import compliance
from app.services.compliance import Cell, Place, Report
from app.theme import Colors

# Each state by its shape and its color: the color alone does not say
# it.
_LOOKS = {
    compliance.MISSING: ("✕", Colors.ERROR),
    compliance.DEPARTS: ("≠", Colors.WARNING),
    compliance.FOLLOWS: ("✓", Colors.SUCCESS),
    compliance.UNCHECKED: ("?", Colors.ON_SURFACE_VARIANT),
    compliance.NOT_APPLICABLE: ("", Colors.ON_SURFACE_VARIANT),
}


def place_name(place: Place) -> str:
    """Return a section after its page, as the map names it."""
    return f"{PurePosixPath(place[0]).stem} › {place[1]}"


class ComplianceModel(QAbstractTableModel):
    """A row for each section and a column for each repo."""

    def __init__(self, parent: QObject | None = None) -> None:
        """Start empty."""
        super().__init__(parent)
        self.places: list[Place] = []
        self.roots: list[Path] = []
        self._reports: Mapping[Path, Report] = {}

    def set_map(
        self, places: list[Place], roots: Sequence[Path], reports: Mapping[Path, Report]
    ) -> None:
        """Show these sections and repos. One may have no report yet."""
        self.beginResetModel()
        self.places, self.roots, self._reports = places, list(roots), reports
        self.endResetModel()

    def cell(self, index: QModelIndex | QPersistentModelIndex) -> Cell | None:
        """Return what a cell shows, or None without a report."""
        report = self._reports.get(self.roots[index.column()])
        return report.cells.get(self.places[index.row()]) if report is not None else None

    # --- QAbstractTableModel ---
    @override
    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.places)

    @override
    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.roots)

    @override
    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if orientation == Qt.Orientation.Vertical:
            named = role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole)
            return place_name(self.places[section]) if named else None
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
                report.count(compliance.MISSING),
                report.count(compliance.FOLLOWS),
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
        if role == Qt.ItemDataRole.DisplayRole:
            return glyph
        if role == Qt.ItemDataRole.ForegroundRole:
            return QBrush(color)
        state = QCoreApplication.translate("compliance", compliance.STATES[cell.state])
        if role == Qt.ItemDataRole.AccessibleTextRole:
            return state
        if role in (Qt.ItemDataRole.ToolTipRole, Qt.ItemDataRole.AccessibleDescriptionRole):
            where = place_name(self.places[index.row()])
            return f"{self.roots[index.column()].name} · {where}: {state}"
        return None
