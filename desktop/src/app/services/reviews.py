"""What a person says of a convention in a repo, given to canone.

What no tool checks, someone can review: a person from the map, or an AI
from any chat. Both go through `revisar.py` of canone, which validates
it and keeps it in the repo (ADR-0339 of canone). Nothing is saved from
here, and `compliance.py` reads it back with the rest of the report.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import override

from PySide6.QtCore import QCoreApplication, QThread, Signal

from app.services import process, toolchain
from app.services.conventions import Convention
from app.services.errors import TaskError
from app.services.language import QT_TRANSLATE_NOOP

FOLLOWS = "sigue"
MISSING = "falta"
NOT_APPLICABLE = "no_aplica"
UNDECIDED = "indeterminada"
# Not a verdict: it takes out the one there was.
REMOVE = "quitar"

VERDICTS = {
    FOLLOWS: QT_TRANSLATE_NOOP("reviews", "La sigue"),
    MISSING: QT_TRANSLATE_NOOP("reviews", "Le falta"),
    NOT_APPLICABLE: QT_TRANSLATE_NOOP("reviews", "No aplica"),
    UNDECIDED: QT_TRANSLATE_NOOP("reviews", "No se pudo determinar"),
}
_TIMEOUT = 60


def quote(item: Convention, section: Iterable[Convention]) -> str:
    """Return the first line only this convention has in its section."""
    others = [other.text for other in section if other.key != item.key]
    lines = (line.strip() for line in item.body.split("\n"))
    return next(
        (line for line in lines if line and not any(line in other for other in others)), item.body
    )


def entry(item: Convention, cited: str, verdict: str, file: str, text: str, note: str) -> str:
    """Return the list `revisar.py` takes, with this review alone."""
    evidence = [{"archivo": file.strip(), "texto": text}] if file.strip() else []
    review = {
        "pagina": item.page,
        "seccion": item.section,
        "cita": cited,
        "estado": verdict,
        "evidencia": evidence,
        "nota": note.strip(),
    }
    return json.dumps([review], ensure_ascii=False)


def save(canone: Path, root: Path, review: str) -> None:
    """Give it to canone, or stop with what it says is wrong."""
    program = canone / "scripts" / "revisar.py"
    if not program.is_file():
        raise TaskError(
            QCoreApplication.translate("reviews", "No está {0}: falta actualizar canone.").format(
                program
            )
        )
    argv = [*toolchain.python_cmd(), str(program), str(root), "--registrar", "-"]
    try:
        process.capture(argv, env={"PYTHONUTF8": "1"}, timeout=_TIMEOUT, stdin_text=review)
    except TaskError as error:
        # What canone says is wrong goes after the command that ran.
        command, _, said = str(error).partition("\n")
        raise TaskError(said or command) from error


# Those running, held until they end: Qt aborts if a `QThread` that
# runs is collected.
_alive: set[ReviewSave] = set()


class ReviewSave(QThread):
    """Save a review in the background."""

    saved = Signal()
    failed = Signal(str)

    def __init__(self, canone: Path, root: Path, review: str) -> None:
        """Keep what to save."""
        super().__init__()
        self._what = (canone, root, review)

    def launch(self) -> None:
        """Start it, held until it ends."""
        _alive.add(self)
        self.finished.connect(lambda: _alive.discard(self))
        self.start()

    @override
    def run(self) -> None:
        try:
            save(*self._what)
        except (TaskError, OSError) as error:
            self.failed.emit(str(error))
        else:
            self.saved.emit()
