"""The `.wslconfig` of this account: WSL's memory, and giving it back.

WSL reads it when it starts, for all its distros: those of the runners
and of testing, and any other. A change holds from the next start, after
`wsl --shutdown` or once no distro is left running. Without `memory`,
WSL takes half of the RAM.

`autoMemoryReclaim=dropCache` gives Windows back, once WSL is idle, the
cache of files. It is what WSL 3.0.5 already did without the file: it
is written so that a WSL that changes its default does not change it.
Only these two keys are touched: the rest of the file, comments
included, stays.
"""

from __future__ import annotations

import re
from pathlib import Path

from app.services import memory

RECLAIM = "dropCache"
_SECTION = re.compile(r"\s*\[([^\]]+)\]\s*$")


def path() -> Path:
    """Return the `.wslconfig` of this account."""
    return Path.home() / ".wslconfig"


def value(cap: str) -> str:
    """Return a cap as `memory` of `.wslconfig` takes it: whole MB.

    A percentage is of the RAM of this PC; `ValueError` if it is not a
    cap (`memory.normalize`).
    """
    cap = memory.normalize(cap)
    total = memory.total_ram() if cap.endswith("%") else 0
    return f"{memory.to_bytes(cap, total) // 2**20}MB"


def default() -> str:
    """Return the cap WSL takes without `memory`, as a size: `15.9G`.

    Half of the RAM, written as the field takes it.
    """
    return f"{memory.gb(memory.total_ram() // 2).removesuffix('.0')}G"


def read(text: str, section: str, key: str) -> str:
    """Return a key of a section, empty if it is not there."""
    current = ""
    for line in text.splitlines():
        found = _SECTION.match(line)
        if found:
            current = found.group(1).strip().lower()
        elif current == section.lower() and "=" in line and not line.lstrip().startswith("#"):
            name, _, rest = line.partition("=")
            if name.strip().lower() == key.lower():
                return rest.strip()
    return ""


def put(text: str, section: str, key: str, new: str) -> str:
    """Return the text with the key set, or taken off if `new` is empty.

    The section is created at the end if missing; an empty one that is
    left stays.
    """
    lines = text.splitlines()
    current = ""
    end = None
    for index, line in enumerate(lines):
        found = _SECTION.match(line)
        if found:
            if current == section.lower():
                break
            current = found.group(1).strip().lower()
            if current == section.lower():
                end = index + 1
            continue
        if current != section.lower():
            continue
        end = index + 1
        name, equal, _ = line.partition("=")
        if equal and not line.lstrip().startswith("#") and name.strip().lower() == key.lower():
            if new:
                lines[index] = f"{key}={new}"
            else:
                del lines[index]
            return "\n".join(lines) + "\n"
    if not new:
        return text
    if end is None:
        lines += ([""] if lines and lines[-1].strip() else []) + [f"[{section}]"]
        end = len(lines)
    # After the last line of the section that is not blank.
    while end > 0 and not lines[end - 1].strip():
        end -= 1
    lines.insert(end, f"{key}={new}")
    return "\n".join(lines) + "\n"


def settled(text: str, cap: str) -> str:
    """Return the text with the memory of WSL and `autoMemoryReclaim`.

    An empty cap takes `memory` off: WSL takes half of the RAM.
    """
    text = put(text, "wsl2", "memory", value(cap) if cap.strip() else "")
    return put(text, "experimental", "autoMemoryReclaim", RECLAIM)


def limit(text: str) -> int:
    """Return in bytes the memory WSL takes with this text.

    Half of the RAM without `memory`, as WSL does.
    """
    written = read(text, "wsl2", "memory")
    total = memory.total_ram()
    if not written:
        return total // 2
    try:
        return memory.to_bytes(memory.normalize(written), total)
    except ValueError:
        return total // 2
