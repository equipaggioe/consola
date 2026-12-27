"""A page of text with links, whose links the arrows go through."""

from __future__ import annotations

from typing import override

from PySide6.QtCore import QCoreApplication, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QTextBrowser, QWidget

from app import theme
from app.theme import Spacing


class LinkBrowser(QTextBrowser):
    """A read-only page that Tab leaves at once.

    Qt stops Tab at each link, and a page of names in code has dozens.
    Here left and right go through the links, and Enter follows one; it
    follows none by itself: `anchorClicked` says which.
    """

    def __init__(self, name: str, size: int) -> None:
        """Build the empty page. `name` is for assistive technology."""
        super().__init__()
        self.setAccessibleName(name)
        self.setAccessibleDescription(
            QCoreApplication.translate(
                "LinkBrowser", "Izquierda y derecha pasan por los enlaces, y Enter abre uno"
            )
        )
        self.setFont(theme.font(size))
        self.document().setDefaultFont(theme.font(size))
        self.document().setDocumentMargin(Spacing.MD)
        self.setOpenLinks(False)
        theme.focus_frame(self)

    @override
    def focusNextPrevChild(self, next: bool) -> bool:
        return QWidget.focusNextPrevChild(self, next)

    @override
    def keyPressEvent(self, ev: QKeyEvent) -> None:
        plain = ev.modifiers() in (
            Qt.KeyboardModifier.NoModifier,
            Qt.KeyboardModifier.KeypadModifier,
        )
        if plain and ev.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            super().focusNextPrevChild(ev.key() == Qt.Key.Key_Right)
            # Past the last link Qt goes on to the next control.
            self.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        super().keyPressEvent(ev)
