"""Which conventions of canone the user has read (ADR-0144).

And which ones the user doubts or wants to discuss, kept alike. They are
marks of the reader and not of the convention: one that was not read is
in force the same. So they stay out of canone and of every
repo, in files beside Consola's INI, and no task reads them.

A convention has no id, so what is kept is the text that was read. With
it, a convention that changed since asks to be read again and shows what
changed. The possible mistake is to ask for one again, never to take as
read a text that was not seen.
"""

from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSettings

from app.services.conventions import Convention
from app.services.errors import TaskError

UNREAD = "unread"
READ = "read"
# Read, and written again since.
CHANGED = "changed"

# The marks: read, and the two that are apart from it.
SEEN = "seen"
DOUBTFUL = "doubtful"
DISCUSS = "discuss"
FILES = {
    SEEN: "conventions_read.json",
    DOUBTFUL: "conventions_doubtful.json",
    DISCUSS: "conventions_discuss.json",
}

# How alike two texts have to be to be the same convention, rewritten.
_ALIKE = 0.5

type Key = tuple[str, str, str]  # page, section and text


@dataclass(frozen=True)
class Mark:
    """The state of a convention, and the text read if it changed."""

    state: str
    before: str = ""


def path(kind: str = SEEN) -> Path:
    """Return the file of a mark, beside Consola's INI."""
    return Path(QSettings().fileName()).with_name(FILES[kind])


def load(kind: str = SEEN) -> list[Key]:
    """Return what has a mark. Nothing, if nothing was marked yet.

    A file that cannot be read stops: taking it as empty would lose
    every mark on the next one.
    """
    file = path(kind)
    return decode(file.read_text(encoding="utf-8"), str(file)) if file.is_file() else []


def decode(text: str, origin: str) -> list[Key]:
    """Return the marks a file holds. `origin` names it if it fails."""
    try:
        data = json.loads(text)
        return [(str(page), str(section), str(read)) for page, section, read in data]
    except (ValueError, TypeError) as error:
        raise TaskError(
            QCoreApplication.translate(
                "readings", "No se pueden leer las marcas de {0}: {1}"
            ).format(origin, error)
        ) from error


def save(keys: Iterable[Key], kind: str = SEEN) -> None:
    """Write the marks beside, and then over: never half written."""
    file = path(kind)
    file.parent.mkdir(parents=True, exist_ok=True)
    beside = file.with_suffix(".tmp")
    beside.write_text(
        json.dumps(sorted(set(keys)), ensure_ascii=False, indent=0), encoding="utf-8", newline="\n"
    )
    os.replace(beside, file)  # noqa: PTH105


def compare(conventions: Iterable[Convention], keys: Iterable[Key]) -> dict[Key, Mark]:
    """Return the state of each convention against what was read."""
    return _match(conventions, keys)[0]


def mark(
    conventions: list[Convention], chosen: Iterable[Convention], read: bool, kind: str = SEEN
) -> None:
    """Mark the chosen ones as read, or not, and save it.

    It reads the file again first: another tab may have written it. The
    text that a chosen one had before goes with its old mark.
    """
    keys = load(kind)
    _, origin = _match(conventions, keys)
    wanted = {c.key for c in chosen}
    gone = {origin[key] for key in wanted if key in origin}
    kept = [key for key in keys if key not in gone]
    save([*kept, *wanted] if read else kept, kind)


def carry(old: Convention, new: Convention) -> None:
    """Pass its marks on to a convention that the user changed here.

    The user has just written it: it is not one to read again.
    """
    for kind in FILES:
        keys = load(kind)
        if old.key in keys:
            save([new.key if key == old.key else key for key in keys], kind)


def _match(
    conventions: Iterable[Convention], keys: Iterable[Key]
) -> tuple[dict[Key, Mark], dict[Key, Key]]:
    """Return each one's state, and the mark it comes from."""
    wanted = list(dict.fromkeys(c.key for c in conventions))
    left = set(keys)
    marks: dict[Key, Mark] = {}
    origin: dict[Key, Key] = {}

    def take(key: Key, old: Key, state: Mark) -> None:
        marks[key], origin[key] = state, old
        left.discard(old)

    for key in wanted:
        if key in left:
            take(key, key, Mark(READ))
    # The same text in another place, once on each side: it was moved.
    missing = [key for key in wanted if key not in marks]
    texts = Counter(key[2] for key in missing)
    moved = defaultdict(list)
    for old in sorted(left):
        moved[old[2]].append(old)
    for key in missing:
        if texts[key[2]] == 1 and len(moved[key[2]]) == 1:
            take(key, moved[key[2]][0], Mark(READ))
    # What is left of a section was rewritten: the most alike goes
    # first.
    by_place = defaultdict(list)
    for old in left:
        by_place[old[:2]].append(old)
    pairs = [
        (likeness, key, old)
        for key in wanted
        if key not in marks
        for old in by_place[key[:2]]
        if (likeness := _likeness(old[2], key[2])) >= _ALIKE
    ]
    for _, key, old in sorted(pairs, key=lambda pair: (-pair[0], pair[1], pair[2])):
        if key not in marks and old in left:
            take(key, old, Mark(CHANGED, old[2]))
    for key in wanted:
        marks.setdefault(key, Mark(UNREAD))
    return marks, origin


def _likeness(old: str, new: str) -> float:
    # By words: by letters, two texts of the same length look alike.
    matcher = SequenceMatcher(None, old.split(), new.split(), autojunk=False)
    bounds: tuple[Callable[[], float], ...] = (matcher.real_quick_ratio, matcher.quick_ratio)
    if any(bound() < _ALIKE for bound in bounds):
        return 0.0
    return matcher.ratio()


def changes(old: str, new: str) -> list[tuple[str, str]]:
    """Return the pieces of both texts, in order, and what each is.

    `same`, `gone` (only in the old one) or `added` (only in the new).
    """
    before, after = _words(old), _words(new)
    out: list[tuple[str, str]] = []
    matcher = SequenceMatcher(None, before, after, autojunk=False)
    for tag, a, b, c, d in matcher.get_opcodes():
        if tag == "equal":
            out.append(("same", "".join(before[a:b])))
            continue
        if a < b:
            out.append(("gone", "".join(before[a:b])))
        if c < d:
            out.append(("added", "".join(after[c:d])))
    return out


def _words(text: str) -> list[str]:
    # Each word with the space after it, so joining gives the text back.
    words: list[str] = []
    for piece in text.split(" "):
        words.append(piece + " ")
    words[-1] = words[-1][:-1]
    return words
