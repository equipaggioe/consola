"""Make the key of the configuration, or bring it from its copy."""

from __future__ import annotations

from pathlib import Path
from typing import override

from PySide6.QtCore import QCoreApplication, Qt, Slot
from PySide6.QtGui import QAction, QFont, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app import theme
from app.services import vault
from app.services.key_job import KeyJob
from app.services.palettes import Palette
from app.theme import Fonts, Metrics, Spacing


def _eye(field: QLineEdit) -> QIcon:
    """Return the eye of the action, in the color of the field's text.

    A field paints only the icon of its actions, and not their text.
    """
    side = Metrics.CHECK_BOX
    ratio = 3
    image = QPixmap(side * ratio, side * ratio)
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setPen(field.palette().color(QPalette.ColorRole.Text))
    painter.setFont(theme.font(Fonts.SIZE_XS))
    painter.drawText(0, 0, side, side, Qt.AlignmentFlag.AlignCenter, "👁")
    painter.end()
    return QIcon(image)


class KeyDialog(QDialog):
    """The master password, and where the copy of the key is.

    With `new`, it makes the key and leaves its copy in a folder; if
    not, it brings the key from that copy. It closes when the keyring
    has it. What fails shows here, with what was written in place.
    """

    def __init__(
        self,
        pal: Palette,
        *,
        new: bool,
        opens: Path | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """Build it. `opens`: the file the key brought has to open."""
        super().__init__(parent)
        self.pal = pal
        self._new = new
        self._opens = opens
        self._job: KeyJob | None = None
        self.setWindowTitle(
            QCoreApplication.translate("KeyDialog", "Crear la clave de la configuración")
            if new
            else QCoreApplication.translate("KeyDialog", "Traer la clave de su copia")
        )
        self.setMinimumWidth(520)
        theme.DIALOG.on(pal).dress(self)
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(22, 20, 22, 18)
        self._lay.setSpacing(Spacing.SM)
        self._add_text(
            QCoreApplication.translate(
                "KeyDialog",
                "La clave abre la configuración de todos los repos y queda en el llavero de "
                "este equipo. Su copia, protegida con la contraseña maestra, sirve para otro "
                "equipo: guárdala fuera de este. Sin la clave y sin su copia, o sin la "
                "contraseña, no se recupera nada.",
            )
            if new
            else QCoreApplication.translate(
                "KeyDialog",
                "La copia es el archivo {0} que se guardó al crear la clave.",
            ).format(vault.COPY_NAME)
        )

        self.place = QLineEdit()
        choose = self._button(QCoreApplication.translate("KeyDialog", "Elegir…"))
        choose.setAutoDefault(False)
        choose.clicked.connect(self._choose)
        self._place_name = (
            QCoreApplication.translate("KeyDialog", "Carpeta para la copia de la clave")
            if new
            else QCoreApplication.translate("KeyDialog", "Copia de la clave")
        )
        self._add(self._place_name, self.place, choose)
        self.password = self._secret()
        self._add(
            QCoreApplication.translate(
                "KeyDialog", "Contraseña maestra, de {0} caracteres o más"
            ).format(vault.SHORTEST)
            if new
            else QCoreApplication.translate("KeyDialog", "Contraseña maestra"),
            self.password,
        )
        self.again = self._secret()
        self.again.setVisible(new)
        if new:
            self._add(
                QCoreApplication.translate("KeyDialog", "La misma contraseña, otra vez"),
                self.again,
            )
            self._add_text(
                QCoreApplication.translate(
                    "KeyDialog",
                    "Varias palabras al azar son más fuertes que una palabra con símbolos. Una "
                    "letra con acento o una ñ puede escribirse distinto en otro equipo.",
                )
            )

        self.said = QLabel()
        self.said.setTextFormat(Qt.TextFormat.PlainText)
        self.said.setWordWrap(True)
        self.said.setVisible(False)
        theme.ERROR_TEXT.on(pal).dress(self.said)
        self._lay.addWidget(self.said)

        row = QHBoxLayout()
        cancel = self._button(QCoreApplication.translate("KeyDialog", "Cancelar"))
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.go_btn = self._button(
            QCoreApplication.translate("KeyDialog", "Crear la clave")
            if new
            else QCoreApplication.translate("KeyDialog", "Traer la clave")
        )
        self.go_btn.setProperty(theme.VARIANT, "primary")
        self.go_btn.setFont(theme.font(Fonts.SIZE_XS, QFont.Weight.DemiBold))
        self.go_btn.setDefault(True)
        self.go_btn.clicked.connect(self.go)
        row.addStretch()
        row.addWidget(cancel)
        row.addWidget(self.go_btn)
        self._lay.addLayout(row)
        self.place.setFocus()

    # --- building ---
    def _button(self, text: str) -> QPushButton:
        button = QPushButton(text)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFixedHeight(Metrics.FIELD)
        button.setFont(theme.font(Fonts.SIZE_XS))
        theme.BUTTON.on(self.pal).dress(button, fill=False)
        return button

    def _add_text(self, text: str) -> None:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setFont(theme.font(Fonts.SIZE_XS))
        theme.HINT.on(self.pal).dress(label)
        self._lay.addWidget(label)

    def _add(self, name: str, field: QLineEdit, beside: QWidget | None = None) -> None:
        label = QLabel(name)
        label.setFont(theme.font(Fonts.SIZE_XS))
        label.setBuddy(field)
        theme.HINT.on(self.pal).dress(label)
        field.setFixedHeight(Metrics.FIELD)
        field.setAccessibleName(name)
        theme.FIELD.on(self.pal).dress(field, fill=False)
        row = QHBoxLayout()
        row.setSpacing(Spacing.SM)
        row.addWidget(field, 1)
        if beside is not None:
            row.addWidget(beside)
        self._lay.addWidget(label)
        self._lay.addLayout(row)

    def _secret(self) -> QLineEdit:
        """Return a password's field, with the action that shows it."""
        field = QLineEdit(self)
        field.setEchoMode(QLineEdit.EchoMode.Password)
        show = QAction(_eye(field), "", field)
        show.setCheckable(True)
        show.setToolTip(QCoreApplication.translate("KeyDialog", "Mostrar la contraseña"))

        def reveal(shown: bool) -> None:
            mode = QLineEdit.EchoMode.Normal if shown else QLineEdit.EchoMode.Password
            field.setEchoMode(mode)

        show.toggled.connect(reveal)
        field.addAction(show, QLineEdit.ActionPosition.TrailingPosition)
        return field

    # --- where ---
    @Slot()
    def _choose(self) -> None:
        dialog = QFileDialog(self, self._place_name)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if self._new:
            dialog.setFileMode(QFileDialog.FileMode.Directory)
            dialog.setOption(QFileDialog.Option.ShowDirsOnly, True)
        else:
            dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
            dialog.setNameFilter("age (*.age)")
        dialog.fileSelected.connect(self.place.setText)
        dialog.open()

    # --- doing it ---
    @Slot()
    def go(self) -> None:
        """Make the key or bring it, if what is written serves."""
        if self._job is not None:
            return
        problem = self._problem()
        self._say(problem)
        if problem:
            return
        self.go_btn.setEnabled(False)
        self._job = KeyJob(
            self.password.text(),
            Path(self.place.text().strip()),
            new=self._new,
            opens=self._opens,
        )
        self._job.done.connect(self.accept)
        self._job.failed.connect(self._on_failed)
        self._job.launch()

    def _problem(self) -> str:
        """Return what is missing of what was written, or empty."""
        written = self.place.text().strip()
        if not written:
            return QCoreApplication.translate("KeyDialog", "Falta elegir: {0}.").format(
                self._place_name
            )
        place = Path(written)
        if not place.is_absolute() or not (place.is_dir() if self._new else place.is_file()):
            return QCoreApplication.translate("KeyDialog", "No existe {0}.").format(written)
        if not self.password.text():
            return QCoreApplication.translate("KeyDialog", "Falta la contraseña maestra.")
        if self._new and self.password.text() != self.again.text():
            return QCoreApplication.translate("KeyDialog", "Las dos contraseñas no son iguales.")
        return ""

    def _say(self, text: str) -> None:
        self.said.setText(text)
        self.said.setVisible(bool(text))
        self.adjustSize()

    @Slot(str)
    def _on_failed(self, message: str) -> None:
        self._job = None
        self.go_btn.setEnabled(True)
        self._say(message)

    @override
    def reject(self) -> None:
        # The key is being saved: closing now would hide how it ended.
        if self._job is None:
            super().reject()
