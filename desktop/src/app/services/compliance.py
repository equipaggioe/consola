"""Which sections of canone each repo follows.

`verificar.py --json` of canone says it, and this only reads its answer:
nothing here decides a state. It is asked each time it shows and never
saved (ADR-0121): it takes seconds, and any edit of a repo changes it.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import override

from PySide6.QtCore import QCoreApplication, QThread, Signal

from app.services import process, project_store, toolchain
from app.services.errors import TaskError
from app.services.language import QT_TRANSLATE_NOOP

FOLLOWS = "sigue"
MISSING = "falta"
DEPARTS = "aparta"
UNCHECKED = "sin_comprobar"
NOT_APPLICABLE = "no_aplica"

# In the order one wants to read them.
STATES = {
    MISSING: QT_TRANSLATE_NOOP("compliance", "Le falta"),
    DEPARTS: QT_TRANSLATE_NOOP("compliance", "Se aparta"),
    FOLLOWS: QT_TRANSLATE_NOOP("compliance", "La sigue, en lo comprobado"),
    UNCHECKED: QT_TRANSLATE_NOOP("compliance", "Sin comprobar"),
    NOT_APPLICABLE: QT_TRANSLATE_NOOP("compliance", "No aplica"),
}
# How many repos at a time: each is a Python that reads its whole tree.
_AT_ONCE = 4
# A repo takes 1 to 3 seconds; past this, something hangs.
_TIMEOUT = 120

type Place = tuple[str, str]  # the page and the section


@dataclass(frozen=True)
class Detail:
    """One thing that says the state of a section."""

    state: str
    text: str
    reason: str = ""
    adr: str = ""  # the file, in `docs/adr/` of the repo


@dataclass(frozen=True)
class Cell:
    """The state of a section in a repo, and what says it."""

    state: str
    details: tuple[Detail, ...]


@dataclass(frozen=True)
class Report:
    """What `verificar.py` says of a repo, section by section."""

    canone: Path
    root: Path
    cells: dict[Place, Cell]

    @property
    def name(self) -> str:
        """Return the name of the repo, which is its folder's."""
        return self.root.name

    def count(self, state: str) -> int:
        """Return how many sections are in a state."""
        return sum(cell.state == state for cell in self.cells.values())


def read(canone: Path, root: Path) -> Report:
    """Ask canone for the state of a repo, as its files are now."""
    program = canone / "scripts" / "verificar.py"
    argv = [*toolchain.python_cmd(), str(program), "--repo", str(root), "--json"]
    # In UTF-8 whatever the code page of the machine is.
    return decode(process.capture(argv, env={"PYTHONUTF8": "1"}, timeout=_TIMEOUT), canone, root)


def decode(text: str, canone: Path, root: Path) -> Report:
    """Return the report that `verificar.py --json` wrote."""
    try:
        (repo,) = json.loads(text)
        cells = {
            (str(entry["pagina"]), str(entry["seccion"])): Cell(
                _known(entry["estado"]),
                tuple(
                    Detail(
                        _known(detail["estado"]),
                        str(detail["texto"]),
                        str(detail.get("motivo", "")),
                        str(detail.get("adr", "")),
                    )
                    for detail in entry["detalles"]
                ),
            )
            for entry in repo["secciones"]
        }
    except (ValueError, TypeError, KeyError) as error:
        raise TaskError(
            QCoreApplication.translate(
                "compliance", "verificar.py no contestó lo que se espera sobre {0}: {1}"
            ).format(root.name, error)
        ) from error
    return Report(canone, root, cells)


def _known(state: str) -> str:
    # A state this version does not know is not shown as another one.
    if state not in STATES:
        raise ValueError(state)
    return state


def open_repos(canone: Path) -> list[Path]:
    """Return the repos open as tabs, without canone."""
    itself = project_store.identity(str(canone))
    return [path for path in project_store.paths() if project_store.identity(str(path)) != itself]


def applied(reports: Iterable[Report], place: Place) -> int:
    """Return in how many repos a section is in force."""
    return sum(
        place in report.cells and report.cells[place].state != NOT_APPLICABLE for report in reports
    )


def missing_markdown(report: Report, place: Place | None = None) -> str:
    """Return what a repo is missing, to give it to the assistant.

    Of one section, or of all of them under their pages.
    """
    lines = [
        QCoreApplication.translate("compliance", "Lo que le falta a {0} según canone:").format(
            report.name
        )
    ]
    for where, cell in report.cells.items():
        texts = [d.text for d in cell.details if d.state == MISSING]
        if texts and place in (None, where):
            lines += ["", f"## {where[0]}, «{where[1]}»", "", *(f"- {text}" for text in texts)]
    return "\n".join(lines) + "\n" if len(lines) > 1 else ""


# Those running, held until they end: Qt aborts if a `QThread` that
# runs is collected.
_alive: set[ComplianceProbe] = set()


class ComplianceProbe(QThread):
    """Ask canone for several repos in the background.

    `answered` carries each `Report` as it comes; `failed`, the repo and
    why it has none. After `stop` it emits neither, and does not start
    the repos that were waiting.
    """

    answered = Signal(object)
    failed = Signal(object, str)

    def __init__(self, canone: Path, roots: Sequence[Path]) -> None:
        """Keep what to ask for."""
        super().__init__()
        self.canone = canone
        self.roots = list(roots)
        self._stop = threading.Event()

    def launch(self) -> None:
        """Start it, held until it ends."""
        _alive.add(self)
        self.finished.connect(lambda: _alive.discard(self))
        self.start()

    def stop(self) -> None:
        """Emit nothing more: nobody looks at it now."""
        self._stop.set()

    @override
    def run(self) -> None:
        with ThreadPoolExecutor(_AT_ONCE) as pool:
            pool.map(self._ask, self.roots)

    def _ask(self, root: Path) -> None:
        if self._stop.is_set():
            return
        try:
            report = read(self.canone, root)
        except (TaskError, OSError) as error:
            if not self._stop.is_set():
                self.failed.emit(root, str(error))
            return
        if not self._stop.is_set():
            self.answered.emit(report)
