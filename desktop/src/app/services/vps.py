"""Deployment paths, systemd, journal and server health on the VPS."""

from __future__ import annotations

import re
from collections.abc import Iterable

from PySide6.QtCore import QCoreApplication

from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.language import QT_TRANSLATE_NOOP
from app.services.settings import names
from app.services.ssh import Remote, capture, quote, reachable, succeeds

SUDO = "sudo -n"


# --- deployment paths ---


def repo_name(config: Config) -> str:
    """Return the repo's name as it stays on the VPS.

    It derives from GIT_REPO_URL, the only source that matches what `git
    clone` creates on the other side; the local folder's name may
    differ, so it is not used as a silent default.
    """
    url = config.get("GIT_REPO_URL")
    if url:
        return url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
    if config.repo_name:
        return config.repo_name
    raise TaskError(
        QCoreApplication.translate(
            "vps", "No se puede deducir el nombre del repo: falta {0}."
        ).format(names(["GIT_REPO_URL"]))
    )


def deploy_root(config: Config) -> str:
    """Return `<VPS_DEPLOY_DIR>/<repo>`, its folder on the VPS."""
    base = config.require("VPS_DEPLOY_DIR").rstrip("/")
    return f"{base}/{repo_name(config)}"


def remote_path(config: Config, *parts: str) -> str:
    """Return a remote path with the local repo's hierarchy."""
    tail = "/".join(p.strip("/").replace("\\", "/") for p in parts if p)
    root = deploy_root(config)
    return f"{root}/{tail}" if tail else root


# --- systemd ---
#
# canone's `install.py` installs a VPS's units: the repo declares none,
# and they go by their `<app>` (ADR-0068). A package's units have fixed
# names. Each piece in Java runs in its instance of `<app>-java@`, named
# after its folder, and the VPS says which ones it has. Restarting them
# or reading their journal asks for no new buttons: it asks that the
# existing ones know where to point.

MAIN_SERVICE = "server"
_APP_UNITS = {
    MAIN_SERVICE: "{app}",
    "valkey": "valkey-server@{app}",
    "sweep": "{app}-sweep",
    "purge": "{app}-purge",
    "dump": "{app}-dump",
    "backup": "{app}-backup",
}
PACKAGE_SERVICES = ("caddy", "coturn")
# What only the journal offers: every unit of the machine, and
# PostgreSQL, whose cluster runs in an instance of `postgresql@`.
EVERY_SERVICE = "all"
DATABASE_SERVICE = "postgresql"
# The receiver asks for the backup through `backup-request`, which
# checks its tunnel first. Started from here, restic would retry for
# hours without it (ADR-0073).
RECEIVER_SERVICE = "backup"
STARTING_ACTIONS = ("start", "restart")
SERVICE_LABELS = {
    MAIN_SERVICE: QT_TRANSLATE_NOOP("vps", "Servidor"),
    "valkey": "Valkey",
    "sweep": QT_TRANSLATE_NOOP("vps", "Barrido"),
    "purge": QT_TRANSLATE_NOOP("vps", "Purga"),
    "dump": QT_TRANSLATE_NOOP("vps", "Volcado"),
    "backup": QT_TRANSLATE_NOOP("vps", "Respaldo"),
    "caddy": "Caddy",
    "coturn": "Coturn",
    EVERY_SERVICE: QT_TRANSLATE_NOOP("vps", "Todos"),
    DATABASE_SERVICE: "PostgreSQL",
}
# The axis value of a piece in Java is `java:<piece>`, and the piece is
# named as canone's `scripts/java.py` asks.
JAVA = "java:"
_PIECE = re.compile(r"[a-z][a-z0-9-]*")
# The axis value of a task with its own timer is `task:<task>`, and its
# unit is its instance of `<app>-task@` (ADR-0151 of canone), named as
# `install.py --task` asks.
TASK = "task:"
_TASK = re.compile(r"[a-z][a-z0-9_]{0,30}")
# The axis value of a task that drives Chromium is `browser:<task>`, and
# its unit is its instance of `<app>-browser@` (ADR-0172 of canone).
BROWSER = "browser:"
# Each kind of task, by its axis prefix: its unit and its label.
_TASK_UNITS = {
    TASK: ("task", QT_TRANSLATE_NOOP("vps", "Tarea")),
    BROWSER: ("browser", QT_TRANSLATE_NOOP("vps", "Tarea con navegador")),
}
# The axis value of a worker is `worker:<task>`, and its unit is its
# instance of `<app>-worker@` (ADR-0251 of canone). It has no timer:
# the VPS lists it like a piece in Java.
WORKER = "worker:"
_WORKER_LABEL = QT_TRANSLATE_NOOP("vps", "Worker")


def _fixed_units(app: str) -> dict[str, str]:
    """Return the values with a fixed unit name, and their units."""
    found = {value: unit.format(app=app) for value, unit in _APP_UNITS.items()}
    return found | {service: service for service in PACKAGE_SERVICES}


