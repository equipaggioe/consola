"""What editing and moving a convention of canone share."""

from __future__ import annotations

from pathlib import Path
from typing import override

from PySide6.QtCore import QCoreApplication, Qt, Slot
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from app import theme
from app.services import editing
from app.services.conventions import Convention
from app.services.editing import CanoneCheck, Change
from app.services.errors import TaskError
from app.services.palettes import Palette
from app.theme import Fonts, Metrics, Spacing


class ChangeDialog(QDialog):
    """It writes the change, and asks canone what it thinks of it.

    It closes when canone passes it. If not, it says why, and the change
    can be undone, or left as it is to fix the rest by hand.
    """

    def __init__(
        self, root: Path, title: str, pal: Palette, parent: QWidget | None = None
    ) -> None:
        """Build what is below the fields, which a subclass puts."""
        super().__init__(parent)
        self.root = root
        self.pal = pal
        # The change that was written, if it was.
        self.change: Change | None = None
        self._check: CanoneCheck | None = None
        self.setWindowTitle(title)
        self.setMinimumWidth(640)
        theme.DIALOG.on(pal).dress(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(Spacing.SM)
        self.fields = QVBoxLayout()
        self.fields.setSpacing(Spacing.SM)
        lay.addLayout(self.fields)
        self.said = QLabel()
        self.said.setTextFormat(Qt.TextFormat.PlainText)
        self.said.setWordWrap(True)
        self.said.setVisible(False)
        self.said.setFont(theme.font(Fonts.SIZE_XS))
        lay.addWidget(self.said)

        row = QHBoxLayout()
        self.undo_btn = self._button(QCoreApplication.translate("ChangeDialog", "Deshacer"))
        self.undo_btn.setAutoDefault(False)
        self.undo_btn.setVisible(False)
        self.undo_btn.clicked.connect(self._undo)
        self.close_btn = self._button(QCoreApplication.translate("ChangeDialog", "Cancelar"))
        self.close_btn.setAutoDefault(False)
        self.close_btn.clicked.connect(self.reject)
        self.save_btn = self._button(QCoreApplication.translate("ChangeDialog", "Guardar"))
        self.save_btn.setProperty(theme.VARIANT, "primary")
        self.save_btn.setFont(theme.font(Fonts.SIZE_XS, QFont.Weight.DemiBold))
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self._save)
        row.addWidget(self.undo_btn)
        row.addStretch()
        row.addWidget(self.close_btn)
        row.addWidget(self.save_btn)
        lay.addLayout(row)

    def make(self) -> Change:
        """Return the change the fields ask for."""
        raise NotImplementedError

    def lock(self, locked: bool) -> None:
        """Leave the fields as they are, or let them change."""
        raise NotImplementedError

    @property
    def item(self) -> Convention | None:
        """Return the convention as it was left, if it changed."""
        return None if self.change is None else self.change.item

    def _button(self, text: str) -> QPushButton:
        button = QPushButton(text)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(Metrics.FIELD)
        button.setFont(theme.font(Fonts.SIZE_XS))
        theme.BUTTON.on(self.pal).dress(button, fill=False)
        return button

    def label(self, name: str, field: QWidget) -> QLabel:
        """Name a field, for the eye and for a screen reader."""
        label = QLabel(name)
        label.setFont(theme.font(Fonts.SIZE_XS))
        label.setBuddy(field)
        theme.HINT.on(self.pal).dress(label)
        field.setAccessibleName(name)
        theme.FIELD.on(self.pal).dress(field, fill=False)
        return label

    def _say(self, text: str, *, warn: bool) -> None:
        (theme.ERROR_TEXT if warn else theme.HINT).on(self.pal).dress(self.said)
        self.said.setText(text)
        self.said.setVisible(bool(text))
        self.adjustSize()

    # --- writing ---
    @Slot()
    def _save(self) -> None:
        try:
            change = self.make()
            editing.apply(change)
        except (TaskError, OSError) as error:
            self._say(str(error), warn=True)
            return
        self.change = change
        self.lock(True)
        self.save_btn.setEnabled(False)
        self.close_btn.setText(QCoreApplication.translate("ChangeDialog", "Cerrar"))
        self._say(
            QCoreApplication.translate("ChangeDialog", "Guardada. Verificando canone…"), warn=False
        )
        self._check = CanoneCheck(self.root)
        self._check.checked.connect(self._on_checked)
        self._check.failed.connect(self._on_failed)
        self._check.launch()

    @Slot(list)
    def _on_checked(self, failures: list[str]) -> None:
        self._check = None
        if not failures:
            self.accept()
            return
        head = QCoreApplication.translate(
            "ChangeDialog", "Quedó guardada, y canone no pasa su verificación:"
        )
        self._on_failed("\n".join([head, *(f"- {failure}" for failure in failures)]))

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        self._check = None
        self._say(message, warn=True)
        self.undo_btn.setVisible(True)
        self.undo_btn.setFocus()

    @Slot()
    def _undo(self) -> None:
        assert self.change is not None
        try:
            editing.undo(self.change)
        except (TaskError, OSError) as error:
            self._say(str(error), warn=True)
            return
        self.change = None
        self.undo_btn.setVisible(False)
        self.save_btn.setEnabled(True)
        self.close_btn.setText(QCoreApplication.translate("ChangeDialog", "Cancelar"))
        self.lock(False)
        self._say(
            QCoreApplication.translate("ChangeDialog", "Deshecho: la página está como antes."),
            warn=False,
        )

    @override
    def reject(self) -> None:
        # What was written stays: closing is not undoing it.
        if self.change is None:
            super().reject()
        else:
            self.accept()
