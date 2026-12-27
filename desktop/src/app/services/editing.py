"""Change a convention in its page of canone: its text or its place.

It writes only the lines of that convention. The page is read again
before writing, as `conventions.py` does: if any other convention would
change, or the new text would be more than one, nothing is written. What
canone thinks of the change is for `verificar.py` (`CanoneCheck`), and
the commit, for the user.
"""

from __future__ import annotations

import os
import posixpath
from dataclasses import dataclass, replace
from pathlib import Path
from typing import override

from PySide6.QtCore import QCoreApplication, QThread, Signal

from app.services import conventions, process, toolchain
from app.services.conventions import BULLET, LINK, Convention, Page
from app.services.errors import TaskError

_TIMEOUT = 120
_FAILURE = "  - "

type _Placed = tuple[str, str, str, str]  # section, heading, kind and text


@dataclass(frozen=True)
class Change:
    """What to write in each page, and what it had, to undo it."""

    before: dict[Path, bytes]
    after: dict[Path, bytes]
    # The convention as it is left.
    item: Convention


# --- its text ---


def rewrite(root: Path, item: Convention, text: str) -> Change:
    """Return the change of the text of a convention for another."""
    text = "\n".join(line.rstrip() for line in text.strip().splitlines())
    if not text:
        raise TaskError(
            QCoreApplication.translate("editing", "Una convención no puede quedar vacía.")
        )
    path = root / item.page
    raw, lines, end = _open(path)
    start = _find(lines, item)
    lines[start : start + _height(item.text)] = text.split("\n")
    new = replace(item, text=text)
    old = conventions.parse(item.page, _text(raw))
    page = conventions.parse(item.page, "\n".join(lines))
    wanted = [(*place[:3], text) if at == item.line else place for at, place in _placed(old)]
    if [place for _, place in _placed(page)] != wanted or _notes(old) != _notes(page):
        raise TaskError(
            QCoreApplication.translate(
                "editing",
                "Así escrita deja de ser una sola convención, o cambia otra de la página. "
                "Una viñeta empieza con «- », y lo que sigue dentro de ella lleva dos espacios.",
            )
        )
    return Change({path: raw}, {path: end.join(lines).encode()}, new)


# --- its place ---


def can_move(item: Convention) -> bool:
    """Return whether it has a place of its own: a bullet has.

    The order of a numbered list is part of what it says, and a table or
    a paragraph goes with what is around it.
    """
    return item.kind == BULLET


def move(root: Path, item: Convention, beside: Convention, *, after: bool) -> Change:
    """Return the change that takes a bullet next to another one."""
    if beside.key == item.key and beside.line == item.line:
        raise TaskError(QCoreApplication.translate("editing", "Ya está en ese lugar."))
    source, target = root / item.page, root / beside.page
    raw, lines, end = _open(source)
    start, height = _find(lines, item), _height(item.text)
    if not _in_list(lines, start - 1) and not _in_list(lines, start + height):
        raise TaskError(
            QCoreApplication.translate(
                "editing", "Es la única de su lista: moverla la dejaría vacía."
            )
        )
    text = item.text if item.page == beside.page else relocate(item.text, item.page, beside.page)
    before: dict[Path, bytes] = {source: raw}
    written: dict[Path, bytes] = {}
    if source == target:
        at = _find(lines, beside) + (_height(beside.text) if after else 0)
        del lines[start : start + height]
        at -= height if at > start else 0
        lines[at:at] = text.split("\n")
        written[source] = end.join(lines).encode()
    else:
        del lines[start : start + height]
        written[source] = end.join(lines).encode()
        before[target], lines, end = _open(target)
        at = _find(lines, beside) + (_height(beside.text) if after else 0)
        lines[at:at] = text.split("\n")
        written[target] = end.join(lines).encode()
    if written == before:
        raise TaskError(QCoreApplication.translate("editing", "Ya está en ese lugar."))
    new = replace(
        item,
        page=beside.page,
        section=beside.section,
        heading=beside.heading,
        lead=beside.lead,
        text=text,
        line=at + 1,
    )
    _check_move(root, before, written, item, new)
    return Change(before, written, new)


def relocate(text: str, page: str, other: str) -> str:
    """Return a text with its links as another page writes them."""

    def link(target: str) -> str:
        if "://" in target:
            return target
        path, anchor = conventions.resolve(page, target)
        mark = f"#{anchor}" if anchor else ""
        if path == other and mark:
            return mark
        folder = posixpath.dirname(other) or "."
        slash = "/" if target.partition("#")[0].endswith("/") else ""
        return posixpath.relpath(path, folder) + slash + mark

    return LINK.sub(lambda m: f"[{m[1]}]({link(m[2])})", text)


