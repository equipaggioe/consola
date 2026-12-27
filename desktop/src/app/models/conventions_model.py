"""The model of the tree of canone's conventions."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, overload, override

from PySide6.QtCore import (
    QAbstractItemModel,
    QCoreApplication,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import QBrush

from app.services import conventions, readings
from app.services.conventions import Convention, Page
from app.services.language import QT_TRANSLATE_NOOP
from app.theme import Colors, Metrics

# The mark of each state before the text, told apart by its shape too.
_DOTS = {readings.UNREAD: "● ", readings.CHANGED: "◆ ", readings.READ: ""}
STATES = {
    readings.UNREAD: QT_TRANSLATE_NOOP("conventions_model", "Sin leer"),
    readings.CHANGED: QT_TRANSLATE_NOOP("conventions_model", "Releer: cambió desde que la leíste"),
    readings.READ: QT_TRANSLATE_NOOP("conventions_model", "Leída"),
}
# The marks apart from the reading, with their signs.
FLAGS = {
    readings.DOUBTFUL: QT_TRANSLATE_NOOP("conventions_model", "Dudosa"),
    readings.DISCUSS: QT_TRANSLATE_NOOP("conventions_model", "Por discutir"),
}
SIGNS = {readings.DOUBTFUL: "¿?", readings.DISCUSS: "¡!"}
_HEADERS = (
    QT_TRANSLATE_NOOP("conventions_model", "Convención"),
    QT_TRANSLATE_NOOP("conventions_model", "Por leer"),
)
# How much of a convention its row holds: the tree is a map.
_ROW_TEXT = 160


@dataclass(eq=False)
class _Node:
    """A row: a page, a section or a convention."""

    parent: _Node | None
    row: int
    label: str = ""
    item: Convention | None = None
    children: list[_Node] = field(default_factory=list)

    def add(self, label: str, item: Convention | None = None) -> _Node:
        """Append a child and return it."""
        child = _Node(self, len(self.children), label, item)
        self.children.append(child)
        return child

    def items(self) -> list[Convention]:
        """Return the conventions at or below this row."""
        if self.item is not None:
            return [self.item]
        return [c for child in self.children for c in child.items()]


def section_name(title: str) -> str:
    """Return how a section shows; the first one has no title."""
    return title or QCoreApplication.translate("ConventionsModel", "Al comienzo")


def summary(item: Convention) -> str:
    """Return the first line of a convention, or what its table is."""
    first = item.body.split("\n", 1)[0]
    if first.startswith("|"):
        return QCoreApplication.translate("ConventionsModel", "Tabla: {0}").format(
            conventions.plain(first.strip("| ").replace(" | ", ", "))
        )
    if first.startswith("```"):
        return QCoreApplication.translate("ConventionsModel", "Estructura")
    text = conventions.plain(first)
    return text if len(text) <= _ROW_TEXT else text[:_ROW_TEXT].rstrip() + "…"


class ConventionsModel(QAbstractItemModel):
    """Pages, their sections and their conventions, with a checkbox.

    The boxes choose what to copy; they outlive a filter. The second
    column counts what is left to read.
    """

    chosen_changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        """Start empty."""
        super().__init__(parent)
        self._root = _Node(None, 0)
        self._by_key: dict[readings.Key, _Node] = {}
        self._marks: Mapping[readings.Key, readings.Mark] = {}
        self._flags: Mapping[str, set[readings.Key]] = {}
        self.chosen: set[readings.Key] = set()

    def set_pages(
        self,
        pages: Iterable[Page],
        shown: set[readings.Key],
        marks: Mapping[readings.Key, readings.Mark],
        flags: Mapping[str, set[readings.Key]],
    ) -> None:
        """Rebuild the tree with the conventions that are shown.

        `flags`: those that have each of `FLAGS`.
        """
        self.beginResetModel()
        self._flags = flags
        self._root, self._marks = _Node(None, 0), marks
        self._by_key.clear()
        for page in pages:
            sections = [
                (section.title, [c for c in section.conventions if c.key in shown])
                for section in page.sections
            ]
            if not any(items for _, items in sections):
                continue
            top = self._root.add(page.title)
            for title, items in sections:
                if items:
                    node = top.add(section_name(title))
                    for item in items:
                        self._by_key[item.key] = node.add(summary(item), item)
        self.endResetModel()

    def convention(self, index: QModelIndex | QPersistentModelIndex) -> Convention | None:
        """Return the convention of a row, or None for a group's."""
        return self._node(index).item if index.isValid() else None

    def index_of(self, item: Convention) -> QModelIndex:
        """Return the row of a convention, invalid if it is filtered."""
        node = self._by_key.get(item.key)
        return QModelIndex() if node is None else self.createIndex(node.row, 0, node)

    def visible(self) -> list[Convention]:
        """Return the conventions of the tree, in order."""
        return self._root.items()

    def clear_chosen(self) -> None:
        """Uncheck every box."""
        self.chosen.clear()
        self._boxes_changed()

    def _node(self, index: QModelIndex | QPersistentModelIndex) -> _Node:
        return index.internalPointer() if index.isValid() else self._root

    def _state(self, item: Convention) -> str:
        return self._marks[item.key].state

    def _boxes_changed(self) -> None:
        # A box changes those above and below it.
        role = [Qt.ItemDataRole.CheckStateRole]
        stack = [self._root]
        while stack:
            node = stack.pop()
            if node.children:
                first, last = node.children[0], node.children[-1]
                self.dataChanged.emit(
                    self.createIndex(first.row, 0, first),
                    self.createIndex(last.row, 0, last),
                    role,
                )
                stack += [child for child in node.children if child.item is None]
        self.chosen_changed.emit()

    # --- QAbstractItemModel ---
    @override
    def index(
        self, row: int, column: int, parent: QModelIndex | QPersistentModelIndex = QModelIndex()
    ) -> QModelIndex:
        node = self._node(parent)
        if not 0 <= row < len(node.children) or not 0 <= column < len(_HEADERS):
            return QModelIndex()
        return self.createIndex(row, column, node.children[row])

    @overload
    def parent(self) -> QObject | None: ...

    @overload
    def parent(self, child: QModelIndex | QPersistentModelIndex, /) -> QModelIndex: ...

    @override
    def parent(
        self, child: QModelIndex | QPersistentModelIndex | None = None, /
    ) -> QObject | QModelIndex | None:
        if child is None:
            return super().parent()  # the QObject's
        if not child.isValid():
            return QModelIndex()
        up = self._node(child).parent
        if up is None or up is self._root:
            return QModelIndex()
        return self.createIndex(up.row, 0, up)

    @override
    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        if parent.isValid() and parent.column() != 0:
            return 0
        return len(self._node(parent).children)

    @override
    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return len(_HEADERS)

    @override
    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return QCoreApplication.translate("conventions_model", _HEADERS[section])
        return None

    @override
    def flags(self, index: QModelIndex | QPersistentModelIndex) -> Qt.ItemFlag:
        flags = super().flags(index)
        return flags | Qt.ItemFlag.ItemIsUserCheckable if index.column() == 0 else flags

    @override
    def setData(
        self,
        index: QModelIndex | QPersistentModelIndex,
        value: Any,
        role: int = Qt.ItemDataRole.EditRole,
    ) -> bool:
        if role != Qt.ItemDataRole.CheckStateRole or not index.isValid():
            return False
        keys = {item.key for item in self._node(index).items()}
        if Qt.CheckState(value) == Qt.CheckState.Checked:
            self.chosen |= keys
        else:
            self.chosen -= keys
        self._boxes_changed()
        return True

    @override
    def data(
        self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if not index.isValid():
            return None
        if role == Qt.ItemDataRole.SizeHintRole:
            # As wide as its column: only the height counts, for its
            # box to be a target of 24 px.
            return QSize(0, Metrics.TARGET) if index.column() == 0 else None
        node = self._node(index)
        if index.column() == 1:
            return self._count_data(node, role)
        if role == Qt.ItemDataRole.CheckStateRole:
            return self._box(node)
        if node.item is None:
            named = role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole)
            return node.label if named else None
        state = self._state(node.item)
        if role == Qt.ItemDataRole.DisplayRole:
            signs = (f"{SIGNS[flag]} " for flag in FLAGS if node.item.key in self._flags[flag])
            return "".join((_DOTS[state], *signs, node.label))
        if role == Qt.ItemDataRole.AccessibleTextRole:
            return node.label
        if role in (Qt.ItemDataRole.ToolTipRole, Qt.ItemDataRole.AccessibleDescriptionRole):
            said = [STATES[state], *(FLAGS[f] for f in FLAGS if node.item.key in self._flags[f])]
            return ". ".join(QCoreApplication.translate("conventions_model", s) for s in said)
        if role == Qt.ItemDataRole.ForegroundRole:
            if state == readings.CHANGED:
                return QBrush(Colors.WARNING)
            return QBrush(Colors.ON_SURFACE_VARIANT) if state == readings.READ else None
        return None

    def _box(self, node: _Node) -> Qt.CheckState:
        keys = [item.key for item in node.items()]
        checked = sum(key in self.chosen for key in keys)
        if checked == 0:
            return Qt.CheckState.Unchecked
        full = checked == len(keys)
        return Qt.CheckState.Checked if full else Qt.CheckState.PartiallyChecked

    def _count_data(self, node: _Node, role: int) -> Any:
        # A group's second column: what is left to read, and of how
        # many.
        if node.item is not None:
            return None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        if role == Qt.ItemDataRole.ForegroundRole:
            return QBrush(Colors.ON_SURFACE_VARIANT)
        items = node.items()
        left = sum(self._state(item) != readings.READ for item in items)
        if role == Qt.ItemDataRole.DisplayRole:
            return f"{left} / {len(items)}"
        if role in (Qt.ItemDataRole.ToolTipRole, Qt.ItemDataRole.AccessibleTextRole):
            return QCoreApplication.translate("ConventionsModel", "{0} por leer de {1}").format(
                left, len(items)
            )
        return None
