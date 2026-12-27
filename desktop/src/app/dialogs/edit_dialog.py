"""Rewrite a convention of canone."""

from __future__ import annotations

from pathlib import Path
from typing import override

from PySide6.QtCore import QCoreApplication
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QWidget

from app import theme
from app.dialogs.change_dialog import ChangeDialog
from app.services import editing
from app.services.conventions import Convention
from app.services.editing import Change
from app.services.palettes import Palette
from app.theme import Fonts, Spacing, mono

_LINES = 9


class EditDialog(ChangeDialog):
    """The text of a convention, as canone has it in its page."""

    def __init__(
        self, root: Path, before: Convention, pal: Palette, parent: QWidget | None = None
    ) -> None:
        """Build it with the text of now."""
        super().__init__(
            root, QCoreApplication.translate("EditDialog", "Editar la convención"), pal, parent
        )
        self._before = before
        self.text = QPlainTextEdit(before.text)
        self.text.setFont(mono(theme.font(Fonts.SIZE_SM)))
        # Tab goes to the buttons, and not into the text.
        self.text.setTabChangesFocus(True)
        self.text.setMinimumHeight(self.text.fontMetrics().lineSpacing() * _LINES + 2 * Spacing.MD)
        self.fields.addWidget(
            self.label(QCoreApplication.translate("EditDialog", "Texto en Markdown"), self.text)
        )
        self.fields.addWidget(self.text, 1)
        note = QLabel(
            QCoreApplication.translate(
                "EditDialog",
                "Cambia solo estas líneas de {0} y verifica canone. El commit lo haces tú.",
            ).format(before.page)
        )
        note.setWordWrap(True)
        note.setFont(theme.font(Fonts.SIZE_XS))
        theme.HINT.on(pal).dress(note)
        self.fields.addWidget(note)
        self.text.setFocus()

    @override
    def make(self) -> Change:
        return editing.rewrite(self.root, self._before, self.text.toPlainText())

    @override
    def lock(self, locked: bool) -> None:
        self.text.setReadOnly(locked)
