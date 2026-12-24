"""VPS group: server.

The two buttons that operate the services already on the VPS: send them
a systemd action and read their journal. They write nothing on the
machine. Both need root: `sudo` asks for the account's password
(`vps_setup.Access`).
"""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication

from app.services import canone, vps
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.journal import JournalFeed, Query
from app.services.registry import registry
from app.services.tasks.vps_setup import access


def systemd_action(
    ctx: TaskContext, action: str = "status", service: str = vps.MAIN_SERVICE
) -> int:
    """Run a systemd action on one of the VPS services.

    `service` does not split the button: start, stop, restart and status
    are the same values for each unit, and only its name changes. A
    «Restart coturn» button next to this one would be the same function
    with another constant (ADR-0023).
    """
    if service == vps.RECEIVER_SERVICE and action in vps.STARTING_ACTIONS:
        raise TaskError(
            QCoreApplication.translate(
                "vps_server", "El respaldo lo pide la receptora: no se arranca desde aquí."
            )
        )
    entry = access(ctx)
    unit = vps.resolve_service(canone.origin(ctx.root)[1], service)
    if vps.service_state(entry.remote, unit) == "missing" and action not in ("daemon-reload",):
        raise TaskError(
            QCoreApplication.translate(
                "vps_server", "El servicio {0} no existe todavia en el VPS."
            ).format(unit)
        )
    return entry.run(
        ctx,
        vps.systemctl_command(action, unit),
        check=action not in ("status", "is-active", "is-enabled"),
    )


def view_logs(ctx: TaskContext, service: str = vps.MAIN_SERVICE, follow: bool = True) -> None:
    """Read the journal for the section «Registro» until it is stopped.

    A live task, like the explorer's: `service` and `follow` are how it
    starts, and from then on the section asks (`JournalFeed`). It is a
    sibling capability of `systemd_action`, not a value of it: filters
    make no sense for start or stop (ADR-0023).
    """
    entry = access(ctx)
    app = canone.origin(ctx.root)[1]
    # With its input closed, `sudo` says that the password is wrong; the
    # reader keeps it open, and `sudo` would wait for another one.
    entry.capture("true")
    services = vps.journal_services(vps.installed_services(entry.remote, app))
    feed = JournalFeed(Query(service), services, follow=follow)
    ctx.attach(feed)
    feed.run(ctx, entry, app)


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("systemd_action", systemd_action)
    registry.bind("view_logs", view_logs)
