"""Prepare this machine with canone's `setup.ps1` or `setup.sh`."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication

from app.services import userenv, workstation
from app.services.context import TaskContext
from app.services.elevation import as_root
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.registry import registry


def prepare_machine(
    ctx: TaskContext, tools: list[str] | None = None, android_dir: str = "", flutter_dir: str = ""
) -> None:
    """Install the chosen tools, in the versions of canone.

    `setup.ps1` skips what is already right, asks Windows once for the
    administrator and stops at the first one that fails. What it
    installed before stays, so the environment is reread either way.
    """
    if HOST.system != "Windows":
        _prepare_nixos(ctx, tools or [], android_dir, flutter_dir)
        return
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


def _prepare_nixos(ctx: TaskContext, tools: list[str], android_dir: str, flutter_dir: str) -> None:
    """Add the chosen tools to those this NixOS has, as root.

    With none, it applies what changed in canone and in the folder of
    the configuration. `setup.sh` remembers the folders: only another
    than the one of this session is given.
    """
    folders = [
        ("--android", android_dir, workstation.android_default()),
        ("--flutter", flutter_dir, workstation.flutter_default()),
    ]
    given = [
        part
        for name, folder, now in folders
        if folder and folder != now
        for part in (name, folder)
    ]
    as_root(ctx, workstation.command(ctx.config, "install", "--tools", ",".join(tools), *given))
    ctx.ok(
        QCoreApplication.translate(
            "workstation",
            "Equipo listo. Una variable que cambió, como JAVA_HOME, llega al cerrar la "
            "sesión del equipo y volver a entrar.",
        )
    )


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("prepare_machine", prepare_machine)
