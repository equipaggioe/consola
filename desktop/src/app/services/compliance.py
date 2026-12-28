"""Which sections and conventions of canone each repo follows.

`verificar.py --json` of canone says it, and this only reads its answer:
nothing here checks a repo. What someone reviewed comes in the same
answer, with states of its own. It answers by section, and quotes the
conventions each check is about: with the quotes, each convention gets
the state of its own checks. It is asked each time it shows and never
saved (ADR-0121): it takes seconds, and any edit of a repo changes it.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, override

from PySide6.QtCore import QCoreApplication, QThread, Signal

from app.services import conventions, process, project_store, toolchain
from app.services.conventions import Convention, Section
from app.services.errors import TaskError
from app.services.language import QT_TRANSLATE_NOOP

FOLLOWS = "sigue"
MISSING = "falta"
DEPARTS = "aparta"
# What a review says, and no tool: of a person or an AI.
SAID_FOLLOWS = "dice_que_sigue"
SAID_MISSING = "dice_que_falta"
# The review there was is of another text or of another file.
STALE = "por_revisar"
UNCHECKED = "sin_comprobar"
NOT_APPLICABLE = "no_aplica"

# In the order one wants to read them.
STATES = {
    MISSING: QT_TRANSLATE_NOOP("compliance", "Le falta"),
    DEPARTS: QT_TRANSLATE_NOOP("compliance", "Se aparta"),
    SAID_MISSING: QT_TRANSLATE_NOOP("compliance", "Le falta, según una revisión"),
    FOLLOWS: QT_TRANSLATE_NOOP("compliance", "La sigue, en lo comprobado"),
    SAID_FOLLOWS: QT_TRANSLATE_NOOP("compliance", "La sigue, según una revisión"),
    STALE: QT_TRANSLATE_NOOP("compliance", "Por revisar de nuevo"),
    UNCHECKED: QT_TRANSLATE_NOOP("compliance", "Sin comprobar"),
    NOT_APPLICABLE: QT_TRANSLATE_NOOP("compliance", "No aplica"),
}
# Missing, whoever says it.
LACKS = (MISSING, SAID_MISSING)
# How many repos at a time: each is a Python that reads its whole tree.
AT_ONCE = 4
# A repo takes 1 to 3 seconds; past this, something hangs.
_TIMEOUT = 120

type Place = tuple[str, str]  # the page and the section
type Row = Place | Convention  # what the map has a row of


@dataclass(frozen=True)
class Review:
    """What someone said of a convention in a repo."""

    verdict: str
    author: str
    ai: bool
    date: str
    note: str = ""
    evidence: tuple[tuple[str, str], ...] = ()  # the file, and its piece
    checkable: str = ""  # the tool that could check it


@dataclass(frozen=True)
class Detail:
    """One thing that says the state of a section."""

    state: str
    text: str
    reason: str = ""
    adr: str = ""  # the file, in `docs/adr/` of the repo
    # A piece of each convention it is about: none, of all the section.
    quotes: tuple[str, ...] = ()
    review: Review | None = None


@dataclass(frozen=True)
class Rule:
    """The state of a convention in a repo, and what says it."""

    convention: Convention
    state: str
    details: tuple[Detail, ...]

    @property
    def review(self) -> Review | None:
        """Return what someone said of it, in force or not."""
        return next((d.review for d in self.details if d.review is not None), None)


@dataclass(frozen=True)
class Cell:
    """The state of a section in a repo, and what says it."""

    state: str
    details: tuple[Detail, ...]
    rules: tuple[Rule, ...] = ()

    def count(self, state: str) -> int:
        """Return how many of its conventions are in a state."""
        return sum(rule.state == state for rule in self.rules)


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

    def at(self, row: Row) -> Cell | Rule | None:
        """Return the state of a section or of a convention."""
        if not isinstance(row, Convention):
            return self.cells.get(row)
        cell = self.cells.get((row.page, row.section))
        rules = cell.rules if cell is not None else ()
        return next((rule for rule in rules if rule.convention.key == row.key), None)


def read(canone: Path, root: Path) -> Report:
    """Ask canone for the state of a repo, as its files are now."""
    program = canone / "scripts" / "verificar.py"
    argv = [*toolchain.python_cmd(), str(program), "--repo", str(root), "--json"]
    # In UTF-8 whatever the code page of the machine is.
    answer = process.capture(argv, env={"PYTHONUTF8": "1"}, timeout=_TIMEOUT)
    return decode(answer, canone, root, _sections(canone, conventions.stamp(canone)))


@lru_cache(maxsize=1)
def _sections(canone: Path, stamp: object) -> dict[Place, Section]:
    # Once for all the repos, until a page changes.
    del stamp
    return {
        (section.page, section.title): section
        for page in conventions.load(canone)
        for section in page.sections
    }


def decode(text: str, canone: Path, root: Path, sections: Mapping[Place, Section]) -> Report:
    """Return the report that `verificar.py --json` wrote."""
    try:
        (repo,) = json.loads(text)
        cells: dict[Place, Cell] = {}
        for entry in repo["secciones"]:
            place = (str(entry["pagina"]), str(entry["seccion"]))
            state = _known(entry["estado"])
            details = tuple(
                Detail(
                    _known(detail["estado"]),
                    str(detail["texto"]),
                    str(detail.get("motivo", "")),
                    str(detail.get("adr", "")),
                    tuple(map(str, detail["citas"])),
                    _review(detail["revision"], str(detail["texto"]))
                    if "revision" in detail
                    else None,
                )
                for detail in entry["detalles"]
            )
            cells[place] = Cell(state, details, _rules(sections.get(place), state, details))
    except (ValueError, TypeError, KeyError) as error:
        raise TaskError(
            QCoreApplication.translate(
                "compliance", "verificar.py no contestó lo que se espera sobre {0}: {1}"
            ).format(root.name, error)
        ) from error
    return Report(canone, root, cells)


def _review(found: Mapping[str, Any], note: str) -> Review:
    return Review(
        str(found["estado"]),
        str(found["autor"]),
        bool(found["ia"]),
        str(found["fecha"]),
        note,
        tuple((str(e["archivo"]), str(e["texto"])) for e in found["evidencia"]),
        str(found["comprobable"]),
    )


def _rules(section: Section | None, state: str, details: tuple[Detail, ...]) -> tuple[Rule, ...]:
    """Return the state of each convention of a section.

    The worst of its checks. Without any it is unchecked, unless an ADR
    departs from the whole section or the section does not apply. A
    review that says it does not apply weighs more than no check.
    """
    whole = tuple(d for d in details if d.state == DEPARTS and not d.quotes)
    found = []
    for item in section.conventions if section is not None else ():
        own = tuple(d for d in details if any(quote in item.text for quote in d.quotes))
        if not own and state != NOT_APPLICABLE:
            own = whole
        states = {detail.state for detail in own}
        if any(d.review is not None and d.state == NOT_APPLICABLE for d in own):
            states.discard(UNCHECKED)
        missed = NOT_APPLICABLE if state == NOT_APPLICABLE else UNCHECKED
        found.append(Rule(item, next((s for s in STATES if s in states), missed), own))
    return tuple(found)


def _known(state: str) -> str:
    # A state this version does not know is not shown as another one.
    if state not in STATES:
        raise ValueError(state)
    return state


def open_repos(canone: Path) -> list[Path]:
    """Return the repos open as tabs, without canone."""
    itself = project_store.identity(str(canone))
    return [path for path in project_store.paths() if project_store.identity(str(path)) != itself]


@dataclass(frozen=True)
class Answers:
    """What canone said of several repos, and the errors."""

    canone: Path
    roots: tuple[Path, ...]
    reports: dict[Path, Report]
    errors: dict[Path, str]


# The last answer of each repo while Consola is open: the reader says
# with it who follows a convention.
_latest: dict[Path, Report] = {}


def remember(report: Report) -> None:
    """Keep the last answer of a repo."""
    _latest[report.root] = report


def forget(root: Path) -> None:
    """Drop the answer of a repo that could not be verified."""
    _latest.pop(root, None)


def latest(canone: Path) -> list[Report]:
    """Return the last answers of the open repos, in their order."""
    return [_latest[root] for root in open_repos(canone) if root in _latest]


def repos_text(reports: Iterable[Report], item: Convention) -> str:
    """Return the repos of a convention by state, as Markdown."""
    found = [(report.name, report.at(item)) for report in reports]
    cells = [(name, cell) for name, cell in found if cell is not None]
    in_force = [cell for _, cell in cells if cell.state != NOT_APPLICABLE]
    if in_force and not any(cell.details for cell in in_force):
        return QCoreApplication.translate(
            "compliance", "Repos donde rige: {0}. Ninguna herramienta la comprueba."
        ).format(len(in_force))
    lines = []
    for state, title in STATES.items():
        names = [name for name, cell in cells if cell.state == state]
        if names and state != NOT_APPLICABLE:
            name = QCoreApplication.translate("compliance", title)
            lines.append(f"- **{name}:** {', '.join(names)}")
    return "\n".join(lines)


def applied(reports: Iterable[Report], place: Place) -> int:
    """Return in how many repos a section is in force."""
    return sum(
        place in report.cells and report.cells[place].state != NOT_APPLICABLE for report in reports
    )


def missing_texts(details: Iterable[Detail]) -> list[str]:
    """Return what is missing, saying who says it if it is no tool."""
    said = QCoreApplication.translate("compliance", "{0} (según {1})")
    return [
        detail.text if detail.review is None else said.format(detail.text, detail.review.author)
        for state in LACKS
        for detail in details
        if detail.state == state
    ]


def missing_markdown(report: Report, row: Row | None = None) -> str:
    """Return what a repo is missing, to give it to the assistant.

    Of a convention, of a section, or of all of them under their pages.
    """
    lines = [
        QCoreApplication.translate("compliance", "Lo que le falta a {0} según canone:").format(
            report.name
        )
    ]
    if row is None:
        shown: dict[Place, Cell | Rule | None] = {**report.cells}
    else:
        place = (row.page, row.section) if isinstance(row, Convention) else row
        shown = {place: report.at(row)}
    for where, cell in shown.items():
        texts = missing_texts(cell.details) if cell is not None else []
        if texts:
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
        with ThreadPoolExecutor(AT_ONCE) as pool:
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
