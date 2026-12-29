"""Ask the repo's VPS for its backup, with canone's receiver program."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services import backups, canone, ssh
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.registry import registry

# What `ssh` ends with when it did not enter; the program passes it on.
NO_ENTRY = 255


def vps_backups(
    ctx: TaskContext, action: str = "configure", mode: str = backups.OFF, folder: str = ""
) -> None:
    """Back up the repo's VPS here, or choose when it can be done."""
    if action == "now":
        _back_up(ctx)
    else:
        _configure(ctx, mode, folder)


def _configure(ctx: TaskContext, mode: str, written: str) -> None:
    """Keep the mode and the folder; empty, the one there is stays."""
    if written:
        backups.save_folder(backups.ready_folder(written))
    if mode == backups.OFF:
        backups.save_mode(mode)
        ctx.ok(QCoreApplication.translate("backups", "Respaldos apagados. Los que hay quedan."))
        return
    folder = backups.ready_folder()
    backups.save_mode(mode)
    ctx.ok(QCoreApplication.translate("backups", "Respaldos encendidos, en {0}.").format(folder))
    if not ssh.identity_path(backups.KEY_NAME).is_file():
        ctx.info(_authorize())


def _back_up(ctx: TaskContext) -> None:
    """Run canone's `backup.ps1`, or `backup.sh` on Linux.

    The program reads the password of restic from a file: it is in a
    temporary folder of this account, which goes when it ends.
    """
    off = backups.off_reason()
    if off:
        raise TaskError(off)
    _, app = canone.origin(ctx.root)
    for tool in ("restic", "rest-server"):
        if shutil.which(tool) is None:
            raise TaskError(
                QCoreApplication.translate(
                    "backups", "Falta {0}: lo instala «Preparar este equipo»."
                ).format(tool)
            )
    key = ssh.identity_path(backups.KEY_NAME)
    if not key.is_file():
        raise TaskError(_authorize())
    password = ctx.config.require(backups.PASSWORD_KEY)
    ctx.guard(password)
    folder = backups.ready_folder()
    remote = ssh.Remote(
        ctx.config.require("VPS_IP"), f"{app}-receiver", key, ssh.ssh_port(ctx.config)
    )
    with tempfile.TemporaryDirectory(prefix="consola-") as secret:
        file = Path(secret) / "password"
        file.write_text(password, encoding="utf-8", newline="")
        code = ctx.run(backups.command(ctx.config, app, remote, folder, file), check=False)
    if code == NO_ENTRY:
        raise TaskError(
            QCoreApplication.translate("backups", "{0} no entró. {1}").format(
                remote.target, _authorize()
            )
        )
    if code != 0:
        raise TaskError(
            QCoreApplication.translate(
                "backups", "El respaldo falló, con código {0}: el motivo está arriba."
            ).format(code)
        )
    ctx.ok(
        QCoreApplication.translate("backups", "Respaldo de {0} guardado en {1}.").format(
            app, folder / app
        )
    )


def _authorize() -> str:
    return QCoreApplication.translate(
        "backups",
        "Con los respaldos encendidos, «Configurar VPS» con «Instalar infraestructura» autoriza "
        "a este equipo en el VPS de este repo.",
    )


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("vps_backups", vps_backups)
