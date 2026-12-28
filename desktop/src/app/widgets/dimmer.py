"""Dim what is asked again after a click, until the answer comes."""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import suppress

from PySide6.QtCore import QElapsedTimer, QObject, QTimer, Slot
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

# Faint enough to notice, and still read.
OPACITY = 0.45
# This machine answers in milliseconds: with less, it would only blink.
AT_LEAST = 300


class Dimmer(QObject):
    """Dims widgets from a click until what they show is new.

    Only for a click: what asks by itself, as the bar every 10 s, does
    not dim. The widgets still work while dimmed.
    """

    def __init__(self, parent: QObject) -> None:
        """Build it with nothing dimmed."""
        super().__init__(parent)
        self._widgets: list[QWidget] = []
        self._since = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._clear)

    @property
    def dimmed(self) -> bool:
        """Return whether something is dimmed."""
        return bool(self._widgets)

    def start(self, widgets: Iterable[QWidget]) -> None:
        """Dim these widgets, in place of those dimmed."""
        self._clear()
        for widget in widgets:
            effect = QGraphicsOpacityEffect(widget)
            effect.setOpacity(OPACITY)
            widget.setGraphicsEffect(effect)
            self._widgets.append(widget)
        self._since.start()

    def end(self) -> None:
        """Say that the answer came: they come back."""
        if self._widgets and not self._timer.isActive():
            self._timer.start(max(0, AT_LEAST - self._since.elapsed()))

    @Slot()
    def _clear(self) -> None:
        self._timer.stop()
        for widget in self._widgets:
            # A list asked again has new boxes, and the old ones are
            # gone.
            with suppress(RuntimeError):
                widget.setGraphicsEffect(None)  # pyrefly: ignore[bad-argument-type]
        self._widgets.clear()
