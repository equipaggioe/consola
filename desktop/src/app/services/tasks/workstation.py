"""Prepare this machine with canone's `setup.ps1`."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication

from app.services import userenv, workstation
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.registry import registry


def prepare_machine(
    ctx: TaskContext, tools: list[str] | None = None, android_dir: str = "", flutter_dir: str = ""
) -> None:
    """Install the chosen tools, in the versions of canone.

    `setup.ps1` skips what is already right, asks Windows once for the
    administrator and stops at the first one that fails. What it
    installed before stays, so the environment is reread either way.
    """
    if not tools:
        raise TaskError(
            QCoreApplication.translate("workstation", "No se eligió ninguna herramienta.")
        )
    folders = [("-Android", android_dir), ("-Flutter", flutter_dir)]
    given = [part for name, folder in folders if folder for part in (name, folder)]
    argv = workstation.command(ctx.config, "install", "-Tools", ",".join(tools), *given)
    before = userenv.stored()
    try:
        ctx.run(argv)
    finally:
        userenv.reload(before)
    ctx.ok(QCoreApplication.translate("workstation", "Equipo listo."))


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("prepare_machine", prepare_machine)
