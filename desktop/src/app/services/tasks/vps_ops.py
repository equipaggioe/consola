"""VPS group: ops.

Diagnostics, a loose command, resetting the passkeys of an account and
removing this machine's key. None of them writes the VPS configuration.
"""

from __future__ import annotations

import json

from PySide6.QtCore import QCoreApplication, QLocale

from app.services import canone, journal, ssh, vps
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.registry import registry
from app.services.tasks.vps_setup import access, admin


def _remote(ctx: TaskContext) -> ssh.Remote:
    return ssh.resolve_remote(ctx.config)


# --- diagnostics ---

# What a healthy server answers (fastapi.md of canone, «Salud»).
HEALTHY = "204"
HEALTH_TOKEN = "HEALTH_TOKEN"
# How many of the last errors «Health check» shows.
ERRORS = 10


def health_check(ctx: TaskContext) -> dict[str, str]:
    """Show VPS health, recent server errors and `GET /api/health`.

    `access` stops if it cannot get in: the rest already knows there is
    a machine. It fails at the end, not as soon as the API does not
    answer, because the summary and the errors are what has to be read
    to know why.
    """
    entry = access(ctx)
    app = canone.origin(ctx.root)[1]
    service = vps.resolve_service(app)
    summary = vps.health(entry.remote, service)
    for key, value in summary.items():
        label = QCoreApplication.translate("vps", key)
        ctx.info(f"{label}: {value or QCoreApplication.translate('vps_ops', '(sin datos)')}")
    _show_errors(ctx, journal.last_errors(ctx, entry, app, limit=ERRORS))
    if summary["api"] != HEALTHY:
        raise TaskError(
            QCoreApplication.translate("vps_ops", "GET /api/health respondió {0}, no {1}.").format(
                summary["api"] or QCoreApplication.translate("vps_ops", "nada"), HEALTHY
            )
        )
    return summary


def _show_errors(ctx: TaskContext, errors: list[journal.Line]) -> None:
    """Show each error with its own date, or say that there are none."""
    if not errors:
        ctx.ok(
            QCoreApplication.translate(
                "vps_ops", "Sin errores del servidor en los últimos 7 días."
            )
        )
        return
    ctx.info(
        QCoreApplication.translate(
            "vps_ops", "Últimos errores del servidor, de los últimos 7 días:"
        )
    )
    for line in errors:
        when = QLocale().toString(line.when, QLocale.FormatType.ShortFormat)
        ctx.error(f"{when}  {line.text}")


def view_events(ctx: TaskContext) -> dict[str, str]:
    """Show `GET /api/health/events`: events, last backup and disk.

    It only shows them: canone lets whoever asks decide when to alert.
    """
    token = ctx.config.require(HEALTH_TOKEN)
    ctx.guard(token)
    state, body = vps.server_get(_remote(ctx), "/api/health/events", token)
    if state != "200":
        raise TaskError(
            QCoreApplication.translate("vps_ops", "GET /api/health/events respondió {0}.").format(
                state or "nada"
            )
        )
    summary = canone.events_summary(json.loads(body))
    for key, value in summary.items():
        ctx.info(f"{key}: {value}")
    return summary


def run_command(ctx: TaskContext, command: str = "") -> int:
    """Run any command on the VPS, with live output."""
    if not command.strip():
        raise TaskError(
            QCoreApplication.translate("vps_ops", "No hay ningun comando para correr.")
        )
    return ssh.run(ctx, _remote(ctx), command, check=False)


# --- recovery ---


def reset_passkeys(ctx: TaskContext) -> str:
    """Run canone's `reset-passkeys` on the VPS and show its code.

    The last resort of an account that lost its passkeys («Recuperación»
    of canone's autenticacion.md): the server deletes them and closes
    the sessions, and writes a recovery code for that address, which
    the holder types in «Tengo un código de recuperación» of the panel.
    The address is asked, since each run has its own.
    """
    address = ctx.ask(
        QCoreApplication.translate("vps_ops", "Correo o teléfono de la cuenta")
    ).strip()
    if not address:
        raise TaskError(
            QCoreApplication.translate(
                "vps_ops", "Sin el correo o el teléfono no hay cuenta que restablecer."
            )
        )
    _, app = canone.origin(ctx.root)
    entry = admin(ctx)
    written = entry.capture(vps.command_task(app, "reset-passkeys", address)).strip()
    ctx.ok(written)
    return written


# --- revocation ---


def revoke_ssh_key(ctx: TaskContext, *, remote_side: bool = True, local_side: bool = True) -> None:
    """Remove the key from the VPS and delete the local pair.

    It shows the exact fingerprint it will remove before touching
    anything: revoking the wrong key leaves the server unreachable.
    """
    key_name = ctx.config.require("VPS_KEY_NAME")
    private = ssh.identity_path(key_name)
    if not private.is_file():
        raise TaskError(
            QCoreApplication.translate("vps_ops", "No existe la llave local: {0}").format(private)
        )
    publishes = ssh.public_key(private)

    ctx.warn(
        QCoreApplication.translate("vps_ops", "Se va a revocar: {0}...").format(publishes[:60])
    )
    if remote_side:
        key = ssh.quote(publishes)
        try:
            # The first grep fails if the key is not there; the second,
            # if it is the last one.
            ssh.run(
                ctx,
                _remote(ctx),
                (
                    "auth=~/.ssh/authorized_keys; "
                    f'grep -qxF -- {key} "$auth" && '
                    f'grep -vxF -- {key} "$auth" > "$auth.tmp" && mv "$auth.tmp" "$auth"'
                ),
            )
        except TaskError as exc:
            raise TaskError(
                QCoreApplication.translate(
                    "vps_ops",
                    "No se sacó la llave del VPS: no se pudo entrar, no está en "
                    "authorized_keys o es la última. La llave local sigue ahí.",
                )
            ) from exc
        ctx.ok(QCoreApplication.translate("vps_ops", "Llave sacada del VPS."))

    if local_side:
        from app.services import files

        files.remove(private)
        files.remove(ssh.public_key_path(private))
        ctx.ok(
            QCoreApplication.translate("vps_ops", "Par de llaves local borrado: {0}").format(
                private
            )
        )


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("health_check", health_check)
    registry.bind("view_events", view_events)
    registry.bind("run_command", run_command)
    registry.bind("reset_passkeys", reset_passkeys)
    registry.bind("revoke_ssh", revoke_ssh_key)
