"""The row of a key that holds a file in base64."""

from __future__ import annotations

import base64
from collections.abc import Callable
from typing import override

from PySide6.QtCore import QCoreApplication, Qt, Signal, Slot
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QLineEdit

from app.services import play
from app.services.errors import TaskError
from app.widgets.line_field import LineField
from app.widgets.load_row import LoadRow

# What a file holds, in short and in full; it raises on another one.
type Reader = Callable[[bytes], tuple[str, str]]


def _loaded(data: bytes) -> tuple[str, str]:
    """Describe a file of which nothing is known."""
    del data
    return QCoreApplication.translate("FileRow", "cargado"), ""


class _FileField(LineField):
    """A field that shows the state of a file and is not typed in.

    Enter and Space ask for a file, and Delete empties it: the icon
    inside a field takes no focus of its own.
    """

    asked = Signal()
    emptied = Signal()

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.asked.emit()
        elif event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.emptied.emit()
        else:
            super().keyPressEvent(event)


class FileRow(LoadRow):
    """A key that holds any other file, in base64.

    Its field shows whether there is one, not the base64.
    """

    _content = ""
    _reader: Reader = staticmethod(_loaded)

    @override
    def _make_field(self, value: str) -> LineField:
        field = _FileField()
        field.setReadOnly(True)
        field.asked.connect(self.browse)
        field.emptied.connect(self.clear)
        self._content = value
        return field

    @override
    def _build(self, value: str, default_display: str, label_width: int) -> None:
        super()._build(value, default_display, label_width)
        self.refresh()

    def read_with(self, reader: Reader) -> None:
        """Describe the file with `reader`, which also checks it."""
        self._reader = reader
        self.refresh()

    @override
    def encode(self, data: bytes) -> str:
        self._reader(data)
        return base64.b64encode(data).decode()

    @override
    def value(self) -> str:
        return self._content

    @override
    def set_value(self, value: str) -> None:
        if value == self._content:
            return
        self._content = value
        self.refresh()
        self._restyle()
        self.changed.emit()

    @Slot()
    def clear(self) -> None:
        """Leave the key without a file."""
        self.set_value("")

    def refresh(self) -> None:
        """Show the state of what it holds."""
        text, detail = QCoreApplication.translate("FileRow", "falta"), ""
        if self._content:
            try:
                text, detail = self._reader(play.decode(self._content))
            except TaskError as error:
                text = QCoreApplication.translate("FileRow", "no se puede leer")
                detail = str(error)
        assert isinstance(self.field, QLineEdit)
        # The text is a state: `changed` tells of the value.
        self.field.blockSignals(True)
        self.field.setText(text)
        self.field.setCursorPosition(0)
        self.field.blockSignals(False)
        keys = QCoreApplication.translate("FileRow", "Enter elige un archivo y Supr lo quita.")
        self.field.setToolTip(f"{detail}\n{keys}" if detail else keys)
