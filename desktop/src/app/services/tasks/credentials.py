"""«Credenciales de desarrollo»: when a canone repo has its folder.

The folder and who uses it are in `services/dev_credentials.py`.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services import dev_credentials, vault
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.registry import registry


def manage_credentials(
    ctx: TaskContext, action: str = "create", mode: str = dev_credentials.CONSOLA
) -> None:
    """Make the repo's folder, delete it, or choose when it exists."""
    if action == "configure":
        _configure(ctx, mode)
        return
    server = _server(ctx)
    folder = server / dev_credentials.CREDENTIALS
    if action == "create":
        dev_credentials.create(server, ctx.config)
        ctx.ok(
            QCoreApplication.translate("credentials", "Credenciales escritas en {0}.").format(
                folder
            )
        )
    elif not dev_credentials.exists(server):
        ctx.info(QCoreApplication.translate("credentials", "No está {0}.").format(folder))
    elif dev_credentials.drop(server):
        ctx.ok(
            QCoreApplication.translate("credentials", "Credenciales borradas de {0}.").format(
                folder
            )
        )
    else:
        ctx.warn(
            QCoreApplication.translate(
                "credentials", "Una tarea usa {0}: se borra cuando termine la última."
            ).format(folder)
        )


def _server(ctx: TaskContext) -> Path:
    server = dev_credentials.server_of(ctx.root, ctx.config)
    if server is None:
        raise TaskError(
            QCoreApplication.translate(
                "credentials", "El servidor de este repo no lee sus credenciales de una carpeta."
            )
        )
    return server


def _configure(ctx: TaskContext, mode: str) -> None:
    """Keep the mode; each folder there is stays until its moment."""
    dev_credentials.save_mode(mode)
    if mode == dev_credentials.CONSOLA:
        ctx.ok(
            QCoreApplication.translate(
                "credentials",
                "Cada repo abierto tiene sus credenciales mientras Consola está abierta, desde "
                "la próxima vez que se abra. Al cerrarse, las borra.",
            )
        )
    else:
        ctx.ok(
            QCoreApplication.translate(
                "credentials",
                "Las credenciales de cada repo se crean y se borran con este botón. Cerrar "
                "Consola no las toca.",
            )
        )


def bind_all() -> None:
    """Bind the group's functions."""
    if vault.CONNECTED:
        registry.bind("dev_credentials", manage_credentials)