def service_labels(values: Iterable[str]) -> dict[str, str]:
    """Return what the axis shows for each value."""
    pieces = {v: f"Java: {v.removeprefix(JAVA)}" for v in values if v.startswith(JAVA)}
    tasks = {
        v: f"{QCoreApplication.translate('vps', label)}: {v.removeprefix(prefix)}"
        for v in values
        for prefix, (_, label) in _TASK_UNITS.items()
        if v.startswith(prefix)
    }
    workers = {
        v: f"{QCoreApplication.translate('vps', _WORKER_LABEL)}: {v.removeprefix(WORKER)}"
        for v in values
        if v.startswith(WORKER)
    }
    fixed = {v: QCoreApplication.translate("vps", label) for v, label in SERVICE_LABELS.items()}
    return {**fixed, **pieces, **tasks, **workers}


def resolve_service(app: str, which: str = MAIN_SERVICE) -> str:
    """Return the unit name behind a `service` axis value."""
    piece = which.removeprefix(JAVA)
    if which.startswith(JAVA) and _PIECE.fullmatch(piece):
        return f"{app}-java@{piece}"
    for prefix, (unit, _) in _TASK_UNITS.items():
        task = which.removeprefix(prefix)
        if which.startswith(prefix) and _TASK.fullmatch(task):
            return f"{app}-{unit}@{task}"
    task = which.removeprefix(WORKER)
    if which.startswith(WORKER) and _TASK.fullmatch(task):
        return f"{app}-worker@{task}"
    found = _fixed_units(app)
    if which not in found:
        raise TaskError(
            QCoreApplication.translate("vps", "Servicio desconocido: {0}").format(which)
        )
    return found[which]


def installed_services(remote: Remote, app: str) -> list[str]:
    """Which services of the axis exist on THIS VPS, in a single query.

    Offering them all would offer to restart a coturn that is not
    installed. Asking is one SSH round trip, so all are asked together
    and `services/catalog.py` caches the answer. It raises if it cannot
    ask: offering them all then would hide that the VPS does not answer
    (ADR-0076).

    The pieces in Java, the tasks with their own timer and the workers
    are listed and not asked one by one: `systemctl cat` answers for any
    instance once the template is installed, and the VPS is what knows
    which ones `install.py` enabled.
    """
    names = {unit: value for value, unit in _fixed_units(app).items()}
    if not reachable(remote):
        raise TaskError(
            QCoreApplication.translate(
                "vps", "No se entra al VPS como {0}: no se puede preguntar qué servicios tiene."
            ).format(remote.target)
        )
    listing = " ".join(quote(n) for n in names)
    pieces = quote(f"{app}-java@*")
    workers = quote(f"{app}-worker@*.service")
    tasks = " ".join(quote(f"{app}-{unit}@*.timer") for unit, _ in _TASK_UNITS.values())
    # `true`: the exit code of the loop is that of its last unit, and a
    # missing one is fine.
    output = capture(
        remote,
        f'for s in {listing}; do systemctl cat "$s" >/dev/null 2>&1 && echo "$s"; done; '
        f"systemctl list-units --all --no-legend --plain {pieces} {workers} {tasks}"
        " | awk '{print $1}'; true",
    )
    found = [value for line in output.split() if (value := _axis_value(app, line, names))]
    return list(dict.fromkeys(found))


def _axis_value(app: str, line: str, names: dict[str, str]) -> str:
    """Return the axis value of a unit the VPS answered, or `''`."""
    if line in names:
        return names[line]
    piece = line.removeprefix(f"{app}-java@").removesuffix(".service")
    if line.startswith(f"{app}-java@") and _PIECE.fullmatch(piece):
        return f"{JAVA}{piece}"
    for prefix, (unit, _) in _TASK_UNITS.items():
        task = line.removeprefix(f"{app}-{unit}@").removesuffix(".timer")
        if line.startswith(f"{app}-{unit}@") and line.endswith(".timer") and _TASK.fullmatch(task):
            return f"{prefix}{task}"
    task = line.removeprefix(f"{app}-worker@").removesuffix(".service")
    if line.startswith(f"{app}-worker@") and line.endswith(".service") and _TASK.fullmatch(task):
        return f"{WORKER}{task}"
    return ""


def unit_installed(remote: Remote, service: str) -> bool:
    """Return whether systemd knows the unit, wherever its file is.

    Those of an apt package, such as coturn and caddy, live in
    /lib/systemd/system: looking only at /etc/systemd/system reported
    them `missing` while installed and running.
    """
    return succeeds(remote, f"systemctl cat {quote(service)}")


