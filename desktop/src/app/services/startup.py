"""What the window and the command line set up before anything else."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QSettings

# Registers resources.qrc, which pyside6-rcc compiles: icon.png, the
# images of assets/ and the translations.
import app.rc_resources  # noqa: F401
from app.api import http
from app.services import language
from app.services.catalog import load_catalog
from app.services.tasks import bind_all


def prepare(app: QCoreApplication) -> None:
    """Set the settings, the language, the network and the catalog."""
    app.setApplicationName("Consola")
    app.setOrganizationName("Equipaggio")
    # An INI file in every system, and not the Windows registry: the
    # same format and keys in Windows and Linux. It lands in
    # `%APPDATA%/Equipaggio/Consola.ini` or in
    # `~/.config/Equipaggio/Consola.ini`.
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    # Before any widget or declaration reads its texts.
    language.install(app)
    # The app's one QNetworkAccessManager, in this thread (ADR-0089).
    http.start()
    # The catalog declares each capability's shape; services/tasks gives
    # it a body.
    load_catalog()
    bind_all()
