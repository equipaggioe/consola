"""What canone says to read for each goal.

Its README has the table of the goals («Aplicación»), and the one of
`plataformas/`, which pages each page is read with («Páginas»). Both are
read as they are: a goal added there shows here.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from app.services import conventions
from app.services.conventions import Convention, Page

_README = "README.md"
_PLATFORMS = f"{conventions.PLATFORMS}/{_README}"
_STACK = "stack.md"
# In the row of the goal that has one for each platform.
_WITH = "«Se lee con»"
_NAME = re.compile(r"`([\w-]+\.md)`")


@dataclass(frozen=True)
class Goal:
    """A goal, with the pages it takes and their parts of stack.md."""

    name: str
    pages: frozenset[str]
    blocks: frozenset[str] = frozenset()

    def takes(self, item: Convention) -> bool:
        """Return whether a convention is read for it."""
        return item.page in self.pages or (item.page == _STACK and item.section in self.blocks)


def read(root: Path, pages: list[Page]) -> list[Goal]:
    """Return the goals whose pages the reader has, platforms first."""
    known = {page.name for page in pages}
    platforms: list[Goal] = []
    others: list[Goal] = []
    for name, what in _rows(root / _README, "Aplicación"):
        linked = {conventions.resolve(_README, m[2])[0] for m in conventions.LINK.finditer(what)}
        if _WITH in what:
            platforms = _platforms(root, pages, linked & known - {_STACK})
        elif linked & known:
            others.append(Goal(conventions.plain(name), frozenset(linked & known)))
    return [*platforms, *others]


def _platforms(root: Path, pages: list[Page], common: set[str]) -> list[Goal]:
    # One for each page of a platform, with the pages all of them take.
    titles = {page.name: page.title for page in pages}
    stack = next((page for page in pages if page.name == _STACK), None)
    headings = [section.title for section in stack.sections if section.title] if stack else []
    found = []
    for link, covers, beside in _rows(root / _PLATFORMS, "Páginas"):
        target = conventions.LINK.search(link)
        name = conventions.resolve(_PLATFORMS, target[2])[0] if target else ""
        if name not in titles:
            continue
        own = {name, *(f"{conventions.PLATFORMS}/{other}" for other in _NAME.findall(beside))}
        blocks = {h for h in headings if any(titles[p].startswith(h) for p in own & set(titles))}
        label = f"{titles[name]}: {conventions.plain(covers)}"
        found.append(Goal(label, frozenset(own & set(titles) | common), frozenset(blocks)))
    return found


def _rows(path: Path, section: str) -> Iterator[list[str]]:
    """Yield the cells of each row of the first table of a section."""
    if not path.is_file():
        return
    _, _, rest = path.read_text(encoding="utf-8").partition(f"\n## {section}\n")
    table = list(_table(rest.split("\n## ", 1)[0].splitlines()))
    # The first two are the names of the columns and the line under.
    for line in table[2:]:
        yield [cell.strip() for cell in line.strip().strip("|").split(" | ")]


def _table(lines: Iterable[str]) -> Iterator[str]:
    inside = False
    for line in lines:
        if line.startswith("|"):
            inside = True
            yield line
        elif inside:
            return
