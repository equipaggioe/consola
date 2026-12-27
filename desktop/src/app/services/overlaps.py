"""The conventions of other sections that may say the same thing.

It only compares words, so it is wrong at times: it points at what is
worth reading side by side, and decides nothing.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable

from app.services import conventions
from app.services.conventions import Convention

type Key = tuple[str, str, str]  # page, section and text

# How alike two have to be, from 0 to 1. With canone of 2026-12-27, it
# leaves one of each twelve conventions with another to compare it with.
_ALIKE = 0.42
# How many of them each one shows.
_MOST = 5
# What fewer words say is not enough to compare.
_FEWEST = 4
_CODE = re.compile(r"`([^`\n]+)`")
_WORD = re.compile(r"[^\W\d_]{4,}")


def _terms(item: Convention) -> set[str]:
    # The names in code, whole, and the words of the rest. Not those of
    # its sources: citing the same one is not saying the same.
    def shown(link: re.Match[str]) -> str:
        path, _ = conventions.resolve(item.page, link[2])
        return "" if path.startswith(conventions.SOURCES) else link[1]

    text = conventions.LINK.sub(shown, item.text)
    names = {f"`{name}`" for name in _CODE.findall(text)}
    return names | {word.casefold() for word in _WORD.findall(_CODE.sub(" ", text))}


class Overlaps:
    """Which ones each convention is like, asked one by one.

    A rare word weighs more than a common one. Two conventions of which
    one links to the page of the other are a reference, not a repeat.
    """

    def __init__(self, items: Iterable[Convention]) -> None:
        """Read the words of them all."""
        self._rows = {item.key: (item, _terms(item)) for item in items}
        self._holders: dict[str, list[Key]] = defaultdict(list)
        for key, (_, words) in self._rows.items():
            for word in words:
                self._holders[word].append(key)
        total = len(self._rows)
        self._weight = {
            word: math.log(total / len(keys)) ** 2 for word, keys in self._holders.items()
        }
        self._size = {
            key: math.sqrt(sum(map(self._weight.__getitem__, words)))
            for key, (_, words) in self._rows.items()
        }
        self._found: dict[Key, list[Convention]] = {}

    def of(self, item: Convention) -> list[Convention]:
        """Return the ones of other sections it is like, first the most.

        One written after the reading has none.
        """
        if item.key not in self._rows:
            return []
        if item.key not in self._found:
            self._found[item.key] = self._search(item)
        return self._found[item.key]

    def _search(self, item: Convention) -> list[Convention]:
        words = self._rows[item.key][1]
        if len(words) < _FEWEST:
            return []
        shared: dict[Key, float] = defaultdict(float)
        for word in words:
            weight = self._weight[word]
            for key in self._holders[word]:
                shared[key] += weight
        size = self._size[item.key]
        near = [
            (total / (size * self._size[key]), other)
            for key, total in shared.items()
            if total and total >= _ALIKE * size * self._size[key]
            for other, theirs in [self._rows[key]]
            if len(theirs) >= _FEWEST and not _related(item, other)
        ]
        near.sort(key=lambda pair: -pair[0])
        return [other for _, other in near[:_MOST]]


def _related(one: Convention, other: Convention) -> bool:
    if (one.page, one.section) == (other.page, other.section):
        return True
    return _names(one, other.page) or _names(other, one.page)


def _names(item: Convention, page: str) -> bool:
    return any(conventions.resolve(item.page, target)[0] == page for _, target in item.links)
