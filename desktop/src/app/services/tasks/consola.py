"""Configuración group: what Consola keeps on this machine.

Everything that is of no repo lives in one INI file of QSettings
(`main.py`): the machine keys, the machine buttons' parameters, the
repos on the bar, the favorites and the preferences. Formatting the
machine loses it. Exporting copies that file; importing puts a copy's
keys in its place.

The conventions of canone that were read are in a file of their own
(`services/readings.py`), and go inside the copy: nothing else can bring
them back.

The repos' own data does not go: it lives in each repo
(`.consola/params.json` and `config.env`), and travels with it.
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QSettings

from app.services import readings
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.registry import registry

# What `import_settings` asks to type to replace everything.
_CONFIRM = "IMPORTAR"
# The keys of the copy, and only of it, that carry the marks.
_READINGS = {
    readings.SEEN: "conventions/read",
    readings.DOUBTFUL: "conventions/doubtful",
    readings.DISCUSS: "conventions/discuss",
}


def export_settings(ctx: TaskContext, folder: str = "") -> Path:
    """Copy Consola's INI file to `folder`, with today's date.

    `sync` first: what the app changed and QSettings has not written yet
    goes too.
    """
    destination = _full(folder, QCoreApplication.translate("catalog", "Carpeta destino"))
    settings = QSettings()
    settings.sync()
    source = Path(settings.fileName())
    if not source.is_file():
        raise TaskError(
            QCoreApplication.translate(
                "consola", "Todavía no hay configuración guardada en {0}."
            ).format(source)
        )
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / f"consola-{datetime.now().astimezone():%Y-%m-%d}.ini"
    shutil.copyfile(source, target)
    copy = QSettings(str(target), QSettings.Format.IniFormat)
    for kind, key in _READINGS.items():
        marks = readings.path(kind)
        if marks.is_file():
            copy.setValue(key, marks.read_text(encoding="utf-8"))
    copy.sync()
    ctx.ok(QCoreApplication.translate("consola", "Configuración exportada a {0}.").format(target))
    return target


def import_settings(ctx: TaskContext, file: str = "") -> int:
    """Replace Consola's configuration with that of an exported file.

    Key by key through QSettings, not by copying the file over: the app
    has it open. What is open now does not change until Consola starts
    again, and it is said. Typing IMPORTAR confirms, because what is
    there now is lost.
    """
    source = _full(file, QCoreApplication.translate("catalog", "Archivo"))
    if not source.is_file():
        raise TaskError(QCoreApplication.translate("consola", "No existe {0}.").format(source))
    imported = QSettings(str(source), QSettings.Format.IniFormat)
    keys = imported.allKeys()
    if not keys:
        raise TaskError(
            QCoreApplication.translate("consola", "{0} no tiene configuración de Consola.").format(
                source
            )
        )
    if not ctx.confirm(
        QCoreApplication.translate(
            "consola",
            "Escribe {0} para reemplazar la configuración de este equipo por la de {1}.",
        ).format(_CONFIRM, source.name),
        danger=True,
        expect=_CONFIRM,
    ):
        ctx.warn(QCoreApplication.translate("consola", "Cancelado: no se importó nada."))
        return 0
    # A copy without marks leaves those of this machine.
    for kind, key in _READINGS.items():
        if key in keys:
            keys.remove(key)
            readings.save(readings.decode(str(imported.value(key)), source.name), kind)
    settings = QSettings()
    settings.clear()
    for key in keys:
        settings.setValue(key, imported.value(key))
    settings.sync()
    ctx.ok(
        QCoreApplication.translate(
            "consola", "Se importaron {0} claves. Cierra y abre Consola para verlas."
        ).format(len(keys))
    )
    return len(keys)


def _full(value: str, setting: str) -> Path:
    """Return the path, which has to be a full one."""
    path = Path(value.strip())
    if not value.strip() or not path.is_absolute():
        raise TaskError(
            QCoreApplication.translate(
                "consola", "«{0}» tiene que ser una ruta completa: {1}"
            ).format(setting, value)
        )
    return path


def bind_all() -> None:
    """Bind the group's functions."""
    registry.bind("export_settings", export_settings)
    registry.bind("import_settings", import_settings)
