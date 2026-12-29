"""The row of a key that loads its value from a file."""

from __future__ import annotations

import json
from pathlib import Path
from typing import override

from PySide6.QtCore import QCoreApplication, QStandardPaths, Qt, Signal, Slot
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QFileDialog, QLineEdit

from app import theme
from app.services.errors import TaskError
from app.services.palettes import Palette
from app.widgets.env_row import EnvRow

# A key, a certificate or an account takes a few KB.
_FILE_BYTES = 1024 * 1024


class LoadRow(EnvRow):
    """A key whose value comes from a file, with the icon to load it.

    This one is of a JSON file, which is saved on one line and can also
    be typed (`Setting.kind`).
    """

    # Why the chosen file was not taken.
    failed = Signal(str)

    @override
    def _build(self, value: str, default_display: str, label_width: int) -> None:
        super()._build(value, default_display, label_width)
        assert isinstance(self.field, QLineEdit)
        self.load_action = QAction(QCoreApplication.translate("FileRow", "Cargar archivo…"), self)
        self.load_action.triggered.connect(self.browse)
        self.field.addAction(self.load_action, QLineEdit.ActionPosition.TrailingPosition)
        self._paint_icon()

    @override
    def set_palette(self, pal: Palette) -> None:
        super().set_palette(pal)
        self._paint_icon()

    def _paint_icon(self) -> None:
        self.load_action.setIcon(theme.folder(self.field.palette().text().color()))

    @Slot()
    def browse(self) -> None:
        """Ask for the file, starting in the downloads folder."""
        title = QCoreApplication.translate("FileRow", "Cargar «{0}»").format(self.setting.display)
        downloads = QStandardPaths.StandardLocation.DownloadLocation
        dialog = QFileDialog(
            self,
            title,
            QStandardPaths.writableLocation(downloads),
            QCoreApplication.translate(
                "FileRow", "Archivos {0} ({0});;Todos los archivos (*)"
            ).format(self.setting.accepts),
        )
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setFileMode(QFileDialog.FileMode.ExistingFile)
        dialog.fileSelected.connect(self.load)
        dialog.open()

    @Slot(str)
    def load(self, path: str) -> None:
        """Take the file into the field; only Save writes it."""
        file = Path(path)
        try:
            if file.stat().st_size > _FILE_BYTES:
                raise TaskError(
                    QCoreApplication.translate("FileRow", "pesa más de 1 MB, no es este archivo.")
                )
            data = file.read_bytes()
            if not data:
                raise TaskError(QCoreApplication.translate("FileRow", "está vacío."))
            self.set_value(self.encode(data))
        except (OSError, TaskError) as error:
            self.failed.emit(
                QCoreApplication.translate("FileRow", "No se cargó {0}: {1}").format(
                    file.name, error
                )
            )

    def encode(self, data: bytes) -> str:
        """Return the file as the key saves it, or raise."""
        try:
            value = json.loads(data)
        except ValueError:
            value = None
        if not isinstance(value, dict):
            raise TaskError(QCoreApplication.translate("FileRow", "no es un objeto JSON."))
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
