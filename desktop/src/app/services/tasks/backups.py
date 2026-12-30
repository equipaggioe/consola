"""Ask the repo's VPS for its backup, or restore one on it.

With canone's programs: `plantilla/receiver/` here, and `database.py`
on the VPS.
"""

from __future__ import annotations

import tempfile
import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services import backups, canone, ssh
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.registry import registry
from app.services.tasks import vps_setup

# What `ssh` ends with when it did not enter; the program passes it on.
NO_ENTRY = 255
# One at a time: every VPS answers to the port 8001 of this PC, and a
# backup asked for by itself would take half of a restore.
_BUSY = threading.Lock()


def vps_backups(
    ctx: TaskContext,
    action: str = "configure",
    mode: str = backups.OFF,
    folder: str = "",
    snapshot: str = "",
) -> None:
    """Back up the repo's VPS here, restore it, or choose when."""
    if action == "now":
        with _turn(ctx):
            _back_up(ctx)
    elif action == "restore":
        with _turn(ctx):
            _restore(ctx, snapshot)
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
    if mode == backups.CONSOLA:
        ctx.info(
            QCoreApplication.translate(
                "backups",
                "Con Consola abierta, respalda una vez al día cada repo abierto en una pestaña "
                "que ya tenga un respaldo. El primero se hace con «Respaldar ahora».",
            )
        )
    if not ssh.identity_path(backups.KEY_NAME).is_file():
        ctx.info(_authorize())


@contextmanager
def _turn(ctx: TaskContext) -> Generator[None]:
    """Wait for the backup or the restore of another repo to end."""
    if not _BUSY.acquire(blocking=False):
        ctx.info(QCoreApplication.translate("backups", "Espera a que termine otro respaldo."))
        while not _BUSY.acquire(timeout=0.5):
            ctx.raise_if_cancelled()
    try:
        yield
    finally:
        _BUSY.release()


def _back_up(ctx: TaskContext) -> None:
    """Run canone's `backup.ps1`, or `backup.sh` on Linux.

    The program reads the password of restic from a file: it is in a
    temporary folder of this account, which goes when it ends.
    """
    off = backups.off_reason()
    if off:
        raise TaskError(off)
    _, app = canone.origin(ctx.root)
    for name in ("restic", "rest-server"):
        backups.tool(name)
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


def _restore(ctx: TaskContext, snapshot: str) -> None:
    """Replace what the VPS has with a backup, the newest if not told.

    restic takes it out here, as a tar that goes to a folder of the
    account that administers, where only it enters; `database.py`
    restores it, and says why if the VPS keeps what it had. Neither tar
    stays.
    """
    _, app = canone.origin(ctx.root)
    ctx.guard(ctx.config.require(backups.PASSWORD_KEY))
    kept = backups.snapshots(ctx.config, app)
    chosen = snapshot or next(iter(kept), "")
    if chosen not in kept:
        raise TaskError(
            QCoreApplication.translate("backups", "No hay ese respaldo de {0} en {1}.").format(
                app, backups.saved_folder()
            )
        )
    entry = vps_setup.admin(ctx)
    if not ssh.succeeds(entry.remote, canone.restores(app)):
        raise TaskError(
            QCoreApplication.translate(
                "backups",
                "{0} todavía no sabe restaurar: corre «Configurar VPS» con «Instalar "
                "infraestructura».",
            ).format(entry.remote.host)
        )
    with tempfile.TemporaryDirectory(prefix="consola-") as secret:
        archive = Path(secret) / "backup.tar"
        argv, env = backups.restic(
            ctx.config, app, "dump", "--archive", "tar", "--target", str(archive), chosen, "/"
        )
        ctx.run(argv, env=env)
        # Not /tmp: it can be memory, and the backup may not fit.
        folder = ssh.capture(entry.remote, 'mktemp -d -p "$HOME" consola-XXXXXXXX')
        try:
            there = ssh.upload(ctx, entry.remote, archive, f"{folder}/{archive.name}")
            entry.run(ctx, canone.restore_command(app, there))
        finally:
            if not ssh.succeeds(entry.remote, f"rm -rf {ssh.quote(folder)}"):
                ctx.warn(
                    QCoreApplication.translate(
                        "backups", "No se pudo borrar {0} de {1}: tiene el respaldo sin cifrar."
                    ).format(folder, entry.remote.host)
                )
    done = QCoreApplication.translate("backups", "{0} tiene el respaldo de {1} del {2}.").format(
        entry.remote.host, app, f"{kept[chosen].astimezone():%Y-%m-%d %H:%M}"
    )
    ctx.ok(done)
    ctx.note(done)


def _authorize() -> str:
    return QCoreApplication.translate(
        "backups",
        "Con los respaldos encendidos, «Configurar VPS» con «Instalar infraestructura» autoriza "
        "a este equipo en el VPS de este repo.",
    )


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("vps_backups", vps_backups)
