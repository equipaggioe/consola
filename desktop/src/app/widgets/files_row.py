"""The row of a key that holds a file per Android app."""

from __future__ import annotations

import base64
import json
from typing import override

from PySide6.QtCore import QCoreApplication, Signal, Slot
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from app import theme
from app.services import play
from app.services.errors import TaskError
from app.services.palettes import Palette
from app.services.settings import Setting
from app.theme import Fonts, Spacing
from app.widgets.env_row import EnvRow
from app.widgets.file_row import FileRow, Reader


def _certificates(data: bytes) -> tuple[str, str]:
    """Describe the zip of Play by its fingerprints, to compare them."""
    prints = [play.fingerprint(each) for each in play.certificates(data)]
    short = QCoreApplication.translate("FileRow", "cargado · {0}…").format(prints[0][:8])
    full = QCoreApplication.translate(
        "FileRow",
        "Compáralas con las de esta app en Play Console.\n"
        "Android 16 o anterior: {0}\nAndroid 17, clásica: {1}\nAndroid 17, poscuántica: {2}",
    ).format(*prints)
    return short, full


class FilesRow(EnvRow):
    """A key that holds a file per Android app, with a row each.

    An app the repo no longer has keeps its row while it holds a file,
    so it can be taken out.
    """

    failed = Signal(str)

    def __init__(
        self,
        setting: Setting,
        pieces: list[str],
        pal: Palette,
        label_width: int = 118,
        parent: QWidget | None = None,
    ) -> None:
        """Build a row per app, empty."""
        self._pieces = pieces
        self._files: dict[str, FileRow] = {}
        # What is written and cannot be read stays until a file is
        # loaded: saving must not erase it.
        self._broken = ""
        super().__init__(setting, "", pal, label_width=label_width, parent=parent)

    @override
    def _build(self, value: str, default_display: str, label_width: int) -> None:
        self._label_width = label_width
        self._rows = QVBoxLayout(self)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(6)
        self.title = QLabel(self.setting.display)
        self.title.setToolTip(self.setting.key)
        self.title.setFont(theme.font(Fonts.SIZE_SM))
        self._rows.addWidget(self.title)
        for piece in self._pieces:
            self._add(piece)

    def _add(self, piece: str) -> FileRow:
        setting = Setting(piece, self.setting.group, piece, accepts=self.setting.accepts)
        row = FileRow(setting, "", self.pal, label_width=self._label_width)
        row.label.setContentsMargins(Spacing.SM, 0, 0, 0)
        row.read_with(self._reader(piece))
        row.failed.connect(self.failed)
        row.changed.connect(self._on_file)
        self._files[piece] = row
        self._rows.addWidget(row)
        return row

    def _reader(self, piece: str) -> Reader:
        def read(data: bytes) -> tuple[str, str]:
            text = base64.b64encode(data).decode()
            for other, row in self._files.items():
                if other != piece and row.value() == text:
                    raise TaskError(
                        QCoreApplication.translate("FileRow", "es el mismo de {0}.").format(other)
                    )
            return _certificates(data)

        return read

    @property
    def files(self) -> dict[str, FileRow]:
        """Return the row of each app."""
        return self._files

    @Slot()
    def _on_file(self) -> None:
        self._broken = ""
        self.changed.emit()

    @override
    def value(self) -> str:
        if self._broken:
            return self._broken
        held = {piece: row.value() for piece, row in self._files.items() if row.value()}
        return json.dumps(held) if held else ""

    @override
    def set_value(self, value: str) -> None:
        before = self.value()
        held: dict[str, str] = {}
        self._broken = ""
        try:
            held = play.saved(value)
        except TaskError as error:
            self._broken = value
            self.title.setToolTip(str(error))
        else:
            self.title.setToolTip(self.setting.key)
        for piece in held:
            if piece not in self._files:
                self._add(piece)
        for piece, row in self._files.items():
            row.blockSignals(True)
            row.set_value(held.get(piece, ""))
            row.blockSignals(False)
        # Each compares itself with the others, now that all changed.
        for row in self._files.values():
            row.refresh()
        if self.value() != before:
            self.changed.emit()

    @override
    def set_default_display(self, default_display: str) -> None:
        """Do nothing: a file has no default."""

    @override
    def set_palette(self, pal: Palette) -> None:
        self.pal = pal
        for row in self._files.values():
            row.set_palette(pal)
