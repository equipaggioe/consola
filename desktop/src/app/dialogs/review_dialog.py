"""What a person says of a convention in a repo, and where it shows."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt, Slot
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.services import conventions, reviews
from app.services.compliance import Review
from app.services.conventions import Convention
from app.services.palettes import Palette
from app.services.reviews import ReviewSave
from app.theme import Fonts, Metrics, Spacing


class ReviewDialog(QDialog):
    """The verdict, its evidence and its note. Canone validates them.

    It closes when canone has saved it. What canone rejects shows here,
    with what was written still in place.
    """

    def __init__(
        self,
        canone: Path,
        root: Path,
        item: Convention,
        cited: str,
        before: Review | None,
        pal: Palette,
        parent: QWidget | None = None,
    ) -> None:
        """Build it. `before`: the review there is, to correct it."""
        super().__init__(parent)
        self._canone, self._root = canone, root
        self._item, self._cited = item, cited
        self._save: ReviewSave | None = None
        self.pal = pal
        self.setWindowTitle(
            QCoreApplication.translate("ReviewDialog", "Revisar en {0}").format(root.name)
        )
        self.setMinimumWidth(560)
        theme.DIALOG.on(pal).dress(self)

        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(22, 20, 22, 18)
        self._lay.setSpacing(Spacing.SM)
        text = QLabel(conventions.plain(item.body))
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setWordWrap(True)
        self._lay.addWidget(text)

        self.verdict = QComboBox()
        self.verdict.setItemDelegate(QStyledItemDelegate(self.verdict))
        self.verdict.setFixedHeight(Metrics.FIELD)
        for value, name in reviews.VERDICTS.items():
            self.verdict.addItem(QCoreApplication.translate("reviews", name), value)
        self._add(QCoreApplication.translate("ReviewDialog", "En este repo"), self.verdict)

        self.file = QLineEdit()
        self.file.setFixedHeight(Metrics.FIELD)
        self.file.setPlaceholderText("server/src/app/main.py")
        choose = self._button(QCoreApplication.translate("ReviewDialog", "Elegir…"))
        choose.setToolTip(QCoreApplication.translate("ReviewDialog", "Elegir un archivo del repo"))
        choose.clicked.connect(self._choose)
        self._add(
            QCoreApplication.translate("ReviewDialog", "Archivo donde se ve"), self.file, choose
        )
        self.piece = self._text(3)
        self._add(
            QCoreApplication.translate("ReviewDialog", "Fragmento de ese archivo (opcional)"),
            self.piece,
        )
        self.note = self._text(3)
        self._add(QCoreApplication.translate("ReviewDialog", "Por qué, si no la sigue"), self.note)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.setVisible(False)
        theme.ERROR_TEXT.on(pal).dress(self.error)
        self._lay.addWidget(self.error)
        self._lay.addLayout(self._build_buttons(before is not None))

        if before is not None:
            self.verdict.setCurrentIndex(max(0, self.verdict.findData(before.verdict)))
            self.note.setPlainText(before.note)
            if before.evidence:
                file, piece = before.evidence[0]
                self.file.setText(file)
                self.piece.setPlainText(piece)
        self.verdict.setFocus()

    def _build_buttons(self, removes: bool) -> QHBoxLayout:
        row = QHBoxLayout()
        self.remove_btn = self._button(
            QCoreApplication.translate("ReviewDialog", "Quitar la revisión")
        )
        self.remove_btn.setAutoDefault(False)
        self.remove_btn.clicked.connect(self._remove)
        self.remove_btn.setVisible(removes)
        cancel = self._button(QCoreApplication.translate("ReviewDialog", "Cancelar"))
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.save_btn = self._button(QCoreApplication.translate("ReviewDialog", "Guardar"))
        self.save_btn.setProperty(theme.VARIANT, "primary")
        self.save_btn.setFont(theme.font(Fonts.SIZE_XS, QFont.Weight.DemiBold))
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self._keep)
        row.addWidget(self.remove_btn)
        row.addStretch()
        row.addWidget(cancel)
        row.addWidget(self.save_btn)
        return row

    def _button(self, text: str) -> QPushButton:
        button = QPushButton(text)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(Metrics.FIELD)
        button.setFont(theme.font(Fonts.SIZE_XS))
        theme.BUTTON.on(self.pal).dress(button, fill=False)
        return button

    def _text(self, lines: int) -> QPlainTextEdit:
        field = QPlainTextEdit()
        # Tab goes to the next field, and not into the text.
        field.setTabChangesFocus(True)
        field.setFixedHeight(field.fontMetrics().lineSpacing() * lines + 2 * Spacing.MD)
        return field

    def _add(self, name: str, field: QWidget, beside: QWidget | None = None) -> None:
        label = QLabel(name)
        label.setFont(theme.font(Fonts.SIZE_XS))
        label.setBuddy(field)
        theme.HINT.on(self.pal).dress(label)
        field.setAccessibleName(name)
        theme.FIELD.on(self.pal).dress(field, fill=False)
        row = QHBoxLayout()
        row.setSpacing(Spacing.SM)
        row.addWidget(field, 1)
        if beside is not None:
            row.addWidget(beside)
        self._lay.addWidget(label)
        self._lay.addLayout(row)

    # --- the file ---
    @Slot()
    def _choose(self) -> None:
        dialog = QFileDialog(
            self,
            QCoreApplication.translate("ReviewDialog", "Archivo donde se ve"),
            str(self._root),
        )
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
        dialog.fileSelected.connect(self.set_file)
        dialog.open()

    @Slot(str)
    def set_file(self, path: str) -> None:
        """Write it as the repo names it; one outside stays whole."""
        chosen = Path(path)
        inside = chosen.is_relative_to(self._root)
        self.file.setText((chosen.relative_to(self._root) if inside else chosen).as_posix())

    # --- saving ---
    @Slot()
    def _keep(self) -> None:
        self._send(self.verdict.currentData())

    @Slot()
    def _remove(self) -> None:
        self._send(reviews.REMOVE)

    def _send(self, verdict: str) -> None:
        if self._save is not None:
            return
        gone = verdict == reviews.REMOVE
        review = reviews.entry(
            self._item,
            self._cited,
            verdict,
            "" if gone else self.file.text(),
            "" if gone else self.piece.toPlainText(),
            "" if gone else self.note.toPlainText(),
        )
        self.error.setVisible(False)
        self.save_btn.setEnabled(False)
        self._save = ReviewSave(self._canone, self._root, review)
        self._save.saved.connect(self.accept)
        self._save.failed.connect(self._on_failed)
        self._save.launch()

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        self._save = None
        self.save_btn.setEnabled(True)
        self.error.setText(message)
        self.error.setVisible(True)
        self.adjustSize()
