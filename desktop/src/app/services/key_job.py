"""Making the key of the vault, or bringing it, without blocking.

Protecting the copy with the password takes a second, on purpose.
"""

from __future__ import annotations

from pathlib import Path
from typing import override

from PySide6.QtCore import QThread, Signal

from app.services import vault
from app.services.errors import TaskError

_alive: set[QThread] = set()


class KeyJob(QThread):
    """Make the key, or bring it from its copy."""

    done = Signal()
    failed = Signal(str)

    def __init__(
        self, password: str, place: Path, *, new: bool, opens: Path | None = None
    ) -> None:
        """Keep what is asked.

        `place` is the folder for the copy with `new`, and the copy
        without it. `opens`: see `vault.restore`.
        """
        super().__init__()
        self._password = password
        self._place = place
        self._new = new
        self._opens = opens

    def launch(self) -> None:
        """Start it, held until it ends."""
        _alive.add(self)
        self.finished.connect(lambda: _alive.discard(self))
        self.start()

    @override
    def run(self) -> None:
        try:
            if self._new:
                vault.create(self._password, self._place)
            else:
                vault.restore(self._password, self._place, self._opens)
        except TaskError as error:
            self.failed.emit(str(error))
        else:
            self.done.emit()
