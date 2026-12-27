"""Take a convention of canone to another place."""

from __future__ import annotations

from collections.abc import Callable
from typing import override

from PySide6.QtCore import QCoreApplication, Slot
from PySide6.QtWidgets import QComboBox, QLabel, QStyledItemDelegate, QWidget

from app import theme
from app.dialogs.change_dialog import ChangeDialog
from app.models.conventions_model import section_name, summary
from app.services import editing
from app.services.conventions import Convention, Library, Section
from app.services.editing import Change
from app.services.palettes import Palette
from app.theme import Fonts, Metrics

# How much of a convention a list shows.
_SHOWN = 90


class MoveDialog(ChangeDialog):
    """The page, the section and the place in it."""

    def __init__(
        self, library: Library, before: Convention, pal: Palette, parent: QWidget | None = None
    ) -> None:
        """Build it where the convention is now."""
        super().__init__(
            library.root,
            QCoreApplication.translate("MoveDialog", "Mover la convención"),
            pal,
            parent,
        )
        self._before = before
        # Only a section that has a list takes a bullet.
        self._sections: dict[str, list[Section]] = {
            page.name: sections
            for page in library.pages
            if (
                sections := [s for s in page.sections if any(map(editing.can_move, s.conventions))]
            )
        }
        text = QLabel(self._short(before))
        text.setWordWrap(True)
        self.fields.addWidget(text)
        self.page = self._list(
            QCoreApplication.translate("MoveDialog", "Página"), self._fill_sections
        )
        self.section = self._list(
            QCoreApplication.translate("MoveDialog", "Sección"), self._fill_places
        )
        self.place = self._list(QCoreApplication.translate("MoveDialog", "Lugar"), None)
        note = QLabel(
            QCoreApplication.translate(
                "MoveDialog",
                "En otra página, sus enlaces se escriben de nuevo. Si una tabla de «Cumplimiento» "
                "la cita, canone lo dice al verificar.",
            )
        )
        note.setWordWrap(True)
        note.setFont(theme.font(Fonts.SIZE_XS))
        theme.HINT.on(pal).dress(note)
        self.fields.addWidget(note)
        for page in self._sections:
            self.page.addItem(page, page)
        self.page.setCurrentIndex(self.page.findData(before.page))
        self._fill_sections()
        self.section.setCurrentIndex(self.section.findData(before.section))
        self._fill_places()
        self.page.setFocus()

    def _list(self, name: str, slot: Callable[[], None] | None) -> QComboBox:
        combo = QComboBox()
        combo.setItemDelegate(QStyledItemDelegate(combo))
        combo.setFixedHeight(Metrics.FIELD)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(20)
        if slot is not None:
            combo.activated.connect(slot)
        self.fields.addWidget(self.label(name, combo))
        self.fields.addWidget(combo)
        return combo

    def _short(self, item: Convention) -> str:
        text = summary(item)
        return text if len(text) <= _SHOWN else text[:_SHOWN].rstrip() + "…"

    @Slot()
    def _fill_sections(self) -> None:
        self.section.clear()
        for section in self._sections[self.page.currentData()]:
            self.section.addItem(section_name(section.title), section.title)
        self._fill_places()

    @Slot()
    def _fill_places(self) -> None:
        """Offer the start of the list and after each other bullet."""
        self.place.clear()
        title = self.section.currentData()
        section = next(s for s in self._sections[self.page.currentData()] if s.title == title)
        bullets = [c for c in section.conventions if editing.can_move(c)]
        first = QCoreApplication.translate("MoveDialog", "Al comienzo")
        self.place.addItem(first, (bullets[0], False))
        after = QCoreApplication.translate("MoveDialog", "Después de: {0}")
        for item in bullets:
            if item.key != self._before.key:
                self.place.addItem(after.format(self._short(item)), (item, True))

    @override
    def make(self) -> Change:
        beside, after = self.place.currentData()
        return editing.move(self.root, self._before, beside, after=after)

    @override
    def lock(self, locked: bool) -> None:
        for combo in (self.page, self.section, self.place):
            combo.setEnabled(not locked)
