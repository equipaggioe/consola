"""Levels 1 and 2: the capabilities with a real body.

Each module groups the atomic capabilities of one rail group and the
composites that chain them. The rule for when an inner step becomes an
atomic capability with its own button is in ADR-0004: it splits off if
rerunning it alone makes sense.

Nothing here reimplements plumbing: it all rests on `services/` (level
0). That is why most atomic capabilities are three to ten lines.
"""

from __future__ import annotations

from app.services.tasks import (
    backups,
    builders,
    consola,
    credentials,
    database,
    emulators,
    git,
    images,
    launchers,
    runners,
    tailored,
    testing,
    utils,
    vps_ops,
    vps_release,
    vps_server,
    vps_setup,
    workstation,
)

MODULES = (
    launchers,
    credentials,
    builders,
    tailored,
    images,
    emulators,
    git,
    vps_ops,
    backups,
    vps_server,
    vps_setup,
    vps_release,
    runners,
    testing,
    database,
    utils,
    workstation,
    consola,
)

__all__ = [
    "MODULES",
    "backups",
    "bind_all",
    "builders",
    "consola",
    "credentials",
    "database",
    "emulators",
    "git",
    "images",
    "launchers",
    "runners",
    "tailored",
    "testing",
    "utils",
    "vps_ops",
    "vps_release",
    "vps_server",
    "vps_setup",
    "workstation",
]


def bind_all() -> None:
    """Give a body to every implemented capability of the catalog.

    Call it after `load_catalog()`: the catalog declares the shape, and
    this replaces the stub with the function. What does not appear here
    stays a stub, and the UI draws it as one.
    """
    for module in MODULES:
        module.bind_all()