def _check_move(
    root: Path,
    before: dict[Path, bytes],
    after: dict[Path, bytes],
    item: Convention,
    new: Convention,
) -> None:
    # Every other convention stays, and this one is where it was sent.
    kept: list[tuple[str, _Placed]] = []
    left: list[tuple[str, _Placed]] = []
    for path in before:
        name = path.relative_to(root).as_posix()
        old, page = (conventions.parse(name, _text(raw[path])) for raw in (before, after))
        if _notes(old) != _notes(page):
            break
        kept += [
            (name, place) for at, place in _placed(old) if (name, at) != (item.page, item.line)
        ]
        left += [
            (name, place) for at, place in _placed(page) if (name, at) != (new.page, new.line)
        ]
    else:
        if kept == left:
            return
    raise TaskError(
        QCoreApplication.translate(
            "editing", "Moverla ahí cambiaría otra convención. No se cambió nada."
        )
    )


# --- writing ---


def apply(change: Change) -> None:
    """Write it, if the pages are still those it was made from."""
    _swap(change.before, change.after)


def undo(change: Change) -> None:
    """Leave the pages as they were, if nobody has written them."""
    _swap(change.after, change.before)


def _swap(old: dict[Path, bytes], new: dict[Path, bytes]) -> None:
    for path, raw in old.items():
        if path.read_bytes() != raw:
            raise _stale(path)
    for path, raw in new.items():
        # Beside, and then over: never half written.
        beside = path.with_suffix(".tmp")
        beside.write_bytes(raw)
        os.replace(beside, path)  # noqa: PTH105


# --- the lines of a page ---


def _open(path: Path) -> tuple[bytes, list[str], str]:
    # Its bytes, its lines and how they end.
    raw = path.read_bytes()
    text = raw.decode("utf-8")
    end = "\r\n" if "\r\n" in text else "\n"
    return raw, text.split(end), end


def _text(raw: bytes) -> str:
    return raw.decode("utf-8").replace("\r\n", "\n")


def _height(text: str) -> int:
    return text.count("\n") + 1


def _find(lines: list[str], item: Convention) -> int:
    """Return where it starts, if it is still there as it was read."""
    start = item.line - 1
    if lines[start : start + _height(item.text)] != item.text.split("\n"):
        raise _stale(Path(item.page))
    return start


def _stale(path: Path) -> TaskError:
    return TaskError(
        QCoreApplication.translate(
            "editing", "{0} cambió desde que se leyó. No se cambió nada: vuelve a intentarlo."
        ).format(path.name)
    )


def _in_list(lines: list[str], at: int) -> bool:
    # A bullet, or the inside of one.
    return 0 <= at < len(lines) and lines[at].startswith(("- ", "  "))


def _placed(page: Page) -> list[tuple[int, _Placed]]:
    # Each convention by its line, with all that has to stay.
    return [
        (item.line, (item.section, item.heading, item.kind, item.text))
        for section in page.sections
        for item in section.conventions
    ]


def _notes(page: Page) -> list[tuple[str, list[str]]]:
    # Those of a section that is only its notes are its conventions.
    return [
        (
            section.title,
            [n for n in section.notes if n not in {c.text for c in section.conventions}],
        )
        for section in page.sections
    ]


# --- what canone says of it ---


def failures(root: Path) -> list[str]:
    """Run `verificar.py` on canone, and return what fails."""
    program = root / "scripts" / "verificar.py"
    if not program.is_file():
        raise TaskError(
            QCoreApplication.translate("editing", "No está {0}: no se puede verificar.").format(
                program
            )
        )
    said = process.capture(
        [*toolchain.python_cmd(), str(program), "--canone"],
        env={"PYTHONUTF8": "1"},
        timeout=_TIMEOUT,
        check=False,
    )
    # First what fails, and after a blank line what does not count.
    head, _, rest = said.strip().partition("\n")
    if "incumplimiento" not in head:
        raise TaskError(said.strip()[-500:])
    found = []
    for line in rest.strip("\n").splitlines():
        if not line.startswith(_FAILURE):
            break
        found.append(line.removeprefix(_FAILURE))
    return found


# Those running, held until they end: Qt aborts if a `QThread` that
# runs is collected.
_alive: set[CanoneCheck] = set()


class CanoneCheck(QThread):
    """Ask canone about itself in the background."""

    # What it does not pass; empty if all is well.
    checked = Signal(list)
    failed = Signal(str)

    def __init__(self, root: Path) -> None:
        """Keep which canone."""
        super().__init__()
        self._root = root

    def launch(self) -> None:
        """Start it, held until it ends."""
        _alive.add(self)
        self.finished.connect(lambda: _alive.discard(self))
        self.start()

    @override
    def run(self) -> None:
        try:
            found = failures(self._root)
        except (TaskError, OSError) as error:
            self.failed.emit(str(error))
        else:
            self.checked.emit(found)
