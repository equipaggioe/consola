"""Equipo group: this machine's tools, and its page files.

The tools, with canone's `setup.ps1` or `setup.sh`.
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication

from app.services import memory, page_file, userenv, workstation
from app.services.context import TaskContext
from app.services.elevation import as_admin, as_root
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


def set_page_file(
    ctx: TaskContext,
    action: str,
    drives: list[str] | None = None,
    sizes: dict[str, str] | None = None,
) -> None:
    """Put page files on other drives, or leave it all to Windows.

    As administrator, and Windows uses it from its next start. What was
    written is read again: PowerShell ends well though it could not.
    """
    wanted = page_file.AUTOMATIC
    if action == "add":
        wanted = _others(ctx, drives or [], sizes or {})
    if page_file.stored() == wanted:
        ctx.ok(QCoreApplication.translate("workstation", "La paginación ya está así."))
        return
    shell = ["powershell", "-NoProfile", "-NonInteractive", "-Command", "-"]
    code = as_admin(ctx, shell, text=page_file.script(wanted))
    if code != 0 or page_file.stored() != wanted:
        raise TaskError(
            QCoreApplication.translate("workstation", "Windows no cambió la paginación.")
        )
    ctx.ok(
        QCoreApplication.translate(
            "workstation", "Paginación guardada: Windows la usa después de reiniciar el equipo."
        )
    )


def _others(ctx: TaskContext, drives: list[str], sizes: dict[str, str]) -> list[str]:
    """Return the page files with one on each drive, if they fit."""
    if not drives:
        raise TaskError(QCoreApplication.translate("workstation", "No se eligió ningún disco."))
    rooms = page_file.drives()
    chosen: dict[str, tuple[int, int]] = {}
    for drive in drives:
        if drive not in rooms:
            raise TaskError(
                QCoreApplication.translate(
                    "workstation", "«{0}» no es otro disco fijo de este equipo."
                ).format(drive)
            )
        try:
            initial, maximum = (
                page_file.size_of(sizes.get(f"{drive}{part}", ""))
                for part in (page_file.INITIAL, page_file.MAXIMUM)
            )
        except ValueError as exc:
            raise TaskError(f"{drive} {exc}") from exc
        if initial > maximum:
            raise TaskError(
                QCoreApplication.translate(
                    "workstation", "En {0} el tamaño inicial, {1} GB, pasa del máximo, {2} GB."
                ).format(drive, memory.gb(initial), memory.gb(maximum))
            )
        room = int(rooms[drive] * 2**30)
        if maximum > room:
            raise TaskError(
                QCoreApplication.translate(
                    "workstation", "En {0} no caben {1} GB: hay {2} disponibles."
                ).format(drive, memory.gb(maximum), memory.gb(room))
            )
        ctx.info(
            QCoreApplication.translate(
                "workstation", "{0} de {1} a {2} GB. En el máximo, quedan {3} GB libres."
            ).format(drive, memory.gb(initial), memory.gb(maximum), memory.gb(room - maximum))
        )
        chosen[drive] = (initial, maximum)
    return page_file.with_others(chosen)


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("prepare_machine", prepare_machine)
    if HOST.system == "Windows":
        registry.bind("set_page_file", set_page_file)
