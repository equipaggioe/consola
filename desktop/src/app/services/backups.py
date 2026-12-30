"""The backups of the VPSs that this machine keeps, as their receiver.

`plantilla/receiver/` of canone («Respaldos» of its `despliegue.md`)
asks a server for its backup, keeps it and prunes it. Consola says
where, with which key and when: a folder and a mode for every repo,
saved in QSettings. The mode starts off.

A repository of restic is a folder per app, with a file for each backup
in its `snapshots/`: what there is, and since when, is read from it.
"""

from __future__ import annotations

import json
import shutil
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSettings

from app.services import process
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.language import QT_TRANSLATE_NOOP
from app.services.ssh import Remote

OFF = "off"
MANUAL = "manual"
CONSOLA = "consola"
# In the panel's order: first the default.
MODE_LABELS = {
    OFF: QT_TRANSLATE_NOOP("catalog", "Apagado"),
    MANUAL: QT_TRANSLATE_NOOP("catalog", "Manual"),
    CONSOLA: QT_TRANSLATE_NOOP("catalog", "Solo con Consola abierta"),
}
# How old the last backup of a repo is when `consola` asks for another.
EVERY = 24 * 60 * 60
# Only for the backups: `<app>-receiver` takes it on every VPS, and
# whoever has it can only ask for a backup.
KEY_NAME = "consola_backups"
PASSWORD_KEY = "RESTIC_PASSWORD"
_MODE = "machine/backups/mode"
_FOLDER = "machine/backups/folder"


def mode() -> str:
    """Return the mode chosen, `off` if none."""
    value = str(QSettings().value(_MODE, "") or "")
    return value if value in MODE_LABELS else OFF


def save_mode(chosen: str) -> None:
    """Keep the mode chosen."""
    if chosen not in MODE_LABELS:
        raise TaskError(
            QCoreApplication.translate("backups", "No existe el modo {0!r}.").format(chosen)
        )
    QSettings().setValue(_MODE, chosen)


def off_reason() -> str:
    """Return why no backup can be asked for, or empty."""
    if mode() != OFF:
        return ""
    return QCoreApplication.translate(
        "backups", "Los respaldos están apagados: se encienden en «Configurar»."
    )


def saved_folder() -> str:
    """Return the folder chosen, or empty."""
    return str(QSettings().value(_FOLDER, "") or "")


def ready_folder(written: str = "") -> Path:
    """Return the folder of the backups, created if missing.

    It has a repository of restic per app. `written` is a new one,
    which is kept (`save_folder`) by who configures; empty, the chosen.
    """
    text = written.strip() or saved_folder()
    if not text:
        raise TaskError(
            QCoreApplication.translate("backups", "Falta la carpeta de los respaldos.")
        )
    folder = Path(text).expanduser()
    if not folder.is_absolute():
        raise TaskError(
            QCoreApplication.translate(
                "backups", "La carpeta de los respaldos tiene que ser una ruta completa: {0}"
            ).format(folder)
        )
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise TaskError(
            QCoreApplication.translate("backups", "No se puede crear {0}: {1}").format(folder, exc)
        ) from exc
    return folder


def save_folder(folder: Path) -> None:
    """Keep the folder chosen."""
    QSettings().setValue(_FOLDER, str(folder))


def last(app: str) -> float:
    """Return when the last backup of the app was kept, 0 if none."""
    folder = saved_folder()
    if not folder:
        return 0.0
    kept = (Path(folder) / app / "snapshots").glob("*")
    return max((path.stat().st_mtime for path in kept), default=0.0)


def due(app: str) -> bool:
    """Return whether `consola` has to ask for the app's backup now.

    An app without one waits for its first, which is asked for by hand:
    that is what proves that its VPS lets this machine in.
    """
    before = last(app)
    return mode() == CONSOLA and 0 < before <= time.time() - EVERY


def tool(name: str) -> str:
    """Return the path of a tool of the backups, or stop without it."""
    found = shutil.which(name)
    if found is None:
        raise TaskError(
            QCoreApplication.translate(
                "backups", "Falta {0}: lo instala «Preparar este equipo»."
            ).format(name)
        )
    return found


def restic(config: Config, app: str, *arguments: str) -> tuple[list[str], dict[str, str]]:
    """Return the argv and the environment that read the app's backups.

    The password goes in the environment, which no log has.
    """
    # Not `ready_folder`: reading creates nothing.
    repository = str(Path(saved_folder()) / app)
    argv = [tool("restic"), "--repo", repository, "--no-cache", "--no-lock", *arguments]
    return argv, {"RESTIC_PASSWORD": config.require(PASSWORD_KEY)}


def snapshots(config: Config, app: str) -> dict[str, datetime]:
    """Return the app's backups, each with its time, newest first."""
    if not last(app):
        return {}
    argv, env = restic(config, app, "snapshots", "--json")
    listed = json.loads(process.capture(argv, env=env, timeout=60.0))
    times = {entry["id"]: datetime.fromisoformat(entry["time"]) for entry in listed}
    return dict(sorted(times.items(), key=lambda item: item[1], reverse=True))


def command(
    config: Config, app: str, remote: Remote, repositories: Path, password_file: Path
) -> list[str]:
    """Return the argv of canone's program that asks for the backup.

    `remote` has the key of the receiver; its account is the program's.
    """
    windows = HOST.system == "Windows"
    receiver = Path(config.require("CANONE_DIR")) / "plantilla" / "receiver"
    program = receiver / ("backup.ps1" if windows else "backup.sh")
    if not program.is_file():
        raise TaskError(
            QCoreApplication.translate(
                "backups",
                "No hay {0}: «Carpeta de canone» tiene que ser la carpeta de canone.",
            ).format(program)
        )
    values = [app, remote.host, repositories, password_file, remote.identity, remote.port]
    if not windows:
        return ["sh", str(program), *map(str, values)]
    options = ["-Product", "-Server", "-Repos", "-PasswordFile", "-Key", "-Port"]
    given = [str(part) for pair in zip(options, values, strict=True) for part in pair]
    shell = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(program)]
    return [*shell, *given]
