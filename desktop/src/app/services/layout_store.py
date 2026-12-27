"""What the layout of the window keeps between sessions.

Which sections are open or folded, the width of the right column and
how the console and the section below it share their height. Like the
hidden sections (`services/section_visibility.py`), it is a preference
of the app and not of the repo, in QSettings: every repo opens with the
last layout chosen in any of them.

Only what the user chose is saved: a section folded or opened by the
app itself (Parámetros, which opens with each action) does not count.
"""

from __future__ import annotations

import json

from PySide6.QtCore import QSettings

_EXPANDED_KEY = "ui/expanded_sections"
_RIGHT_WIDTH_KEY = "ui/right_width"
# Beside each section that goes below the console: the
# console holds little next to what one reads.
_CONSOLE_SHARE_KEYS = {
    "explorador": "ui/console_share",
    "registro": "ui/console_share_journal",
    "convenciones": "ui/console_share_conventions",
    "cumplimiento": "ui/console_share_compliance",
}


def _expanded() -> dict[str, bool]:
    try:
        raw = json.loads(str(QSettings().value(_EXPANDED_KEY, "") or "{}"))
    except ValueError:
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): bool(v) for k, v in raw.items()}


def expanded(section_id: str, default: bool) -> bool:
    """Return whether a section opens, or `default` if never chosen."""
    return _expanded().get(section_id, default)


def set_expanded(section_id: str, value: bool) -> None:
    """Save that a section was opened or folded."""
    state = _expanded()
    state[section_id] = value
    QSettings().setValue(_EXPANDED_KEY, json.dumps(state, sort_keys=True))


def right_width() -> int | None:
    """Return the saved width of the right column, if there is one."""
    try:
        width = int(str(QSettings().value(_RIGHT_WIDTH_KEY, "")))
    except ValueError:
        return None
    return width if width > 0 else None


def set_right_width(width: int) -> None:
    """Save the width of the right column."""
    QSettings().setValue(_RIGHT_WIDTH_KEY, width)


def console_share(beside: str) -> float | None:
    """Return the console's part of the height beside a section.

    None while the bar between them was never moved.
    """
    try:
        share = float(str(QSettings().value(_CONSOLE_SHARE_KEYS[beside], "")))
    except ValueError:
        return None
    return share if 0 < share < 1 else None


def set_console_share(beside: str, share: float) -> None:
    """Save the part of the height the console takes."""
    QSettings().setValue(_CONSOLE_SHARE_KEYS[beside], round(float(share), 4))