def service_state(remote: Remote, service: str) -> str:
    """Return `missing`, `active`, `inactive` or `failed`.

    The distinction lets a step skip with a notice instead of dying with
    a systemctl error.
    """
    if not unit_installed(remote, service):
        return "missing"
    return (
        capture(remote, f"systemctl is-active {quote(service)}", check=False).strip() or "inactive"
    )


def systemctl_command(action: str, service: str) -> str:
    """Return a systemd action on a VPS service, without `sudo`."""
    if action not in ALL_ACTIONS:
        raise TaskError(
            QCoreApplication.translate("vps", "Accion de systemd desconocida: {0}").format(action)
        )
    if action == "daemon-reload":
        return "systemctl daemon-reload"
    return f"systemctl {action} {quote(service)}"


BUTTON_ACTIONS = ("start", "stop", "restart", "status")
MENU_ACTIONS = ("enable", "disable", "reload", "is-active", "is-enabled", "daemon-reload")
ALL_ACTIONS = BUTTON_ACTIONS + MENU_ACTIONS


def journal_command(
    service: str,
    *,
    lines: int,
    priority: str,
) -> str:
    """Return the `journalctl` of the last lines, without `sudo`.

    «Ver logs del servicio» reads with `services/journal.py`.
    """
    return f"journalctl -u {quote(service)} -n {lines} -p {quote(priority)} --no-pager"


def journal_services(installed: Iterable[str]) -> list[str]:
    """Return what the journal offers, given the units installed.

    `install.py` always installs PostgreSQL.
    """
    return [EVERY_SERVICE, *installed, DATABASE_SERVICE]


def journal_args(app: str, service: str) -> list[str]:
    """Return the arguments that choose a service in `journalctl`."""
    if service == EVERY_SERVICE:
        return []
    if service == DATABASE_SERVICE:
        return ["-u", "postgresql@*"]
    return ["-u", resolve_service(app, service)]


# --- the VPS's postgres ---


def postgres_port(remote: Remote) -> int:
    """Return Postgres's real port on the VPS, asking the server."""
    raw = capture(remote, f'{SUDO} -u postgres psql -tAc "SHOW port;"').strip()
    if not raw.isdigit():
        raise TaskError(
            QCoreApplication.translate(
                "vps", "Respuesta inesperada al pedir el puerto de Postgres: {0!r}"
            ).format(raw)
        )
    return int(raw)


# A GET to the server over loopback, where it always listens (ADR-0077
# of canone). It is in Python because that is all `install.py` ensures:
# curl is not among the machine's packages. The token enters by stdin so
# it does not stay in `ps`.
_SERVER_GET = (
    "import http.client, sys; "
    "c = http.client.HTTPConnection('127.0.0.1', 8000, timeout=10); "
    "token = sys.stdin.readline().strip(); "
    "c.request('GET', sys.argv[1], headers={'Authorization': 'Bearer ' + token}); "
    "r = c.getresponse(); print(r.status); print(r.read().decode())"
)


def server_get(remote: Remote, path: str, token: str = "") -> tuple[str, str]:
    """Return the server's status and body for `GET <path>`.

    Without an answer, the status stays empty.
    """
    output = capture(
        remote,
        f"python3 -c {quote(_SERVER_GET)} {quote(path)}",
        check=False,
        stdin_text=f"{token}\n",
    )
    state, _, body = output.partition("\n")
    return state, body


def health(remote: Remote, service: str) -> dict[str, str]:
    """Return a one-glance summary: service, API, disk and memory."""
    return {
        # The keys are also the labels: whoever shows them translates
        # them.
        QT_TRANSLATE_NOOP("vps", "acceso"): f"ok ({remote.target})",
        "service": service_state(remote, service),
        "api": server_get(remote, "/api/health")[0],
        "uptime": capture(remote, "uptime -p", check=False),
        QT_TRANSLATE_NOOP("vps", "carga"): capture(
            remote, "uptime | sed 's/.*load average: //'", check=False
        ),
        QT_TRANSLATE_NOOP("vps", "disco"): capture(
            remote, "df -h / | awk 'NR==2 {print $5\" usado de \"$2}'", check=False
        ),
        QT_TRANSLATE_NOOP("vps", "memoria"): capture(
            remote, "free -h | awk 'NR==2 {print $3\" / \"$2}'", check=False
        ),
    }


def command_task(app: str, task: str, argument: str) -> str:
    """Return a task of `COMMANDS` with its argument, without `sudo`.

    The line of «Procesos» of canone's despliegue.md: the server's
    account and credentials, and its output back to whoever runs it.
    """
    server = f"/srv/{app}/current/server"
    return (
        "systemd-run --pipe --wait --quiet --collect "
        f"-p User={app} -p Group={app} -p WorkingDirectory={server} "
        f"-p LoadCredentialEncrypted=app:/etc/credstore.encrypted/{app} "
        f"{server}/.venv/bin/python -m app.tasks {quote(task)} {quote(argument)}"
    )
