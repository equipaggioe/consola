"""A one-line field that shows the start of its text."""

from __future__ import annotations

from typing import override

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QFocusEvent, QResizeEvent
from PySide6.QtWidgets import QLineEdit, QWidget


class LineField(QLineEdit):
    """A QLineEdit whose end is what a narrow column hides.

    Qt scrolls a line to keep the cursor in view, and a text just set
    leaves it at the end: narrowed, the field showed the tail. Here the
    cursor goes back to the start when the text is set from outside,
    when the field is left and when its width changes.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        """Build the field, showing the start of its text."""
        super().__init__(text, parent)
        self.textChanged.connect(self._on_text)
        self.setCursorPosition(0)

    @Slot()
    def _on_text(self) -> None:
        # While one types, the cursor stays where it is.
        if not self.hasFocus():
            self.setCursorPosition(0)

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        # Also with the focus, which dragging a line does not take.
        self.setCursorPosition(0)

    @override
    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        # Going to another window, or to the field's own menu, is not
        # leaving it: the cursor waits where it was.
        if event.reason() not in (
            Qt.FocusReason.ActiveWindowFocusReason,
            Qt.FocusReason.PopupFocusReason,
        ):
            self.setCursorPosition(0)
