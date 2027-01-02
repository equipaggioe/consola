"""The catalog: the shape of each button."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication, QDateTime, QLocale

from app.services import (
    android,
    backups,
    canone,
    dev_credentials,
    fields,
    files,
    icons,
    issued,
    own_runners,
    page_file,
    process,
    shots,
    ssh,
    tailor,
    targets,
    toolchain,
    vault,
    vps,
    workstation,
)
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.language import QT_TRANSLATE_NOOP
from app.services.registry import AxisDef, Capability, Facet, Marks, Step, registry

_VPS_KEYS = {"VPS_IP", "VPS_USER", "VPS_KEY_NAME"}

# The three things truly chosen of a system image. The SDK's id brings
# them permuted in one package
# (`system-images;android-36;google_apis;x86_64`), and the catalog
# publishes several hundred: a list with all of them is the same
# question asked three hundred times. Declared this way, the panel draws
# three short lists trimming each other, so changing the version leaves
# only the variants existing for it, and the saved value is still the
# whole package.
_IMAGE_FACETS = (
    Facet("api", QT_TRANSLATE_NOOP("catalog", "Versión"), 1),
    Facet("variant", QT_TRANSLATE_NOOP("catalog", "Variante"), 2),
    Facet("abi", QT_TRANSLATE_NOOP("catalog", "Arquitectura"), 3),
)
# The 'local'/'remote' axis repeats alike on a dozen buttons: one table
# of labels so the panel does not show raw lower-case values.
_SCOPE_LABELS = {
    "local": QT_TRANSLATE_NOOP("catalog", "Local"),
    "remote": QT_TRANSLATE_NOOP("catalog", "Remoto"),
}

# Locally, every button with this axis connects to the database
# (`db.credentials`): user, database and password. On the VPS it enters
# by SSH, and canone's roles have no password.
_DB_KEYS = {"DB_USER", "DB_NAME", "DB_PASSWORD"}
_PG_KEYS = {"PG_SUPERUSER", "PG_PASSWORD"}


def _scope_axis() -> AxisDef:
    return AxisDef(
        "scope",
        ["local", "remote"],
        "scope",
        labels=_SCOPE_LABELS,
        requires_env={
            "local": _DB_KEYS,
            "remote": {"VPS_IP", "VPS_USER", "VPS_KEY_NAME"},
        },
    )


def _box(
    name: str,
    label: str,
    *,
    value: str = "",
    default: bool = False,
    danger: bool = False,
    uses_env: frozenset[str] = frozenset(),
    needs_step: str = "",
) -> AxisDef:
    """Return a boolean: one box whose text says it all (ADR-0099).

    `value` is what the payload carries when it is checked, the axis's
    name if empty; `default` starts it checked. `uses_env` are the keys
    it reads only when checked; `needs_step`, the step it belongs to
    (`AxisDef.needs_step`).
    """
    value = value or name
    return AxisDef(
        name,
        [value],
        "scope",
        truthy=value,
        combine={value},
        default=value if default else "",
        danger={value} if danger else set(),
        labels={value: label},
        uses_env={value: set(uses_env)} if uses_env else {},
        needs_step=needs_step,
    )


# Which systemd unit the action touches. Several services run on the
# same VPS, the repo's, its pieces in Java, coturn and Caddy, and all
# restart, stop and read alike. It is an axis and not a button per
# service for the same reason `action` is an axis and not nine buttons:
# all that changes between them is a name.
#
# Values are not enumerated: they come from asking THIS repo's VPS which
# of canone's units exist (`VPS_SERVICES`). Always offering them all
# offered restarting a coturn that is not installed, finding out only on
# pressing.
def _service_axis(source: str) -> AxisDef:
    return AxisDef(
        "service",
        [],
        "scope",
        label=QT_TRANSLATE_NOOP("catalog", "Servicio"),
        default=vps.MAIN_SERVICE,
        source=source,
    )


# `host` belongs to the uvicorn brought up on THIS machine: listen on
# all interfaces, to try from the phone, or only loopback. Values are
# what uvicorn understands; what reads goes in `labels`, because
# `0.0.0.0` is no phrase.
def _host_axis() -> AxisDef:
    return AxisDef(
        "host",
        ["0.0.0.0", "127.0.0.1"],
        "scope",
        label=QT_TRANSLATE_NOOP("catalog", "Escucha en"),
        labels={
            "0.0.0.0": QT_TRANSLATE_NOOP("catalog", "Toda la red"),
            "127.0.0.1": QT_TRANSLATE_NOOP("catalog", "Solo este equipo"),
        },
    )


def for_project(cap: Capability, root: Path | str | None) -> Capability:
    """Return the capability as seen with this repo open.

    Discovered axes (ADR-0006) cannot be declared in `load_catalog()`:
    the catalog builds once at startup and the repo changes with the
    selector. Here their values fill by looking at the repo, right
    before drawing the panel: a repo with three SPAs gives three values,
    one with one gives one, and a new subproject appears without
    touching the catalog.

    The same holds for steps: those requiring a feature the repo lacks
    (`Step.requires_repo`) do not draw. They do not go amber like those
    waiting for a key: there a datum that can be loaded is missing; here
    the object to act on is, and the checkbox would lead nowhere.

    Steps drop from the COPY the panel looks at, not the catalog: the
    registered capability builds the kwargs (`TabPanel._run` finds it by
    id), and a step the panel did not draw is not checked in the
    payload, so it reaches the function as False. That is right: the
    step stays off.

    It returns the same capability when there is nothing to discover, so
    calling it for all costs nothing.
    """
    if not root:
        return cap
    has_steps = any(s.requires_repo for s in cap.steps)
    if not has_steps and not any(a.is_discovered or a.value_requires for a in cap.axes):
        return cap
    # `Project.path` is a str; discovery works with paths.
    folder = Path(root)
    if not folder.is_dir():
        return cap
    features = repo_features(folder)
    resolved = [
        replace(a, values=targets.names_of(folder, a.discover))
        if a.is_discovered
        else replace(
            a, values=[v for v in a.values if a.value_requires.get(v, "") in {"", *features}]
        )
        if a.value_requires
        else a
        for a in cap.axes
    ]
    chosen_steps = cap.steps_for(repo_features(folder)) if has_steps else cap.steps
    return replace(cap, axes=resolved, steps=chosen_steps)


def repo_features(root: Path | str | None) -> frozenset[str]:
    """Return which features this repo has.

    See `services/targets.py::features`.
    """
    if not root:
        return frozenset()
    folder = Path(root)
    return targets.features(folder) if folder.is_dir() else frozenset()


def applicable_ids(root: Path | str | None) -> set[str]:
    """Return the buttons that make sense in this repo.

    Those that do not, such as «Migrar» in a repo without migrations,
    hide whole instead of staying amber: they lack no configuration but
    something to act on (ADR-0007). With nothing open nothing hides: the
    menus are already fully disabled.
    """
    if not root:
        return {cap.id for cap in registry.get_all()}
    features = repo_features(root)
    return {cap.id for cap in registry.get_all() if cap.applies_to(features)}


# --- catalogs that are queried ---
#
# A `discover` axis fills by looking at the open repo
# (`services/targets.py`). These fill by asking something: the SDK,
# which devices and virtual machines exist; the repo's VPS, which of the
# services Consola administers exist there. They are the same idea as
# ADR-0006 against a source that is not the folder, so they live here,
# next to `for_project`, and not in the catalog of buttons.
#
# The difference between the two families is who is asked, and with it
# how long it takes: the SDK is local, the VPS an SSH round trip. So
# both resolve off the interface thread
# (`services/axes_loader.py::AxesLoader`) and both are cached.

ANDROID_DEVICES = "android_devices"  # device catalog
ANDROID_IMAGES = "android_images"  # catalog of published machines
# machines already installed
ANDROID_IMAGES_INSTALLED = "android_installed"
ANDROID_AVDS = "android_avds"  # AVDs already created
ANDROID_RUNNING = "android_running"  # emulators alive right now
EMULATOR_LOGS = "emulator_logs"  # the emulators' logs, the latest first
EMULATOR_LOG_AVDS = "emulator_log_avds"  # the AVDs those logs are of
VPS_SERVICES = "vps_services"  # systemd services existing on the VPS
# those, all together and PostgreSQL: what has a journal to read
VPS_JOURNALS = "vps_journals"
BACKUP_FILES = "backup_files"  # backups of this repo already saved
RELEASES = "releases"  # the repo's signed releases on GitHub
# the pieces the repo publishes, by its RELEASE_* variables on GitHub
PUBLISHED_PIECES = "published_pieces"
# The executable made to measure (`services/tailor.py`): the tags that
# can be built, the systems, the functions that go or not, those
# written, and the file it is left as
TAILOR_VERSIONS = "tailor_versions"
TAILOR_SYSTEMS = "tailor_systems"
TAILOR_BOXES = "tailor_boxes"
TAILOR_TEXTS = "tailor_texts"
TAILOR_NAME = "tailor_name"
_TAILOR = (TAILOR_VERSIONS, TAILOR_SYSTEMS, TAILOR_BOXES, TAILOR_TEXTS, TAILOR_NAME)
# what the repo's camera says it captures: its apps, themes and
# languages (ADR-0054)
SHOTS_APPS = "shots_apps"
SHOTS_THEMES = "shots_themes"
SHOTS_LANGUAGES = "shots_languages"
_SHOTS_AXES = {SHOTS_APPS: "apps", SHOTS_THEMES: "themes", SHOTS_LANGUAGES: "languages"}
# the repo's apps that take their icon from the logo
ICON_APPS = "icon_apps"
# the secrets of the repo that Consola gets a value for, and whether
# config.env has them
SECRETS = "secrets"
MASTER_SECRETS = "master_secrets"
# the packages canone's `packages.py` installs for this repo
PACKAGES = "packages"
# the RUNNER_ variables of the repo's workflows, with their jobs: those
# of the CI, and those only of the release
RUNNER_CI_JOBS = "runner_ci_jobs"
RUNNER_RELEASE_JOBS = "runner_release_jobs"
# the runs of the account that run, those that wait in GitHub's queue,
# and those that failed
RUNNING_RUNS = "running_runs"
QUEUED_RUNS = "queued_runs"
FAILED_RUNS = "failed_runs"
# their status (`runners.runs_in`), and the actions of «Gestionar jobs»
# they go with
RUN_LISTS = {
    RUNNING_RUNS: ("in_progress", frozenset({"first", "cancel", "open"})),
    QUEUED_RUNS: ("queued", frozenset({"first", "cancel", "open"})),
    FAILED_RUNS: ("failed", frozenset({"rerun", "log", "open"})),
}
# the machines of the runners of each system, marked in the chosen one
RUNNER_LINUX = "runner_linux"
RUNNER_WINDOWS = "runner_windows"
# the modes of the runners of each system of this PC
PC_RUNNERS_WINDOWS = "pc_runners_windows"
PC_RUNNERS_WSL = "pc_runners_wsl"
# the tools of this machine, and how each one is
MACHINE_TOOLS = "machine_tools"
# what is done with the testing distro
TEST_ACTIONS = "test_actions"
# the other drives of this Windows that take a page file
PAGE_FILE_DRIVES = "page_file_drives"
# the two sizes of the page file of each of those drives
PAGE_FILE_SIZES = "page_file_sizes"
# what is done with the backups of the VPS, and when they can run
BACKUP_ACTIONS = "backup_actions"
BACKUP_MODES = "backup_modes"
BACKUP_FOLDER = "backup_folder"
# the backups of the VPS that this machine has, the newest first
BACKUP_SNAPSHOTS = "backup_snapshots"
# what is done with the development credentials of a repo, and when they
# exist
CREDENTIAL_ACTIONS = "credential_actions"
CREDENTIAL_MODES = "credential_modes"
_CREDENTIAL_ACTION_LABELS = {
    "create": QT_TRANSLATE_NOOP("catalog", "Crear"),
    "drop": QT_TRANSLATE_NOOP("catalog", "Borrar"),
    "configure": QT_TRANSLATE_NOOP("catalog", "Configurar"),
}
_BACKUP_ACTION_LABELS = {
    "now": QT_TRANSLATE_NOOP("catalog", "Respaldar ahora"),
    "restore": QT_TRANSLATE_NOOP("catalog", "Restaurar en el VPS"),
    "configure": QT_TRANSLATE_NOOP("catalog", "Configurar"),
}
_TEST_ACTION_LABELS = {
    "prepare": QT_TRANSLATE_NOOP("catalog", "Preparar"),
    "restore": QT_TRANSLATE_NOOP("catalog", "Restaurar desde la copia"),
    "drop": QT_TRANSLATE_NOOP("catalog", "Borrar"),
}
# the title each preview goes under in the panel, and what decides it
PREVIEW_TITLES = {PACKAGES: QT_TRANSLATE_NOOP("catalog", "Paquetes")}
PREVIEW_HINTS = {
    PACKAGES: QT_TRANSLATE_NOOP(
        "catalog",
        "Lo deciden DB_EXTENSIONS y LOGS, el receptor del journal si el repo es equipaggio, "
        "y coturn y Postfix si Settings declara turn_secret o mail_secret",
    )
}

# Only what a tool publishes is cached: the two large catalogs of the
# SDK, for the month of `services/cache.py`. What is state (installed,
# created, running, on the VPS) is asked each time it shows, and the
# panel keeps the last answer in view meanwhile. One reading serves the
# axes of one query that ask the same (`_once`): each query runs in its
# own thread, so what one read is not another's.
_PASS = threading.local()


def new_pass() -> None:
    """Forget what the previous query of this thread read."""
    _PASS.read = {}


def _once(key: str, producer: Callable[[], Any]) -> Any:
    """Return what this query already read under `key`, or read it."""
    if not hasattr(_PASS, "read"):
        new_pass()
    read: dict[str, Any] = _PASS.read
    if key not in read:
        read[key] = producer()
    return read[key]


def preview_checks(
    source: str, *, config: Config, root: Path | str
) -> tuple[list[str], list[str]]:
    """Return what a capability's preview shows: all, and the marked.

    Every package canone's `packages.py` can install, and those it will
    install with the options the repo gives. It reads the saved
    `config.env`: what the task will read when it runs.
    """
    if source == PACKAGES:
        _, app = canone.origin(Path(root))
        return canone.installable(config), canone.packages(Path(root), config, app)
    raise TaskError(
        QCoreApplication.translate("catalog", "Vista previa desconocida: {0}").format(source)
    )


# what «Al ejecutar» shows, by `Capability.plan`
RUNNER_PLAN = "runner_plan"


def plan_lines(source: str, kwargs: dict[str, Any]) -> list[tuple[str, str]]:
    """Return what running will do with the options checked now.

    One line per system for «Máquinas de runners»: what happens to its
    machine. It reads only this PC's settings, so it runs on every
    click.
    """
    from app.services.tasks.runners import MACHINE_LABELS

    if source != RUNNER_PLAN:
        raise TaskError(
            QCoreApplication.translate("catalog", "Vista previa desconocida: {0}").format(source)
        )

    def label(machine: str) -> str:
        return QCoreApplication.translate("catalog", MACHINE_LABELS[machine])

    none = own_runners.NONE
    lines = []
    for system in own_runners.SYSTEM_MACHINES:
        old, new = own_runners.machine(system), kwargs.get(system, "") or none
        if old == new == none:
            line = QCoreApplication.translate("catalog", "Sin máquina: sus jobs, en GitHub")
        elif new == none:
            line = QCoreApplication.translate(
                "catalog", "Deja {0}: sus jobs pasan a GitHub"
            ).format(label(old))
        elif old == none:
            line = QCoreApplication.translate(
                "catalog", "Pasa a {0}: se prepara y registra los runners"
            ).format(label(new))
        elif old != new:
            line = QCoreApplication.translate(
                "catalog", "Pasa de {0} a {1}: la nueva se prepara"
            ).format(label(old), label(new))
        elif kwargs.get("again"):
            line = QCoreApplication.translate(
                "catalog", "Sigue en {0}: se prepara de nuevo"
            ).format(label(new))
        elif new in ("wsl", "windows") and kwargs.get(f"{system}_mode") not in (
            None,
            "",
            own_runners.saved_mode(new),
        ):
            mode = own_runners.MODE_LABELS[kwargs[f"{system}_mode"]]
            line = QCoreApplication.translate(
                "catalog", "Sigue en {0}: sus runners, «{1}»"
            ).format(label(new), QCoreApplication.translate("catalog", mode))
        else:
            line = QCoreApplication.translate("catalog", "Sigue en {0}: no se toca").format(
                label(new)
            )
        lines.append((QCoreApplication.translate("canone", canone.SYSTEM_NAMES[system]), line))
    return lines


def queried_values(
    source: str,
    *,
    refresh: bool = False,
    config: Config | None = None,
    root: Path | str | None = None,
) -> tuple[list[str], dict[str, str]]:
    """Return a queried axis's values, with their readable labels.

    A source that fails raises `TaskError`, and the panel shows why in
    place of the axis: an empty axis would hide it (ADR-0076).
    """
    if source == VPS_SERVICES:
        return _vps_services(config, root)
    if source == VPS_JOURNALS:
        installed, _ = _vps_services(config, root)
        values = vps.journal_services(installed) if installed else []
        return values, vps.service_labels(values)
    if source == BACKUP_FILES:
        return _backup_files(config, root)
    if source == RELEASES:
        return _releases(root)
    if source == PUBLISHED_PIECES:
        return _published_pieces(root)
    if source in _TAILOR:
        return _tailor(source, root)
    if source in _SHOTS_AXES:
        return _shots_axis(source, config, root)
    if source == ICON_APPS:
        return _icon_apps(root)
    if source in (SECRETS, MASTER_SECRETS):
        return _secrets(config, root, master=source == MASTER_SECRETS)
    if source in (RUNNER_CI_JOBS, RUNNER_RELEASE_JOBS):
        return _runner_jobs(root, "ci" if source == RUNNER_CI_JOBS else "release")
    if source in (RUNNER_LINUX, RUNNER_WINDOWS):
        return _runner_machines(source)
    if source in RUN_LISTS:
        return _runs(RUN_LISTS[source][0])
    if source in (PC_RUNNERS_WINDOWS, PC_RUNNERS_WSL):
        # Also with no runner: the first one takes the mode.
        return _in_language(own_runners.MODE_LABELS)
    if source == TEST_ACTIONS:
        return _in_language(_TEST_ACTION_LABELS)
    if source == PAGE_FILE_DRIVES:
        text = QCoreApplication.translate("catalog", "{0} · recomendado {1}G")
        rooms = page_file.drives()
        return list(rooms), {
            drive: text.format(drive, page_file.recommended(room)) for drive, room in rooms.items()
        }
    if source == PAGE_FILE_SIZES:
        labels = {
            page_file.INITIAL: QCoreApplication.translate("catalog", "{0} tamaño inicial"),
            page_file.MAXIMUM: QCoreApplication.translate("catalog", "{0} tamaño máximo"),
        }
        named = {
            f"{drive}{part}": text.format(drive)
            for drive in page_file.drives()
            for part, text in labels.items()
        }
        return list(named), named
    if source == BACKUP_ACTIONS:
        return _in_language(_BACKUP_ACTION_LABELS)
    if source == BACKUP_MODES:
        return _in_language(backups.MODE_LABELS)
    if source == BACKUP_FOLDER:
        return [backups.saved_folder()], {}
    if source == CREDENTIAL_ACTIONS:
        return _in_language(_CREDENTIAL_ACTION_LABELS)
    if source == CREDENTIAL_MODES:
        return _in_language(dev_credentials.MODE_LABELS)
    if source == BACKUP_SNAPSHOTS:
        return _backup_snapshots(config, root)
    if source == MACHINE_TOOLS:
        found = _machine_tools(config)
        return [tool.key for tool in found], {tool.key: tool.label for tool in found}
    if source == EMULATOR_LOGS:
        logs = _emulator_logs()
        return list(logs), {value: _log_label(path) for value, path in logs.items()}
    if source == EMULATOR_LOG_AVDS:
        return list(dict.fromkeys(path.parent.name for path in _emulator_logs().values())), {}
    sdk = android.resolve_sdk()
    if source == ANDROID_DEVICES:
        catalog = android.device_catalog(sdk, refresh=refresh)
        return [d.id for d in catalog], {d.id: d.label for d in catalog}
    if source == ANDROID_IMAGES:
        catalog = android.image_catalog(sdk, refresh=refresh)
        return [i.package for i in catalog], _image_labels(catalog)
    if source == ANDROID_IMAGES_INSTALLED:
        packages = android.list_images(sdk)
        images = sorted((android.parse_image(p) for p in packages), key=lambda i: i.order)
        return [i.package for i in images], _image_labels(images)
    if source == ANDROID_AVDS:
        return list(android.list_avds(sdk)), {}
    if source == ANDROID_RUNNING:
        # Never cached: it is state, not catalog. An old answer here
        # would offer stopping an emulator that no longer exists.
        alive = android.running(sdk)
        return list(alive), {s: f"{n or '?'}  ({s})" for s, n in alive.items()}
    raise TaskError(
        QCoreApplication.translate("catalog", "Fuente desconocida: {0}").format(source)
    )


def _in_language(labels: dict[str, str]) -> tuple[list[str], dict[str, str]]:
    """Return the values of an axis, their labels in the language."""
    return list(labels), {
        value: QCoreApplication.translate("catalog", text) for value, text in labels.items()
    }


def _emulator_logs() -> dict[str, Path]:
    """Return the logs of the emulators, `<avd>/<serial>`, latest first.

    Uncached: an emulator writes its log while Consola is open.
    """
    logs = android.logs_folder().glob("*/emulator-*.log")
    found = sorted(logs, key=lambda path: path.stat().st_mtime, reverse=True)
    return {f"{path.parent.name}/{path.stem}": path for path in found}


def _log_label(path: Path) -> str:
    """Return how a log reads: its serial and when it was written."""
    written = QDateTime.fromSecsSinceEpoch(int(path.stat().st_mtime))
    return f"{path.stem} · {QLocale().toString(written, QLocale.FormatType.ShortFormat)}"


def _image_labels(images: list[android.Image]) -> dict[str, str]:
    """Return the labels of a system image axis.

    Whole package and parts.

    Both in the same table because `AxisDef.text_of` is one, and the ids
    do not clash: a package always starts with `system-images;`. The
    axis draws by feature (`_IMAGE_FACETS`), but the whole package still
    reads in the run's summary and the «Liberar disco» list.
    """
    return {**{i.package: i.label for i in images}, **android.facet_labels(images)}


def _vps_services(
    config: Config | None, root: Path | str | None
) -> tuple[list[str], dict[str, str]]:
    """Return the services that exist on THIS repo's VPS.

    Without configuration there is nobody to ask, and returning them all
    would offer coturn in a repo that has no IP yet: the axis stays
    empty and the panel says so, as when no AVDs exist. Uncached: it
    is state.
    """
    if config is None or root is None or not config.get("VPS_IP"):
        return [], {}
    remote = ssh.resolve_remote(config)
    _, app = canone.origin(Path(root))
    values = vps.installed_services(remote, app)
    return list(values), vps.service_labels(values)


def _backup_files(
    config: Config | None, root: Path | str | None
) -> tuple[list[str], dict[str, str]]:
    """Return this repo's saved backups, newest first.

    **Uncached**, like `ANDROID_RUNNING`: it is state, not catalog. An
    old list would offer restoring a dump rotation just deleted.

    Newest first so the preselected one is the last backup, almost
    always what is wanted.

    It is the only queried axis needing the repo's root besides the
    configuration: the folder may be relative to it. The others ask the
    SDK or the VPS, which do not depend on where the repo is.
    """
    if config is None or not root:
        return [], {}
    # circular: tasks imports the registry
    from app.services.tasks.database import list_backups

    values = list_backups(config, Path(root))
    return [p.name for p in values], {p.name: _backup_label(p) for p in values}


def _backup_snapshots(
    config: Config | None, root: Path | str | None
) -> tuple[list[str], dict[str, str]]:
    """Return the backups of this repo's VPS, newest first.

    Uncached, like `BACKUP_FILES`. Without the password there is nothing
    to read them with, and the action already asks for it.
    """
    if config is None or not root or not config.get(backups.PASSWORD_KEY):
        return [], {}
    _, app = canone.origin(Path(root))
    found = backups.snapshots(config, app)
    return list(found), {key: _moment(taken) for key, taken in found.items()}


def _moment(taken: datetime) -> str:
    """Return a moment in the time of this machine, as it is read."""
    local = QDateTime.fromSecsSinceEpoch(int(taken.timestamp()))
    return QLocale().toString(local, QLocale.FormatType.ShortFormat)


def _releases(root: Path | str | None) -> tuple[list[str], dict[str, str]]:
    """Return the repo's releases with their signature, newest first.

    Uncached, like `BACKUP_FILES`: a release gets signed while Consola
    is open. If GitHub does not answer, the `TaskError` rises with what
    `gh` said: an empty axis would say there are no releases.
    """
    if not root:
        return [], {}
    # circular: tasks imports the registry
    from app.services.tasks.vps_release import releases

    _, app = canone.origin(Path(root))
    signed = canone.signed(app, releases(Path(root)))
    return (
        [r["tag_name"] for r in signed],
        {r["tag_name"]: f"{r['tag_name']}  ({r['published_at'][:10]})" for r in signed},
    )


def _published_pieces(root: Path | str | None) -> tuple[list[str], dict[str, str]]:
    """Return the pieces the repo publishes, by its GitHub variables.

    Uncached, like `RELEASES`. If GitHub does not answer, the
    `TaskError` rises with what `gh` said.
    """
    if not root:
        return [], {}
    # circular: tasks imports the registry
    from app.services.tasks.vps_release import published_pieces

    return published_pieces(Path(root)), {}


def _tailor(source: str, root: Path | str | None) -> tuple[list[str], dict[str, str]]:
    """Return what the catalog of the executable made to measure says.

    From the catalog on disk, and the tags from git: the build checks
    the options against the catalog of the tag it builds
    (`tasks/tailored.py`).
    """
    if not root:
        return [], {}
    if source == TAILOR_VERSIONS:
        return tailor.versions(root), {}
    functions = tailor.catalog(root)
    systems = tailor.systems(functions)
    if source == TAILOR_SYSTEMS:
        return systems, {s: tailor.SYSTEM_LABELS.get(s, s) for s in systems}
    if source == TAILOR_BOXES:
        return tailor.kind_of(functions, tailor.CHECKBOX)
    if source == TAILOR_TEXTS:
        return tailor.kind_of(functions, tailor.TEXT)
    # One name per system, for the field to follow the one chosen.
    names = {system: tailor.default_name(root, system) for system in systems}
    return list(names.values())[:1], names


def _runner_jobs(root: Path | str | None, workflow: str) -> tuple[list[str], dict[str, str]]:
    """Return the RUNNER_ variables of a workflow, by their jobs."""
    if not root:
        return [], {}
    found = canone.runner_variables(Path(root))
    chosen = {name: jobs for name, jobs in found.items() if canone.job_workflow(jobs) == workflow}
    return list(chosen), {name: canone.job_label(name, jobs) for name, jobs in chosen.items()}


def _machine_tools(config: Config | None) -> list[workstation.Tool]:
    """Return the tools of this machine: the boxes and their marks.

    One reading for both. Uncached: it is state.
    """
    tools: list[workstation.Tool] = _once(
        MACHINE_TOOLS, lambda: workstation.tools(config or Config())
    )
    return tools


def _system(source: str) -> str:
    """Return the system of a source of the runners' machines."""
    return "linux" if source == RUNNER_LINUX else "windows"


def _pc_system(source: str) -> str:
    """Return the system of a source of when the runners run."""
    return own_runners.WINDOWS if source == PC_RUNNERS_WINDOWS else own_runners.WSL


def _runner_machines(source: str) -> tuple[list[str], dict[str, str]]:
    """Return the machines a system can choose for its runners.

    None checked is none. «Windows local» only on Windows.
    """
    # circular: tasks imports the registry
    from app.services.tasks.runners import MACHINE_LABELS

    machines = [
        machine
        for machine in own_runners.SYSTEM_MACHINES[_system(source)]
        if machine != "windows" or HOST.system == "Windows"
    ]
    return _in_language({machine: MACHINE_LABELS[machine] for machine in machines})


# `AxisDef.enabled_if`: the distro exists and is not the machine of
# Linux chosen.
DISTRO_LEFT = "distro_left"
# `AxisDef.enabled_if`: a system keeps the machine it has.
KEPT_MACHINE = "kept_machine"
# `AxisDef.enabled_if`: the machine of Linux chosen is «Linux local».
LOCAL_LINUX = "local_linux"


def _kept(kwargs: dict[str, Any]) -> list[str]:
    """Return the systems whose chosen machine is the one they have."""
    return [
        system
        for system in own_runners.SYSTEM_MACHINES
        if kwargs.get(system, "") == own_runners.machine(system) != own_runners.NONE
    ]


def box_check(
    check: str, kwargs: dict[str, Any], *, config: Config, root: Path | str | None
) -> str:
    """Return why a box with `enabled_if` stays disabled, or empty.

    It runs in a thread: it may ask a machine and GitHub.
    """
    del root
    if check == LOCAL_LINUX:
        if kwargs.get("linux") == "wsl":
            return ""
        return QCoreApplication.translate("catalog", "Solo con «Linux local».")
    if check == KEPT_MACHINE:
        if _kept(kwargs):
            return ""
        return QCoreApplication.translate(
            "catalog", "Ningún sistema sigue en su máquina: la que cambia se prepara siempre."
        )
    distro = config.get("WSL_RUNNER_DISTRO")
    if check != DISTRO_LEFT:
        return ""
    if kwargs.get("linux") == "wsl":
        return QCoreApplication.translate(
            "catalog", "La distro «{0}» es la máquina de Linux elegida."
        ).format(distro)
    if not own_runners.exists(distro):
        return QCoreApplication.translate("catalog", "La distro «{0}» no existe.").format(distro)
    return ""


def _nothing_to_restore(root: Path | str | None) -> str:
    """Return why this repo has no backup to restore, or empty."""
    try:
        if root and backups.last(canone.origin(Path(root))[1]):
            return ""
    except TaskError as exc:
        return str(exc)
    return QCoreApplication.translate("catalog", "Este equipo no tiene respaldos de este repo.")


def queried_marks(
    source: str, *, root: Path | str | None = None, config: Config | None = None
) -> Marks | None:
    """Return what a queried source says is checked now, or None.

    «Jobs propios»: each box shows where its job runs today, as GitHub
    says (`runners.job_state`). «Máquinas de runners»: the machine of
    each system, and the mode of its runners on this PC. «Secretos» and
    «Secretos maestros»: in the tooltip, whether each has a value and
    what replacing it breaks. «Gestionar jobs»: in the tooltip, since
    when each run is. «Distro de pruebas»: why it cannot be restored.
    «Preparar este equipo»: what is missing or has another version.
    «Respaldos del VPS»: the mode; with them off, no new backup; and
    with none kept, nothing to restore. «Paginación de Windows»: the
    drives that have one. «Credenciales de desarrollo»:
    the mode, and what can be done with the folder there is, or is not.
    """
    if source in RUN_LISTS:
        # circular: tasks imports the registry
        from app.services.tasks.runners import run_since

        found = _found_runs(RUN_LISTS[source][0])
        return Marks(reasons={v: run_since(run) for v, run in found.items()}, keeps=True)
    if source == TEST_ACTIONS:
        # circular: tasks imports the registry
        from app.services.tasks.testing import copy_missing

        missing = copy_missing(config or Config())
        if not missing:
            return None
        return Marks(disabled=frozenset({"restore"}), reasons={"restore": missing}, keeps=True)
    if source == PAGE_FILE_DRIVES:
        full = [d for d, room in page_file.drives().items() if not page_file.recommended(room)]
        why = QCoreApplication.translate("catalog", "No le queda espacio para una paginación.")
        return Marks(
            checked=frozenset(page_file.second_drives()),
            disabled=frozenset(full),
            reasons=dict.fromkeys(full, why),
        )
    if source == BACKUP_MODES:
        return Marks(checked=frozenset({backups.mode()}))
    if source == BACKUP_ACTIONS:
        reasons = {"now": backups.off_reason(), "restore": _nothing_to_restore(root)}
        return Marks(
            checked=frozenset({"configure" if reasons["now"] else "now"}),
            disabled=frozenset(action for action, why in reasons.items() if why),
            reasons={action: why for action, why in reasons.items() if why},
        )
    if source == CREDENTIAL_MODES:
        return Marks(checked=frozenset({dev_credentials.mode()}))
    if source == CREDENTIAL_ACTIONS:
        return _credential_marks(root, config)
    if source in (SECRETS, MASTER_SECRETS):
        if config is None or not root:
            return None
        offered = canone.renewable_secrets(Path(root), config)
        why = {f: issued.unavailable(Path(root), config, f) for f in offered}
        return Marks(
            disabled=frozenset(f for f, text in why.items() if text),
            reasons=_secret_tips(config, Path(root), offered, why),
            keeps=True,
        )
    if source == MACHINE_TOOLS:
        tools = _machine_tools(config)
        ready = {tool.key: tool.found for tool in tools if tool.state == workstation.OK}
        reasons = {
            key: QCoreApplication.translate("catalog", "Ya está: {0}").format(found)
            for key, found in ready.items()
        }
        # A NixOS takes every tool it has from one canone: those of
        # another version are updated together, and always.
        updated = {
            tool.key
            for tool in tools
            if tool.state == workstation.DIFFERENT and HOST.system != "Windows"
        }
        for key in updated:
            reasons[key] = QCoreApplication.translate(
                "catalog", "Se actualiza al ejecutar, junto con las demás que ya están."
            )
        return Marks(
            checked=frozenset(tool.key for tool in tools if tool.key not in ready),
            disabled=frozenset({*ready, *updated}),
            reasons=reasons,
            warnings={tool.key: tool.warning for tool in tools if tool.warning},
        )
    if source in (PC_RUNNERS_WINDOWS, PC_RUNNERS_WSL):
        system = _pc_system(source)
        # Elsewhere, the one chosen: knowing it may start the distro.
        if not own_runners.here(system):
            return Marks(checked=frozenset({own_runners.saved_mode(system)}))
        distro = config.get("WSL_RUNNER_DISTRO") if config is not None else ""
        return Marks(checked=frozenset({own_runners.mode(system, distro)}))
    if source in (RUNNER_LINUX, RUNNER_WINDOWS):
        return Marks(checked=frozenset({own_runners.machine(_system(source))}))
    if source not in (RUNNER_CI_JOBS, RUNNER_RELEASE_JOBS) or not root:
        return None
    # circular: tasks imports the registry
    from app.services.tasks.runners import job_state

    # The boxes of the CI and those of the release come from one reading
    # of GitHub: the two axes ask for it one after the other.
    return _once(
        f"jobs:{root}", lambda: job_state(process.capture, Path(root), config or Config()).marks
    )


def _credential_marks(root: Path | str | None, config: Config | None) -> Marks | None:
    """Return what can be done with the repo's credentials now."""
    if not root:
        return None
    server = dev_credentials.server_of(Path(root), config or Config())
    if server is not None and dev_credentials.exists(server):
        return Marks(checked=frozenset({"drop"}))
    why = QCoreApplication.translate("catalog", "Este repo no tiene las suyas escritas.")
    problem = dev_credentials.problem(str(root))
    return Marks(
        checked=frozenset({"create"}),
        disabled=frozenset({"drop"}),
        reasons={"drop": why},
        warnings={"create": problem} if problem else {},
    )


def queried_needs(
    source: str, *, root: Path | str | None = None, config: Config | None = None
) -> dict[str, tuple[str, frozenset[str]]]:
    """Return what each value goes with, as the source says.

    `AxisDef.value_needs`: each function of «Construir ejecutable a
    medida», with the systems it is offered on; with another, the panel
    turns it off. And each secret with a value, with replacing it: it
    does nothing without. Each log of an emulator, with its AVD. Each
    run, with the actions of its list. The sizes of a page file, with
    its drive. Empty for every other source.
    """
    if source == PAGE_FILE_SIZES:
        return {
            f"{drive}{part}": ("drives", frozenset({drive}))
            for drive in page_file.drives()
            for part in (page_file.INITIAL, page_file.MAXIMUM)
        }
    if source == EMULATOR_LOGS:
        return {v: ("avd", frozenset({p.parent.name})) for v, p in _emulator_logs().items()}
    if source in RUN_LISTS:
        status, actions = RUN_LISTS[source]
        return {value: ("action", actions) for value in _found_runs(status)}
    if source in (SECRETS, MASTER_SECRETS):
        if config is None or not root:
            return {}
        given = canone.given_secrets(Path(root), config)
        return {
            field: ("replace", frozenset({"replace"}))
            for field in canone.renewable_secrets(Path(root), config)
            if issued.value(config, field)
            # Copied from Equipaggio also over a value
            # (`vps_setup.wanted_secrets`).
            and not (field == canone.WEBHOOK_KEY and field in given)
            # Off for good: turning it back on would offer it.
            and not issued.unavailable(Path(root), config, field)
        }
    if source not in (TAILOR_BOXES, TAILOR_TEXTS) or not root:
        return {}
    kind = tailor.CHECKBOX if source == TAILOR_BOXES else tailor.TEXT
    return {
        key: ("system", frozenset(function.get("systems", ())))
        for key, function in tailor.catalog(root).items()
        if function["kind"] == kind
    }


def _runs(status: str) -> tuple[list[str], dict[str, str]]:
    """Return the runs of the account in that status: `<repo>#<id>`.

    `in_progress`, those that run; `queued`, those in GitHub's queue;
    `failed`, those that failed and have none later. Its label says the
    repo, the workflow, the branch and its id.
    """
    # circular: tasks imports the registry
    from app.services.tasks.runners import run_label

    found = _found_runs(status)
    return list(found), {value: run_label(run) for value, run in found.items()}


def _found_runs(status: str) -> dict[str, dict[str, Any]]:
    """Return the runs of the account in that status, by their value.

    Never cached: it is state, as the emulators that run. The three
    lists of its button read GitHub once (`_once`).
    """
    # circular: tasks imports the registry
    from app.services.tasks.runners import account_repositories, account_runs, runs_in
    from app.services.tasks.vps_release import _gh

    def runs() -> list[dict[str, Any]]:
        login = process.capture([*_gh(), "api", "user", "--jq", ".login"], timeout=30.0)
        repositories = account_repositories(process.capture, login)
        return account_runs(process.capture, login, repositories)

    found = runs_in(_once("runs", runs), status)
    return {f"{run['repository']}#{run['databaseId']}": run for run in found}


def _secrets(
    config: Config | None, root: Path | str | None, *, master: bool
) -> tuple[list[str], dict[str, str]]:
    """Return the secrets it renews, the master ones or the others."""
    if config is None or not root:
        return [], {}
    offered = canone.renewable_secrets(Path(root), config)
    broken = canone.replacing(Path(root), config, offered)
    names = [n for n in offered if (n in broken) is master]
    return names, {n: fields.label(n) for n in names}


def _secret_tips(
    config: Config, root: Path, offered: Sequence[str], why: Mapping[str, str]
) -> dict[str, str]:
    """Return what the tooltip of each secret says.

    `why` is what each one lacks to be asked for. Uncached: it is state,
    and a run changes it.
    """
    broken = canone.replacing(root, config, offered)
    filled = QCoreApplication.translate("catalog", "Con valor.")
    empty = QCoreApplication.translate("catalog", "Vacío.")
    said = QCoreApplication.translate("catalog", "Al reemplazarlo, {0}.")
    return {
        n: "\n".join(
            [
                filled if issued.value(config, n) else empty,
                *([why[n]] if why[n] else []),
                *([said.format(broken[n])] if n in broken else []),
            ]
        )
        for n in offered
    }


def _icon_apps(root: Path | str | None) -> tuple[list[str], dict[str, str]]:
    """Return the apps that say where their icon goes (ADR-0055).

    It looks at the repo and no tool, but the app's type is not enough:
    an SPA importing the logo by itself carries no `favicon.svg`, and
    offering it checked meant failing each run until someone unchecked
    it. Uncached: it is reading two files per app.
    """
    if not root or not Path(root).is_dir():
        return [], {}
    return [t.name for t in icons.icon_apps(Path(root))], {}


def _shots_axis(
    source: str, config: Config | None, root: Path | str | None
) -> tuple[list[str], dict[str, str]]:
    """Return a camera axis, with what it says it captures (ADR-0054).

    Asking it means starting node, and the three axes ask the same:
    one reading serves the three (`_once`).
    """
    if config is None or not root:
        return [], {}
    # circular: tasks imports the registry
    from app.services.tasks.images import camera_supported

    declared = _once(f"shots:{Path(root).resolve()}", lambda: camera_supported(Path(root), config))
    axis = _SHOTS_AXES[source]
    labels = (
        {
            value: QCoreApplication.translate("catalog", label)
            for value, label in SHOT_THEME_LABELS.items()
        }
        if axis == "themes"
        else {}
    )
    return shots.supported_values(declared, axis), labels


def _backup_label(path: Path) -> str:
    """Return `23/9/26 14:30  ·  12,4 MB` for a backup, in the locale.

    The real value is the file's name, which carries the stamp stuck on
    and unseparated: unreadable in a list.
    """
    parts = path.stem.rsplit("-", 2)
    try:
        when = (
            datetime.strptime("-".join(parts[-2:]), "%Y%m%d-%H%M%S")
            .replace(tzinfo=UTC)
            .astimezone()
        )
    except ValueError:
        return path.name
    locale = QLocale()
    stamp = locale.toString(QDateTime(when), QLocale.FormatType.ShortFormat)
    return f"{stamp}  ·  {files.human_size(files.size_of(path), locale)}"


# The axes of 'clean_artifacts'. Values are the keys
# `services/tasks/utils.py::find_artifacts` understands and labels go
# apart, in `labels`: that is the naming contract (ADR-0003).
FAMILY_AXIS_VALUES = ["python", "gradle", "flutter", "crash"]
FAMILY_AXIS_LABELS = {
    "python": QT_TRANSLATE_NOOP("catalog", "Python"),
    "gradle": QT_TRANSLATE_NOOP("catalog", "Gradle/Android"),
    "flutter": QT_TRANSLATE_NOOP("catalog", "Flutter"),
    "crash": QT_TRANSLATE_NOOP("catalog", "Volcados de crash"),
}
HEAVY_AXIS_VALUES = ["node_modules", "venv", "build", "dart_tool"]
HEAVY_AXIS_LABELS = {
    "node_modules": QT_TRANSLATE_NOOP("catalog", "node_modules"),
    "venv": QT_TRANSLATE_NOOP("catalog", ".venv"),
    "build": QT_TRANSLATE_NOOP("catalog", "build/dist"),
    "dart_tool": QT_TRANSLATE_NOOP("catalog", ".dart_tool"),
}


# Only those this machine can compile: offering Windows on Linux would
# be offering a checkbox that always ends in error. Each brings its
# output folder from `config.env`, which only appears on screen if the
# platform is checked.
def _platforms_axis() -> AxisDef:
    return AxisDef(
        "platforms",
        toolchain.host_platforms(),
        "checks",
        select="many",
        label=QT_TRANSLATE_NOOP("catalog", "Plataformas"),
        defaults={"apk"},
        labels={k: p.label for k, p in toolchain.BUILD_PLATFORMS.items()},
        uses_env={k: {key} for k in toolchain.BUILD_PLATFORMS if (key := toolchain.out_key(k))},
    )


# The eight steps of `database.bootstrap_db` are its eight booleans: it
# ends in a usable database, with partitions and data, not only the
# created schema.
#
# «Extensiones» starts unchecked because PostGIS's system package is not
# always there: checking it by default promised an extension the machine
# did not have.
#
# Which extensions comes from `DB_EXTENSIONS`, not deduced: `alembic
# revision --autogenerate` never writes a `CREATE EXTENSION`, and a
# migration declaring one needs the extension already created to apply.
# The checkbox chooses whether the step runs; WHICH is no run parameter
# but repo configuration, so it has no axis.
#
# Labels are verbs and say what they act on: a box saying «Migraciones»
# does not tell generating from running them, and in a destructive
# composite «Base de datos» does not say whether it creates or deletes.
# The noun names the object; the checkbox has to name the act.
BOOTSTRAP_DB_STEPS = [
    Step("role", QT_TRANSLATE_NOOP("catalog", "Crear rol de la aplicación")),
    Step("database", QT_TRANSLATE_NOOP("catalog", "Crear base de datos")),
    Step("privileges", QT_TRANSLATE_NOOP("catalog", "Otorgar permisos al rol")),
    Step("extensions", QT_TRANSLATE_NOOP("catalog", "Habilitar extensiones"), default=False),
    Step(
        "migrate",
        QT_TRANSLATE_NOOP("catalog", "Ejecutar migraciones"),
        requires_repo=targets.MIGRATIONS,
    ),
    Step("partitions", QT_TRANSLATE_NOOP("catalog", "Crear particiones")),
    Step("seeders", QT_TRANSLATE_NOOP("catalog", "Cargar seeders")),
    Step("mock_seeders", QT_TRANSLATE_NOOP("catalog", "Cargar datos mock"), default=False),
]


# Those of `database.rebuild_db`, in the function's order.
#
# Rebuilding does not rewrite the migration history: it applies what is
# there. Deleting it and writing a new initial one is
# `reinit_migrations`, its own button.
#
# Locally it deletes the tables as superuser; on the VPS
# `database.py empty` deletes the database and the uploaded files.
# canone has no partitions.
_LOCAL = frozenset({"local"})
_REMOTE = frozenset({"remote"})
REBUILD_DB_STEPS = [
    Step(
        "drop", QT_TRANSLATE_NOOP("catalog", "Borrar tablas"), requires_env=_PG_KEYS, scopes=_LOCAL
    ),
    Step(
        "empty",
        QT_TRANSLATE_NOOP("catalog", "Vaciar base y archivos subidos"),
        scopes=_REMOTE,
    ),
    Step(
        "migrate",
        QT_TRANSLATE_NOOP("catalog", "Ejecutar migraciones"),
        requires_repo=targets.MIGRATIONS,
    ),
    Step("partitions", QT_TRANSLATE_NOOP("catalog", "Crear particiones"), scopes=_LOCAL),
    Step("seeders", QT_TRANSLATE_NOOP("catalog", "Cargar seeders")),
    Step("mock_seeders", QT_TRANSLATE_NOOP("catalog", "Cargar datos mock")),
]


# The three of `database.reinit_migrations`. «Vaciar esquema» is a step
# of its own and no precondition to remember: autogenerate compares
# against the live database, and over a database with tables the
# «initial» comes out empty.
REINIT_MIGRATIONS_STEPS = [
    Step("drop", QT_TRANSLATE_NOOP("catalog", "Borrar tablas")),
    Step("reset", QT_TRANSLATE_NOOP("catalog", "Borrar migraciones")),
    Step("generate", QT_TRANSLATE_NOOP("catalog", "Generar migración inicial")),
]


# The two steps of `database.migrate_db`: generating the revision to
# look at before applying, or bringing a late database up to date
# without autogenerating.
MIGRATE_DB_STEPS = [
    Step("generate", QT_TRANSLATE_NOOP("catalog", "Generar migración")),
    Step("apply", QT_TRANSLATE_NOOP("catalog", "Ejecutar migraciones")),
]


# Configure VPS, in the order the machine needs: `install.py` fails
# without the packages or swap, and `install.py` installs what
# `credentials.py` needs. Refreshing the fingerprint starts unchecked:
# it is needed only after reinstalling the VPS.
BOOTSTRAP_VPS_STEPS = [
    Step("known_host", QT_TRANSLATE_NOOP("catalog", "Refrescar known_hosts"), default=False),
    Step("key", QT_TRANSLATE_NOOP("catalog", "Poner llave")),
    Step("software", QT_TRANSLATE_NOOP("catalog", "Instalar paquetes y uv")),
    Step("swap", QT_TRANSLATE_NOOP("catalog", "Crear swap")),
    Step("proxy", QT_TRANSLATE_NOOP("catalog", "Buscar proxy del proveedor")),
    Step(
        "infra",
        QT_TRANSLATE_NOOP("catalog", "Instalar infraestructura"),
        requires_env={"DOMAIN", "OFFLINE_KEY"},
    ),
    Step(
        "credentials",
        QT_TRANSLATE_NOOP("catalog", "Cargar credenciales"),
        requires_env={"RESTIC_PASSWORD"},
    ),
    Step("deploy", QT_TRANSLATE_NOOP("catalog", "Desplegar último release")),
]

# Tag, `release.yml`, signature, `deploy.py`. Keys go per step: creating
# the tag does not reach the VPS, and signing only asks for the key.
PUBLISH_RELEASE_STEPS = [
    Step("tag", QT_TRANSLATE_NOOP("catalog", "Crear tag")),
    Step("sign", QT_TRANSLATE_NOOP("catalog", "Firmar release"), requires_env={"VPS_KEY_NAME"}),
    Step(
        "deploy",
        QT_TRANSLATE_NOOP("catalog", "Desplegar"),
        requires_env=_VPS_KEYS,
    ),
]


# The three launchers of the daily start, as steps of a composite that
# is NOT a sequence: they launch at once, each in its tab, and none ends
# (ADR-0011). This list's order is the dispatch's, and all that matters
# is that the backend goes first: the other two wait for its endpoint.
#
# The steps below are parameters of their function: `composed_of` names
# CAPABILITIES (`generate_remote_keypair`), not parameters (`generate`),
# so steps cannot derive from it (ADR-0003).

# The two sides of the key THIS machine enters with. Unchecking the
# local one is the case of revoking access of a machine no longer at
# hand.
REVOKE_SSH_STEPS = [
    Step("remote_side", QT_TRANSLATE_NOOP("catalog", "Borrar clave del VPS")),
    Step("local_side", QT_TRANSLATE_NOOP("catalog", "Borrar clave local")),
]

# Deleting the database and leaving the role is what is wanted before a
# bootstrap: other databases on the same server use the role.
TEARDOWN_DB_STEPS = [
    Step("database", QT_TRANSLATE_NOOP("catalog", "Borrar base de datos")),
    Step("role", QT_TRANSLATE_NOOP("catalog", "Borrar rol de la aplicación")),
]

SHOT_DESTINATION_LABELS = {
    "landing": QT_TRANSLATE_NOOP("catalog", "Landing"),
    "play": QT_TRANSLATE_NOOP("catalog", "Google Play"),
    "appstore": QT_TRANSLATE_NOOP("catalog", "App Store"),
    "manual": QT_TRANSLATE_NOOP("catalog", "Manual"),
    "og": QT_TRANSLATE_NOOP("catalog", "Open Graph"),
    "social": QT_TRANSLATE_NOOP("catalog", "Redes sociales"),
    "presskit": QT_TRANSLATE_NOOP("catalog", "Press kit"),
}


def _shot_destinations_axis() -> AxisDef:
    return AxisDef(
        "destinations",
        list(SHOT_DESTINATION_LABELS),
        "checks",
        select="many",
        label=QT_TRANSLATE_NOOP("catalog", "Destinos"),
        defaults={"landing"},
        labels=SHOT_DESTINATION_LABELS,
    )


SHOT_THEME_LABELS = {
    "light": QT_TRANSLATE_NOOP("catalog", "Claro"),
    "dark": QT_TRANSLATE_NOOP("catalog", "Oscuro"),
}


# What Consola passes the repo's camera as arguments (`--apps`,
# `--themes`, `--languages`, and `--device` with the chosen AVD's
# serial). The camera itself offers the apps, themes and languages
# (ADR-0054): only what it can capture is offered. Screens are not
# chosen: they are its own.
def _shot_camera_axes() -> list[AxisDef]:
    return [
        AxisDef(
            "apps",
            [],
            "checks",
            select="many",
            label=QT_TRANSLATE_NOOP("catalog", "Apps"),
            source=SHOTS_APPS,
        ),
        AxisDef(
            "themes",
            [],
            "checks",
            select="many",
            label=QT_TRANSLATE_NOOP("catalog", "Temas"),
            source=SHOTS_THEMES,
        ),
        AxisDef(
            "languages",
            [],
            "checks",
            select="many",
            label=QT_TRANSLATE_NOOP("catalog", "Idiomas"),
            source=SHOTS_LANGUAGES,
        ),
        # Consola chooses and starts the emulator, not the script
        # (ADR-0049): a created AVD is chosen, and if not alive it comes
        # up before running the camera. The camera knows whether an app
        # needs it (ADR-0052): with none, it stops before the first
        # shot.
        AxisDef(
            "avd",
            [],
            "pick",
            label=QT_TRANSLATE_NOOP("catalog", "Emulador"),
            source=ANDROID_AVDS,
            allow_empty=True,
            labels={"": QT_TRANSLATE_NOOP("catalog", "Ninguno")},
        ),
    ]


SCREENSHOTS_STEPS = [
    Step("shoot", QT_TRANSLATE_NOOP("catalog", "Sacar capturas"), requires_env={"SHOTS_CMD"}),
    Step("render", QT_TRANSLATE_NOOP("catalog", "Revelar capturas")),
]

DEV_ENV_STEPS = [
    Step("backend", QT_TRANSLATE_NOOP("catalog", "Backend"), optional=False),
    Step("serve_vite", QT_TRANSLATE_NOOP("catalog", "SPA")),
    Step("run_python", QT_TRANSLATE_NOOP("catalog", "App de escritorio"), default=False),
]


def load_catalog() -> None:
    """Declare the shape of each button.

    `description` is the line the UI shows in the rail's tooltip and
    under the action's name: what it does, in the present, in one
    sentence. `level` is only written when not deduced by itself: a
    composite not publishing its steps (`teardown_db`, `migrate_db`) has
    to declare `level='C'` by hand, because without `steps` or
    `composed_of` the UI would take it for atomic.
    """
    # --- Run ---
    #
    # What the launcher DELIVERS decides whether its tab has a second
    # view: a URL is looked at in a browser, an emulator in its window
    # (ADR-0008).
    #
    # `view='web'` is no extra button or separate capability: it is the
    # second view of the launcher's own tab, pointed at the endpoint the
    # task publishes with `ctx.serve()`. An «open browser» button in the
    # rail would be a capability that runs nothing, records nothing and
    # has no parameters.
    registry.register(
        Capability(
            id="backend",
            tools=("python",),
            name=QT_TRANSLATE_NOOP("catalog", "Levantar backend"),
            group=QT_TRANSLATE_NOOP("catalog", "Ejecutar"),
            kind="live",
            alone=True,
            icon="▶",
            view="web",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Levanta el servidor FastAPI del repo, con la base local o la del VPS.",
            ),
            # The server is discovered like SPAs: the folder whose
            # startup module creates `FastAPI(`, called `server/` or
            # `backend/`. The port is only the preferred one, since
            # `services/ports.py` looks for the next free, so it can
            # stay as is without fear of clashing with another tab.
            axes=[
                AxisDef(
                    "target",
                    [],
                    "scope",
                    label=QT_TRANSLATE_NOOP("catalog", "Servidor"),
                    discover=(targets.FASTAPI,),
                ),
                # A repo of canone runs only against the local database
                # (ADR-0069): «Remoto» is of a server that takes its
                # base by DATABASE_URL.
                replace(_scope_axis(), value_requires={"remote": targets.URL_SERVER}),
                _host_axis(),
                AxisDef(
                    "preferred_port",
                    ["8000"],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Puerto"),
                    cast="int",
                ),
                # No reload is the mode for trying what will run on the
                # VPS: `--reload` changes how the app starts and hides
                # errors that only happen once.
                _box(
                    "reload",
                    QT_TRANSLATE_NOOP("catalog", "Recargar al cambiar el código"),
                    default=True,
                ),
            ],
            stub=True,
        )
    )
    # `fanout='target'`: checking panel + backoffice is two live dev
    # servers at once, not two steps in a row. A `many` axis loops when
    # the capability ends (`build_vite`) and shares into tabs when not
    # (ADR-0010).
    registry.register(
        Capability(
            id="serve_vite",
            tools=("pnpm",),
            name=QT_TRANSLATE_NOOP("catalog", "Levantar SPA con Vite"),
            group=QT_TRANSLATE_NOOP("catalog", "Ejecutar"),
            kind="live",
            alone=True,
            icon="🌐",
            view="web",
            fanout="target",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Arranca el dev server de Vite de las SPA marcadas, apuntado al "
                "backend de la sesión.",
            ),
            axes=[
                AxisDef(
                    "target",
                    [],
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "Apps"),
                    discover=(targets.SPA_VITE,),
                ),
                # The preferred port, not the final one: with two SPAs
                # checked the second tab takes the next free by itself.
                AxisDef(
                    "preferred_port",
                    ["5173"],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Puerto"),
                    cast="int",
                ),
            ],
            stub=True,
        )
    )
    # No `framework` axis: choosing «Flutter or Flet» would ask to
    # confirm what the folder already answers. The app is chosen; the
    # framework comes with it. No `view` either: what it delivers is not
    # a URL but an app on an emulator, and Android draws that window.
    registry.register(
        Capability(
            id="run_mobile",
            tools=("python", "flutter"),
            name=QT_TRANSLATE_NOOP("catalog", "Levantar app móvil"),
            group=QT_TRANSLATE_NOOP("catalog", "Ejecutar"),
            kind="live",
            icon="📲",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Corre la app móvil del repo en un emulador vivo.",
            ),
            # `device` admits empty and starts empty: the function
            # already chooses by itself, the emulator this session
            # launched or else the first to answer, and it only has to
            # be said with two alive. An axis forcing a choice would
            # leave the button amber right when there is none, when the
            # useful message is the function's.
            axes=[
                AxisDef(
                    "target",
                    [],
                    "scope",
                    label=QT_TRANSLATE_NOOP("catalog", "App móvil"),
                    discover=targets.MOBILE_APP,
                ),
                AxisDef(
                    "device",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Emulador"),
                    source=ANDROID_RUNNING,
                    allow_empty=True,
                    labels={"": QT_TRANSLATE_NOOP("catalog", "Cualquiera corriendo")},
                ),
            ],
            stub=True,
        )
    )
    # Any Python app of the repo that is not the server: PySide6,
    # desktop Flet, a bot. Like `serve_vite`, checking several opens one
    # tab each (ADR-0010).
    registry.register(
        Capability(
            id="run_python",
            tools=("python",),
            name=QT_TRANSLATE_NOOP("catalog", "Levantar app de escritorio"),
            group=QT_TRANSLATE_NOOP("catalog", "Ejecutar"),
            kind="live",
            icon="🐍",
            fanout="target",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Arranca las apps Python marcadas que no son el servidor: PySide6, "
                "Flet de escritorio o un bot.",
            ),
            axes=[
                AxisDef(
                    "target",
                    [],
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "Apps"),
                    discover=targets.DESKTOP_APP,
                )
            ],
            # Two loose booleans, not a chained step: a real checkbox,
            # not `scope`'s segment, which is for «one of these two»,
            # not «yes or no».
            steps=[
                Step("watch", QT_TRANSLATE_NOOP("catalog", "Relanzar al detectar cambios")),
                Step(
                    "auto_login", QT_TRANSLATE_NOOP("catalog", "Auto-login de dev"), default=False
                ),
            ],
            stub=True,
        )
    )
    if vault.CONNECTED:
        registry.register(
            Capability(
                id="dev_credentials",
                tools=("git",),
                name=QT_TRANSLATE_NOOP("catalog", "Credenciales de desarrollo"),
                group=QT_TRANSLATE_NOOP("catalog", "Ejecutar"),
                kind="once",
                icon="🗝",
                requires_repo=targets.CREDENTIAL_SERVER,
                description=QT_TRANSLATE_NOOP(
                    "catalog",
                    "Escribe o borra las credenciales que lee el servidor de desarrollo.",
                ),
                axes=[
                    AxisDef(
                        "action",
                        [],
                        "buttons",
                        label=QT_TRANSLATE_NOOP("catalog", "Acción"),
                        source=CREDENTIAL_ACTIONS,
                        default="create",
                        remembered=False,
                    ),
                    AxisDef(
                        "mode",
                        [],
                        "buttons",
                        label=QT_TRANSLATE_NOOP("catalog", "Modo"),
                        source=CREDENTIAL_MODES,
                        default=dev_credentials.CONSOLA,
                        remembered=False,
                        needs_option=("action", "configure"),
                    ),
                ],
                stub=True,
            )
        )
    # The group's concurrent composite. It has no `func` or adapter: its
    # body is the dispatcher of `widgets/tab_panel.py`, because «one tab
    # per step, all alive at once» means nothing inside `services/`
    # (ADR-0011). So it declares `stub=False` by hand.
    registry.register(
        Capability(
            id="dev_env",
            name=QT_TRANSLATE_NOOP("catalog", "Levantar todo el entorno"),
            cut=True,
            group=QT_TRANSLATE_NOOP("catalog", "Ejecutar"),
            kind="live",
            icon="🧪",
            level="C",
            concurrent=True,
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Levanta backend, SPA y apps de escritorio a la vez, cada uno en su pestaña.",
            ),
            steps=DEV_ENV_STEPS,
            composed_of=["backend", "serve_vite", "run_python"],
            stub=False,
        )
    )

    # --- Build ---
    #
    # One button for every platform: the template of each is a value
    # of the axis (registry.Capability). The folder shows the default of
    # the kind chosen as its watermark, and is not remembered: each new
    # piece has another, and the last one would start the next run with
    # a folder that exists.
    registry.register(
        Capability(
            id="create_skeleton",
            tools=("python", "pnpm", "flutter"),
            name=QT_TRANSLATE_NOOP("catalog", "Crear esqueleto"),
            group=QT_TRANSLATE_NOOP("catalog", "Compilar"),
            kind="once",
            icon="✨",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Crea en el repo el esqueleto de una pieza con la plantilla de canone.",
            ),
            axes=[
                AxisDef(
                    "kind",
                    ["sveltekit", "qt", "flet", "flutter"],
                    "scope",
                    label=QT_TRANSLATE_NOOP("catalog", "Tipo"),
                    labels={
                        "sveltekit": QT_TRANSLATE_NOOP("catalog", "SPA de SvelteKit"),
                        "qt": QT_TRANSLATE_NOOP("catalog", "App de Qt"),
                        "flet": QT_TRANSLATE_NOOP("catalog", "App de Flet"),
                        "flutter": QT_TRANSLATE_NOOP("catalog", "App de Flutter"),
                    },
                    default="sveltekit",
                ),
                AxisDef(
                    "folder",
                    [""],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Carpeta"),
                    remembered=False,
                    default_from=("kind", canone.SKELETON_FOLDERS),
                ),
            ],
            stub=True,
        )
    )
    # `app` is discovered: one value per mobile app of the repo, Flutter
    # or Flet. The framework is not asked apart because it travels
    # inside the chosen target.
    registry.register(
        Capability(
            id="build_flutter",
            tools=("python", "flutter"),
            name=QT_TRANSLATE_NOOP("catalog", "Compilar app Flutter"),
            group=QT_TRANSLATE_NOOP("catalog", "Compilar"),
            kind="once",
            icon="📦",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Compila la app Flutter o Flet para las plataformas marcadas.",
            ),
            axes=[
                AxisDef(
                    "directory",
                    [],
                    "scope",
                    label=QT_TRANSLATE_NOOP("catalog", "App"),
                    discover=targets.MOBILE_APP,
                ),
                _platforms_axis(),
            ],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="build_vite",
            tools=("pnpm",),
            name=QT_TRANSLATE_NOOP("catalog", "Compilar SPA"),
            group=QT_TRANSLATE_NOOP("catalog", "Compilar"),
            kind="once",
            icon="🏗️",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Compila las SPA marcadas, listas para que el proxy las sirva.",
            ),
            axes=[
                AxisDef(
                    "directories",
                    [],
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "Apps"),
                    discover=(targets.SPA_VITE,),
                )
            ],
            stub=True,
        )
    )
    # An executable with the functions chosen, built by the repo's CI:
    # Consola knows none, it draws those of the piece's `funciones.toml`
    # (`services/tailor.py`, 17_builds_y_artefactos.md).
    registry.register(
        Capability(
            id="build_tailored",
            tools=("git", "gh"),
            name=QT_TRANSLATE_NOOP("catalog", "Construir ejecutable a medida"),
            group=QT_TRANSLATE_NOOP("catalog", "Compilar"),
            kind="once",
            icon="🧩",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Construye en GitHub un ejecutable con las funciones elegidas y lo "
                "baja a una carpeta.",
            ),
            requires_repo=targets.TAILORED,
            axes=[
                AxisDef(
                    "version",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Versión"),
                    source=TAILOR_VERSIONS,
                    follows_newest=True,
                ),
                AxisDef(
                    "system",
                    [],
                    "scope",
                    label=QT_TRANSLATE_NOOP("catalog", "Sistema"),
                    source=TAILOR_SYSTEMS,
                ),
                AxisDef(
                    "functions",
                    [],
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "Funciones"),
                    source=TAILOR_BOXES,
                    # Unchecking all is an executable with none.
                    allow_empty=True,
                ),
                AxisDef("texts", [], "fields", source=TAILOR_TEXTS, allow_empty=True),
                # The file's name of each system, as it is asked: `.exe`
                # on Windows (`tailor.default_name`).
                AxisDef(
                    "name",
                    [],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Nombre del archivo"),
                    source=TAILOR_NAME,
                    default_from=("system", {}),
                ),
                AxisDef(
                    "folder",
                    # No default: whoever builds says where the
                    # executable goes.
                    [""],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Carpeta de salida"),
                    required=True,
                ),
            ],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="read_tailored",
            tools=("git",),
            name=QT_TRANSLATE_NOOP("catalog", "Leer código de un ejecutable"),
            group=QT_TRANSLATE_NOOP("catalog", "Compilar"),
            kind="once",
            icon="🔎",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Dice qué funciones lleva un ejecutable a medida, por el código de su "
                "«Acerca de».",
            ),
            requires_repo=targets.TAILORED,
            axes=[
                AxisDef(
                    "version",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Versión"),
                    source=TAILOR_VERSIONS,
                    follows_newest=True,
                ),
                AxisDef(
                    "code",
                    [""],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Código"),
                    required=True,
                    # Of one executable: the next one has its own.
                    remembered=False,
                ),
            ],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="clean_artifacts",
            name=QT_TRANSLATE_NOOP("catalog", "Borrar artefactos de build"),
            group=QT_TRANSLATE_NOOP("catalog", "Compilar"),
            kind="destructive",
            icon="🧹",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Borra las cachés y la basura de build del repo.",
            ),
            axes=[
                AxisDef(
                    "families",
                    FAMILY_AXIS_VALUES,
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "Qué borrar"),
                    labels=FAMILY_AXIS_LABELS,
                ),
                AxisDef(
                    "heavy",
                    HEAVY_AXIS_VALUES,
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "Pesados"),
                    labels=HEAVY_AXIS_LABELS,
                    checked_by_default=False,
                    allow_empty=True,
                ),
            ],
            dry_run=True,
            stub=True,
        )
    )

    # --- Images ---
    #
    # Icons come from the repo's logo: Consola rasterizes it and leaves
    # it where each app takes it (the pubspec's
    # `flutter_launcher_icons`, the SPA's favicon). Unlike screenshots
    # no repo script is needed: the repo only supplies the SVG. Only
    # apps that say where their icon goes are offered (ADR-0055).
    registry.register(
        Capability(
            id="generate_icons",
            tools=("flutter",),
            name=QT_TRANSLATE_NOOP("catalog", "Generar íconos"),
            group=QT_TRANSLATE_NOOP("catalog", "Imágenes"),
            kind="once",
            icon="🎨",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Genera el ícono de cada app marcada a partir del logo del repo.",
            ),
            axes=[
                AxisDef(
                    "apps",
                    [],
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "Apps"),
                    source=ICON_APPS,
                )
            ],
            stub=True,
        )
    )

    # The repo supplies the camera and Consola the development:
    # navigating the app, seeding its data and taking the PNG is the
    # repo's code (it imports its modules, knows its selectors);
    # converting each PNG to each destination's sizes is the same for
    # all. Consola passes the script which apps, themes and languages to
    # capture (`_shot_camera_axes`); the script decides which screens
    # exist.
    registry.register(
        Capability(
            id="shoot_screens",
            tools=("android",),
            name=QT_TRANSLATE_NOOP("catalog", "Sacar capturas"),
            cut=True,
            group=QT_TRANSLATE_NOOP("catalog", "Imágenes"),
            kind="once",
            icon="📷",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Corre la cámara del repo, que saca las capturas crudas de sus apps.",
            ),
            axes=_shot_camera_axes(),
            stub=True,
        )
    )
    # A destination is a preset of sizes and format (landing, stores,
    # social). Only the landing starts checked: stores publish now and
    # then, and their sizes have to be checked first against the current
    # listing.
    registry.register(
        Capability(
            id="render_shots",
            name=QT_TRANSLATE_NOOP("catalog", "Revelar capturas"),
            group=QT_TRANSLATE_NOOP("catalog", "Imágenes"),
            kind="once",
            icon="🎞️",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Convierte las capturas crudas a las medidas y formatos de cada destino marcado.",
            ),
            axes=[_shot_destinations_axis()],
            stub=True,
        )
    )
    # Both steps uncheck: without shooting, developing what is on disk
    # remains, for when a store's size changes and the app does not. The
    # same criterion as the builders' uncheckable compile.
    registry.register(
        Capability(
            id="screenshots",
            tools=("android",),
            name=QT_TRANSLATE_NOOP("catalog", "Capturar y publicar"),
            cut=True,
            group=QT_TRANSLATE_NOOP("catalog", "Imágenes"),
            kind="once",
            icon="📸",
            level="C",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Saca las capturas de las apps y las revela para cada destino marcado.",
            ),
            composed_of=["shoot_screens", "render_shots"],
            axes=[
                *(replace(axis, needs_step="shoot") for axis in _shot_camera_axes()),
                replace(_shot_destinations_axis(), needs_step="render"),
            ],
            steps=SCREENSHOTS_STEPS,
            stub=True,
        )
    )

    # --- Repository ---
    #
    # Cloning is the catalog's only action that does not happen to the
    # open repo but to one that does not exist yet, so it is
    # `scope='machine'`: its fields save once and not per repository
    # (`services/params_store.py`). An empty target folder means «next
    # to the repos already open»: the real target is almost always the
    # folder holding the tab's repo, and writing it by hand would write
    # what is already known.
    #
    # `opens_repo=True` is the button's end and no extra: cloning only
    # to then add the folder with «+» leaves the action halfway. The
    # catalog declares it and the window executes it, being the only one
    # that knows what a tab is.
    registry.register(
        Capability(
            id="clone_repo",
            tools=("git",),
            name=QT_TRANSLATE_NOOP("catalog", "Clonar repositorio de GitHub"),
            group=QT_TRANSLATE_NOOP("catalog", "Repositorio"),
            kind="once",
            icon="📥",
            scope="machine",
            opens_repo=True,
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Clona un repositorio de GitHub en una carpeta nueva y lo abre como pestaña.",
            ),
            axes=[
                AxisDef(
                    "url",
                    [""],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "URL del repositorio"),
                    required=True,
                ),
                AxisDef(
                    "dest",
                    [""],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Carpeta destino"),
                    required=True,
                ),
                AxisDef("branch", [""], "field", label=QT_TRANSLATE_NOOP("catalog", "Rama")),
            ],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="verify_canone",
            tools=("python",),
            name=QT_TRANSLATE_NOOP("catalog", "Verificar con canone"),
            group=QT_TRANSLATE_NOOP("catalog", "Repositorio"),
            kind="once",
            icon="📋",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Dice en qué se aparta el repo de canone, sin cambiar nada.",
            ),
            view="compliance",
            stub=True,
        )
    )
    # Of the machine and not of canone's tab: the conventions are of
    # every repo, and the marks, of whoever reads here (ADR-0144).
    registry.register(
        Capability(
            id="read_conventions",
            name=QT_TRANSLATE_NOOP("catalog", "Leer convenciones"),
            group=QT_TRANSLATE_NOOP("catalog", "Repositorio"),
            kind="once",
            icon="📖",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Muestra las convenciones de canone por sección y cuáles faltan por leer.",
            ),
            view="conventions",
            stub=True,
        )
    )
    # «Verificar con canone» of every open repo, in the same table
    # (ADR-0161).
    registry.register(
        Capability(
            id="verify_repos",
            tools=("python",),
            name=QT_TRANSLATE_NOOP("catalog", "Verificar repos abiertos"),
            group=QT_TRANSLATE_NOOP("catalog", "Repositorio"),
            kind="once",
            icon="🗺",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Muestra qué repos abiertos siguen cada convención de canone.",
            ),
            view="compliance",
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="update_copies",
            tools=("python",),
            name=QT_TRANSLATE_NOOP("catalog", "Actualizar copias de canone"),
            group=QT_TRANSLATE_NOOP("catalog", "Repositorio"),
            kind="destructive",
            icon="📑",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Copia al repo los archivos de canone que se copian sin editar.",
            ),
            axes=[
                # A repo starts to have accounts once: from then on
                # canone recognizes it by its `models/account/`.
                AxisDef(
                    "accounts",
                    ["add"],
                    "scope",
                    truthy="add",
                    combine={"add"},
                    labels={
                        "add": QT_TRANSLATE_NOOP("catalog", "Agregar archivos de cuentas"),
                    },
                ),
            ],
            dry_run=True,
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="sync_common_files",
            name=QT_TRANSLATE_NOOP("catalog", "Copiar archivos comunes a otros repos"),
            group=QT_TRANSLATE_NOOP("catalog", "Repositorio"),
            kind="destructive",
            icon="🔄",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Copia los archivos compartidos de este repo a los otros repos indicados.",
            ),
            axes=[
                AxisDef(
                    "targets",
                    [""],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Repos destino"),
                    multiline=True,
                ),
                AxisDef(
                    "paths",
                    [""],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Archivos a copiar"),
                    multiline=True,
                ),
            ],
            dry_run=True,
            stub=True,
        )
    )
    # The two forced operations exist for when someone already decided
    # one side wins anyway. They run only on this machine: the VPS has
    # no clone of the repo (ADR-0061).
    registry.register(
        Capability(
            id="git_force_push",
            tools=("git",),
            name=QT_TRANSLATE_NOOP("catalog", "Force push"),
            cut=True,
            starts_runs=True,
            group=QT_TRANSLATE_NOOP("catalog", "Repositorio"),
            kind="destructive",
            icon="⏫",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Empuja la rama local a origin con --force, aunque haya divergido.",
            ),
            dry_run=True,
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="git_force_reset",
            tools=("git",),
            name=QT_TRANSLATE_NOOP("catalog", "Force reset"),
            group=QT_TRANSLATE_NOOP("catalog", "Repositorio"),
            kind="destructive",
            icon="⏬",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Deja la rama local igual a origin y descarta sus commits y cambios.",
            ),
            axes=[
                _box(
                    "discard_changes",
                    QT_TRANSLATE_NOOP("catalog", "Descartar cambios sin commitear"),
                    value="discard",
                    danger=True,
                ),
            ],
            dry_run=True,
            stub=True,
        )
    )

    # --- Database ---
    #
    # The buttons without a `scope` axis act only on the local database.
    # On the VPS `install.py` creates the database and its extensions,
    # `deploy.py` migrates, canone's receiver backs it up (ADR-0060) and
    # `database.py` empties and seeds it.
    registry.register(
        Capability(
            id="bootstrap_db",
            tools=("ssh", "postgres"),
            name=QT_TRANSLATE_NOOP("catalog", "Configurar base de datos"),
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="once",
            icon="🏗️",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Deja la base local usable desde cero: creada, migrada y con sus datos mínimos.",
            ),
            steps=BOOTSTRAP_DB_STEPS,
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="enable_extensions",
            tools=("postgres",),
            name=QT_TRANSLATE_NOOP("catalog", "Habilitar extensiones"),
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="once",
            icon="🧩",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Crea en la base local las extensiones de Postgres que declara el repo.",
            ),
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="migrate_db",
            name=QT_TRANSLATE_NOOP("catalog", "Correr migraciones"),
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="once",
            icon="📐",
            requires_repo=targets.MIGRATIONS,
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Genera la migración pendiente y la aplica en la base local.",
            ),
            steps=MIGRATE_DB_STEPS,
            stub=True,
        )
    )
    # On the VPS they run `database.py seed`, with `--mock` only on a
    # machine in development.
    registry.register(
        Capability(
            id="run_seeders",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Correr seeders"),
            cut=True,
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="once",
            icon="🌱",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Carga los datos mínimos que la app necesita para arrancar.",
            ),
            axes=[_scope_axis()],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="run_mock_seeders",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Correr mock seeders"),
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="once",
            icon="🎭",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Carga datos de prueba encima de los datos base.",
            ),
            axes=[_scope_axis()],
            stub=True,
        )
    )
    # Live like a launcher: it holds the connection, and on remote the
    # tunnel, until the tab closes, and it delivers the tree and data
    # view, not the log (ADR-0015). On the VPS it enters as
    # `<app>_read`.
    registry.register(
        Capability(
            id="explore_db",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Explorar datos"),
            cut=True,
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="live",
            view="db",
            icon="🗂️",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Navega esquemas, tablas y datos de la base, en solo lectura.",
            ),
            axes=[_scope_axis()],
            stub=True,
        )
    )
    # The tunnel has no parameters: it goes to the socket of the VPS's
    # PostgreSQL, enters as `<app>_read`, and `services/ports.py`
    # chooses the local port, the next free from 5433.
    registry.register(
        Capability(
            id="ssh_tunnel",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Abrir túnel a Postgres"),
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="background",
            icon="🔗",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Abre un túnel SSH al Postgres del VPS para leerlo en local.",
            ),
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="backup_db",
            tools=("postgres",),
            name=QT_TRANSLATE_NOOP("catalog", "Respaldar base de datos"),
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="once",
            icon="💾",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Vuelca la base local a un archivo y rota los respaldos viejos.",
            ),
            stub=True,
        )
    )
    # Destructive: it overwrites the whole database with the dump. The
    # backup list is not enumerated and does not come from the repo: it
    # comes from looking at `BACKUP_DIR`, which may be outside the
    # working tree (ADR-0047).
    registry.register(
        Capability(
            id="restore_db",
            tools=("postgres",),
            name=QT_TRANSLATE_NOOP("catalog", "Restaurar base de datos"),
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="destructive",
            icon="♻️",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Carga un respaldo guardado sobre la base local y reemplaza lo que haya.",
            ),
            axes=[
                AxisDef(
                    "dump",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Respaldo"),
                    source=BACKUP_FILES,
                    follows_newest=True,
                )
            ],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="rebuild_db",
            tools=("ssh", "postgres"),
            name=QT_TRANSLATE_NOOP("catalog", "Reconstruir base"),
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="destructive",
            icon="🔁",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Vacía la base local o la del VPS y la vuelve a llenar con migraciones y seeders.",
            ),
            axes=[_scope_axis()],
            steps=REBUILD_DB_STEPS,
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="reinit_migrations",
            tools=("postgres",),
            name=QT_TRANSLATE_NOOP("catalog", "Reiniciar historial de migraciones"),
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="destructive",
            icon="🧨",
            requires_repo=targets.MIGRATIONS,
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Borra las tablas locales y el historial de migraciones, y genera "
                "una migración inicial.",
            ),
            steps=REINIT_MIGRATIONS_STEPS,
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="teardown_db",
            tools=("postgres",),
            name=QT_TRANSLATE_NOOP("catalog", "Borrar base y rol"),
            group=QT_TRANSLATE_NOOP("catalog", "Base de datos"),
            kind="destructive",
            icon="💥",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Borra la base local de la aplicación y su rol.",
            ),
            steps=TEARDOWN_DB_STEPS,
            stub=True,
        )
    )

    # --- Deployment ---
    #
    # canone's versions and the two buttons operating the services
    # already on the VPS (ADR-0059).
    #
    # One axis and not two: `systemd_action` receives ONE parameter. The
    # default is 'status', the signature's, and not 'start': the value
    # starting checked is what runs if someone presses Run without
    # looking.
    registry.register(
        Capability(
            id="systemd_action",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Control del servicio"),
            group=QT_TRANSLATE_NOOP("catalog", "Despliegue"),
            kind="once",
            icon="⚙️",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Manda una acción de systemd al servicio elegido del VPS.",
            ),
            axes=[
                _service_axis(VPS_SERVICES),
                AxisDef(
                    "action",
                    [
                        "status",
                        "start",
                        "stop",
                        "restart",
                        "enable",
                        "disable",
                        "reload",
                        "is-active",
                        "is-enabled",
                    ],
                    "buttons",
                    label=QT_TRANSLATE_NOOP("catalog", "Acción"),
                    default="status",
                    danger={"stop"},
                ),
            ],
            stub=True,
        )
    )
    # `follow` is a boolean, not a free text field.
    registry.register(
        Capability(
            id="view_logs",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Ver logs del servicio"),
            group=QT_TRANSLATE_NOOP("catalog", "Despliegue"),
            kind="live",
            icon="📋",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Muestra el journal del servicio elegido, o de todos, en la sección Registro, "
                "con sus filtros.",
            ),
            view="journal",
            axes=[
                _service_axis(VPS_JOURNALS),
                _box(
                    "follow",
                    QT_TRANSLATE_NOOP("catalog", "Seguir en vivo"),
                    default=True,
                ),
            ],
            stub=True,
        )
    )
    # Versions (ADR-0059): a tag the repo's `release.yml` publishes,
    # signed on this machine and installed by canone's `deploy.py`.
    registry.register(
        Capability(
            id="publish_release",
            tools=("git", "gh", "ssh"),
            name=QT_TRANSLATE_NOOP("catalog", "Publicar versión"),
            starts_runs=True,
            group=QT_TRANSLATE_NOOP("catalog", "Despliegue"),
            kind="once",
            icon="🏷️",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Crea el tag siguiente, espera a release.yml, firma el release y lo despliega.",
            ),
            axes=[
                AxisDef(
                    "part",
                    list(canone.PARTS),
                    "scope",
                    label=QT_TRANSLATE_NOOP("catalog", "Sube"),
                    default="patch",
                    labels={
                        "major": QT_TRANSLATE_NOOP("catalog", "Major"),
                        "minor": QT_TRANSLATE_NOOP("catalog", "Minor"),
                        "patch": QT_TRANSLATE_NOOP("catalog", "Patch"),
                    },
                    needs_step="tag",
                ),
                # The tag carries only what is committed: unchecked,
                # uncommitted changes stop it; checked, they warn.
                _box(
                    "ignore_changes",
                    QT_TRANSLATE_NOOP("catalog", "Ignorar cambios sin commitear"),
                    needs_step="tag",
                ),
                # Commits origin lacks go out with the tag, which pushes
                # `HEAD`: unchecked they stop it; checked, they warn.
                _box(
                    "ignore_unpushed",
                    QT_TRANSLATE_NOOP("catalog", "Ignorar commits sin empujar"),
                    needs_step="tag",
                ),
            ],
            steps=PUBLISH_RELEASE_STEPS,
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="deploy_version",
            tools=("gh", "ssh"),
            name=QT_TRANSLATE_NOOP("catalog", "Desplegar versión"),
            group=QT_TRANSLATE_NOOP("catalog", "Despliegue"),
            kind="once",
            icon="🚢",
            description=QT_TRANSLATE_NOOP("catalog", "Instala en el VPS un release ya firmado."),
            axes=[
                AxisDef(
                    "version",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Versión"),
                    source=RELEASES,
                    follows_newest=True,
                )
            ],
            stub=True,
        )
    )

    registry.register(
        Capability(
            id="upload_signing",
            tools=("gh",),
            name=QT_TRANSLATE_NOOP("catalog", "Subir firma a GitHub"),
            group=QT_TRANSLATE_NOOP("catalog", "Despliegue"),
            kind="once",
            icon="🔏",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Sube a GitHub la llave de Android con la que release.yml firma las apps.",
            ),
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="upload_token",
            tools=("gh",),
            name=QT_TRANSLATE_NOOP("catalog", "Subir token de Equipaggio a GitHub"),
            group=QT_TRANSLATE_NOOP("catalog", "Despliegue"),
            kind="once",
            icon="🔑",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Sube a GitHub el token con el que el CI instala los paquetes de Equipaggio.",
            ),
            stub=True,
        )
    )

    # --- VPS ---
    #
    # What installs and how comes from the repo (ADR-0059): there are no
    # axes to choose.
    registry.register(
        Capability(
            id="bootstrap_vps",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Configurar VPS"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="once",
            icon="🚀",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Deja el VPS listo con los programas de canone y el último release.",
            ),
            preview=PACKAGES,
            steps=BOOTSTRAP_VPS_STEPS,
            writes_config=True,
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="install_software",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Instalar paquetes base"),
            cut=True,
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="once",
            icon="📦",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Instala en el VPS los paquetes que canone pide para este repo, y uv.",
            ),
            preview=PACKAGES,
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="load_credentials",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Cargar credenciales"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="once",
            icon="🔐",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Pasa las credenciales de config.env a credentials.py de canone, en el VPS.",
            ),
            # None starts checked, and what has a value stays unless
            # replacing is chosen (ADR-0098).
            axes=[
                AxisDef(
                    "generate",
                    [],
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "Secretos"),
                    source=SECRETS,
                    checked_by_default=False,
                    allow_empty=True,
                    remembered=False,
                    # Equipaggio gives this one by its API (ADR-0140),
                    # and two more. They do not ask for the key here:
                    # its own server declares them, and makes its own.
                    requires_env={canone.EQUIPAGGIO_KEY: {"EQUIPAGGIO_API_KEY", "DOMAIN"}},
                    uses_env={issued.DKIM: {"CF_API_TOKEN"}},
                ),
                # Those whose change breaks something (ADR-0142).
                AxisDef(
                    "master",
                    [],
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "Secretos maestros"),
                    source=MASTER_SECRETS,
                    checked_by_default=False,
                    allow_empty=True,
                    remembered=False,
                    # With it, Consola publishes the key in the DNS, and
                    # it is no longer a master one.
                    uses_env={issued.DKIM: {"CF_API_TOKEN"}},
                ),
                AxisDef(
                    "replace",
                    ["replace"],
                    "scope",
                    truthy="replace",
                    combine={"replace"},
                    danger={"replace"},
                    labels={
                        "replace": QT_TRANSLATE_NOOP(
                            "catalog", "Reemplazar los que ya tienen valor"
                        ),
                    },
                    remembered=False,
                    # One for both lists, so it goes in «Opciones». It
                    # needs none checked: it turns on those with a value
                    # (ADR-0150).
                ),
            ],
            writes_config=True,
            stub=True,
        )
    )
    # The code that registers the first superadmin: `SETUP_CODE`, or one
    # generated and saved there if empty. It goes to the VPS alone.
    registry.register(
        Capability(
            id="load_setup_code",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Código de instalación"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="once",
            icon="🔑",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Carga en el VPS el código con que se registra el superadministrador.",
            ),
            writes_config=True,
            stub=True,
        )
    )
    # The minimum of a piece is a published release (transversal.md of
    # canone, «Versión mínima de cliente»): it is chosen from them.
    registry.register(
        Capability(
            id="load_min_version",
            tools=("gh", "ssh"),
            name=QT_TRANSLATE_NOOP("catalog", "Versión mínima"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="once",
            icon="⛔",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Fija la versión mínima de una pieza en un release publicado, y la carga "
                "en el VPS.",
            ),
            axes=[
                AxisDef(
                    "piece",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Pieza"),
                    source=PUBLISHED_PIECES,
                ),
                AxisDef(
                    "version",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Versión"),
                    source=RELEASES,
                ),
            ],
            writes_config=True,
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="reset_passkeys",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Restablecer passkeys"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="destructive",
            icon="🗝️",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Borra las passkeys de una cuenta y da un código para que su titular "
                "cree una nueva.",
            ),
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="refresh_known_host",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Refrescar known_hosts"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="once",
            icon="🔄",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Borra del known_hosts de este equipo la huella vieja del VPS.",
            ),
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="update_cloudflare",
            name=QT_TRANSLATE_NOOP("catalog", "Actualizar Cloudflare"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="once",
            icon="☁️",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Apunta el registro A de DOMAIN a la IP elegida, sin el proxy de Cloudflare.",
            ),
            axes=[
                AxisDef(
                    "ip_mode",
                    ["vps", "detect", "static"],
                    "scope",
                    label=QT_TRANSLATE_NOOP("catalog", "IP"),
                    default="vps",
                    labels={
                        "vps": QT_TRANSLATE_NOOP("catalog", "IP del VPS"),
                        "detect": QT_TRANSLATE_NOOP("catalog", "IP pública de este equipo"),
                        "static": QT_TRANSLATE_NOOP("catalog", "Otra"),
                    },
                    requires_env={"vps": {"VPS_IP"}},
                ),
                # Read only with «Otra»: `update_cloudflare` stops if
                # that is chosen and it is empty.
                AxisDef(
                    "custom_ip",
                    [""],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Otra IP"),
                    needs_option=("ip_mode", "static"),
                ),
            ],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="health_check",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Health check"),
            cut=True,
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="once",
            icon="❤️",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Revisa el VPS: acceso, servicio, API, carga, disco, memoria y "
                "errores del journal.",
            ),
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="view_events",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Ver eventos"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="once",
            icon="📊",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Muestra el último evento, el último crítico, el último respaldo y "
                "el disco del servidor.",
            ),
            stub=True,
        )
    )
    # The backups that this machine asks the VPS for, off at the start:
    # one button, as «Distro de pruebas» (ADR-0164). The mode and the
    # folder are of the machine, for every repo. Restoring replaces what
    # the VPS has, and the repo's guards stop it (`protection.py`).
    registry.register(
        Capability(
            id="vps_backups",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Respaldos del VPS"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="once",
            icon="🗄",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Guarda en este equipo un respaldo de la base y los archivos del VPS, o lo "
                "restaura en él.",
            ),
            axes=[
                AxisDef(
                    "action",
                    [],
                    "buttons",
                    label=QT_TRANSLATE_NOOP("catalog", "Acción"),
                    source=BACKUP_ACTIONS,
                    default="configure",
                    remembered=False,
                    danger={"restore"},
                    requires_env={
                        "now": {"CANONE_DIR", "VPS_IP", backups.PASSWORD_KEY},
                        "restore": {
                            "VPS_IP",
                            "VPS_USER",
                            "VPS_KEY_NAME",
                            backups.PASSWORD_KEY,
                        },
                    },
                    uses_env={
                        "now": {"VPS_SSH_PORT"},
                        "restore": {"VPS_SSH_PORT", "SUDO_PASSWORD"},
                    },
                ),
                AxisDef(
                    "snapshot",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Respaldo"),
                    source=BACKUP_SNAPSHOTS,
                    remembered=False,
                    needs_option=("action", "restore"),
                ),
                AxisDef(
                    "mode",
                    [],
                    "buttons",
                    label=QT_TRANSLATE_NOOP("catalog", "Modo"),
                    source=BACKUP_MODES,
                    default=backups.OFF,
                    remembered=False,
                    needs_option=("action", "configure"),
                ),
                # The one chosen is its watermark, and empty, it stays.
                AxisDef(
                    "folder",
                    [],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Carpeta de los respaldos"),
                    source=BACKUP_FOLDER,
                    remembered=False,
                    needs_option=("action", "configure"),
                ),
            ],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="run_command",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Ejecutar comando"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="once",
            icon="💻",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Corre un comando suelto en el VPS y trae su salida a la pestaña.",
            ),
            axes=[
                AxisDef("command", [""], "field", label=QT_TRANSLATE_NOOP("catalog", "Comando"))
            ],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="ssh_login",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Abrir sesión SSH"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="interactive",
            icon="🔑",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Abre una sesión SSH interactiva contra el VPS, en una terminal del sistema.",
            ),
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="revoke_ssh",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Quitar acceso SSH"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="destructive",
            icon="🔓",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Quita del VPS la clave con la que entra este equipo y borra el par local.",
            ),
            steps=REVOKE_SSH_STEPS,
            stub=True,
        )
    )
    # canone's `uninstall.py` does it, not Consola (ADR-0083). Each
    # level includes the one before; the default is the smallest.
    registry.register(
        Capability(
            id="clean_vps",
            tools=("ssh",),
            name=QT_TRANSLATE_NOOP("catalog", "Vaciar VPS"),
            group=QT_TRANSLATE_NOOP("catalog", "VPS"),
            kind="destructive",
            icon="🧨",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Deshace en el VPS lo que instaló canone, salvo los paquetes.",
            ),
            axes=[
                AxisDef(
                    "level",
                    ["database", "app", "machine"],
                    "scope",
                    label=QT_TRANSLATE_NOOP("catalog", "Nivel"),
                    default="database",
                    labels={
                        "database": QT_TRANSLATE_NOOP("catalog", "Base"),
                        "app": QT_TRANSLATE_NOOP("catalog", "App"),
                        "machine": QT_TRANSLATE_NOOP("catalog", "Máquina"),
                    },
                ),
            ],
            dry_run=True,
            stub=True,
        )
    )

    # --- Runners ---
    #
    # runner.md of canone: a machine of its own takes the jobs of the
    # private repos. «Máquinas de runners», in the brand's tab, chooses
    # one machine of Linux and one of Windows, or none, for every repo;
    # their data are the machine's settings (`LINUX_RUNNER_*`). Each
    # repo chooses its jobs, and its runner follows them (ADR-0118).
    needs = {
        "ssh": {"LINUX_RUNNER_HOST", "LINUX_RUNNER_KEY"},
        "wsl": {"WSL_RUNNER_DISTRO"},
        "windows_ssh": {"WINDOWS_RUNNER_HOST", "WINDOWS_RUNNER_USER", "WINDOWS_RUNNER_KEY"},
    }
    # What each machine reads without requiring it: they have a default.
    # The jobs at a time (`runner.py --jobs`), their memory
    # (`--memory`), where choosing «Linux local» creates its distro
    # and, on Windows, the memory of WSL (ADR-0135).
    reads = {
        "ssh": {
            "LINUX_RUNNER_PORT",
            "LINUX_RUNNER_USER",
            "LINUX_RUNNER_JOBS",
            "LINUX_RUNNER_MEMORY",
        },
        "wsl": {
            "WSL_RUNNER_JOBS",
            "WSL_RUNNER_MEMORY",
            "WSL_RUNNER_DIR",
            *(["WSL_MEMORY"] if HOST.system == "Windows" else []),
        },
        "windows": {"WINDOWS_PC_RUNNER_JOBS", "WINDOWS_PC_RUNNER_MEMORY"},
        "windows_ssh": {"WINDOWS_RUNNER_PORT", "WINDOWS_RUNNER_JOBS", "WINDOWS_RUNNER_MEMORY"},
    }

    def machine_axis(system: str, label: str, source: str) -> AxisDef:
        """Return the axis of a system's machine, marked as it is.

        None checked is none.
        """
        machines = own_runners.SYSTEM_MACHINES[system]
        return AxisDef(
            system,
            [],
            "scope",
            label=label,
            source=source,
            allow_empty=True,
            remembered=False,
            requires_env={value: needs[value] for value in machines if value in needs},
            uses_env={value: reads[value] for value in machines if value in reads},
        )

    def mode_axis(name: str, label: str, source: str, machine: tuple[str, str]) -> AxisDef:
        """Return the axis of when the runners of this PC run."""
        return AxisDef(
            name,
            [],
            "scope",
            label=label,
            source=source,
            remembered=False,
            needs_option=machine,
        )

    registry.register(
        Capability(
            id="runner_jobs",
            tools=("gh", "ssh", "wsl"),
            name=QT_TRANSLATE_NOOP("catalog", "Jobs propios"),
            group=QT_TRANSLATE_NOOP("catalog", "Runners"),
            kind="once",
            icon="🧭",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Elige qué jobs del repo corren en el runner propio y cuáles en GitHub.",
            ),
            axes=[
                AxisDef(
                    "ci",
                    [],
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "CI"),
                    source=RUNNER_CI_JOBS,
                    checked_by_default=False,
                    allow_empty=True,
                    remembered=False,
                ),
                AxisDef(
                    "release",
                    [],
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "Release"),
                    source=RUNNER_RELEASE_JOBS,
                    checked_by_default=False,
                    allow_empty=True,
                    remembered=False,
                ),
            ],
            stub=True,
        )
    )

    # The machine of each system, for every repo: only in the brand's
    # tab. Each system marked in the machine it has; changing it moves
    # the runners, and unchecking it takes them off and passes their
    # jobs to GitHub (`runners.runner_machines`). Under a machine that
    # is this PC, when its runners run (`services/own_runners.py`).
    registry.register(
        Capability(
            id="runner_machines",
            tools=("gh", "ssh", "wsl"),
            name=QT_TRANSLATE_NOOP("catalog", "Máquinas de runners"),
            group=QT_TRANSLATE_NOOP("catalog", "Runners"),
            kind="once",
            icon="🛠",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Elige qué máquinas corren los runners de todos los repos, y cuándo.",
            ),
            axes=[
                machine_axis("linux", QT_TRANSLATE_NOOP("catalog", "Linux"), RUNNER_LINUX),
                mode_axis(
                    "linux_mode",
                    QT_TRANSLATE_NOOP("catalog", "Runners de Linux local"),
                    PC_RUNNERS_WSL,
                    ("linux", "wsl"),
                ),
                machine_axis("windows", QT_TRANSLATE_NOOP("catalog", "Windows"), RUNNER_WINDOWS),
                *(
                    [
                        mode_axis(
                            "windows_mode",
                            QT_TRANSLATE_NOOP("catalog", "Runners de Windows local"),
                            PC_RUNNERS_WINDOWS,
                            ("windows", "windows"),
                        )
                    ]
                    if HOST.system == "Windows"
                    else []
                ),
                # Enabled while a system keeps its machine: one that
                # changes is prepared anyway (`runners._move`).
                replace(
                    _box("again", QT_TRANSLATE_NOOP("catalog", "Preparar de nuevo")),
                    enabled_if=KEPT_MACHINE,
                ),
                # Only on Windows: the memory of WSL is written with
                # «Linux local», and WSL reads it on its next start
                # (ADR-0135). Not remembered: checked once, the next run
                # would shut WSL down again.
                *(
                    [
                        replace(
                            _box(
                                "restart",
                                QT_TRANSLATE_NOOP(
                                    "catalog", "Reiniciar WSL (apaga todas sus distros)"
                                ),
                            ),
                            enabled_if=LOCAL_LINUX,
                            remembered=False,
                        )
                    ]
                    if HOST.system == "Windows"
                    else []
                ),
                # Enabled while the distro exists and Linux is on
                # another machine, or on none (`runners.drop_machine`).
                replace(
                    _box(
                        "drop",
                        QT_TRANSLATE_NOOP("catalog", "Borrar distro de runners"),
                        danger=True,
                    ),
                    enabled_if=DISTRO_LEFT,
                ),
            ],
            plan=RUNNER_PLAN,
            stub=True,
        )
    )

    # The machines of the runners by SSH and GitHub's queue, with no
    # repo: what each machine has, and what waits for a runner.
    registry.register(
        Capability(
            id="runners_status",
            tools=("gh", "ssh"),
            name=QT_TRANSLATE_NOOP("catalog", "Estado de runners"),
            group=QT_TRANSLATE_NOOP("catalog", "Runners"),
            kind="once",
            icon="📋",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Dice cómo está cada máquina de runners, qué runners tiene y qué jobs esperan.",
            ),
            stub=True,
        )
    )
    # The runs of the account that run, on any runner, those that wait
    # for one, and those that failed: any list may be empty. A job that
    # waits for a slot of its machine already runs for GitHub, so the
    # first two are ordered. Each list is on with the actions it admits
    # (`RUN_LISTS`). It starts on what breaks nothing.
    registry.register(
        Capability(
            id="manage_runs",
            any_of=("running", "queued", "failed"),
            tools=("gh",),
            name=QT_TRANSLATE_NOOP("catalog", "Gestionar jobs"),
            group=QT_TRANSLATE_NOOP("catalog", "Runners"),
            kind="once",
            icon="🚦",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Ordena, cancela, repite o abre en GitHub los jobs de todos los repos.",
            ),
            axes=[
                AxisDef(
                    "action",
                    ["first", "cancel", "rerun", "log", "open"],
                    "buttons",
                    label=QT_TRANSLATE_NOOP("catalog", "Acción"),
                    default="first",
                    danger={"cancel"},
                    labels={
                        "first": QT_TRANSLATE_NOOP("catalog", "Correr antes que los demás"),
                        "cancel": QT_TRANSLATE_NOOP("catalog", "Cancelar"),
                        "rerun": QT_TRANSLATE_NOOP("catalog", "Volver a correr lo que falló"),
                        "log": QT_TRANSLATE_NOOP("catalog", "Ver el log de lo que falló"),
                        "open": QT_TRANSLATE_NOOP("catalog", "Abrir en GitHub"),
                    },
                    remembered=False,
                ),
                *(
                    AxisDef(
                        name,
                        [],
                        "checks",
                        select="many",
                        label=label,
                        source=source,
                        checked_by_default=False,
                        allow_empty=True,
                        remembered=False,
                        needs_option=("action", ""),
                    )
                    for name, label, source in (
                        ("running", QT_TRANSLATE_NOOP("catalog", "Corriendo"), RUNNING_RUNS),
                        ("queued", QT_TRANSLATE_NOOP("catalog", "En espera"), QUEUED_RUNS),
                        ("failed", QT_TRANSLATE_NOOP("catalog", "Con fallas"), FAILED_RUNS),
                    )
                ),
            ],
            stub=True,
        )
    )

    # --- Testing ---
    #
    # The testing machine (`pruebas.md` of canone): one button, whose
    # action creates it and brings it up to date, returns it to the
    # copy or deletes it (ADR-0160). It starts on what loses nothing.
    registry.register(
        Capability(
            id="manage_test_distro",
            tools=("wsl",),
            name=QT_TRANSLATE_NOOP("catalog", "Distro de pruebas"),
            group=QT_TRANSLATE_NOOP("catalog", "Pruebas"),
            kind="once",
            icon="🧪",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Prepara la distro de pruebas, la restaura desde su copia o la borra.",
            ),
            axes=[
                # «Restaurar» is off with no copy (`queried_marks`).
                AxisDef(
                    "action",
                    [],
                    "buttons",
                    label=QT_TRANSLATE_NOOP("catalog", "Acción"),
                    source=TEST_ACTIONS,
                    default="prepare",
                    danger={"restore", "drop"},
                    remembered=False,
                    requires_env={"prepare": {"CANONE_DIR"}},
                    uses_env={"prepare": {"WSL_MEMORY"}} if HOST.system == "Windows" else {},
                ),
                replace(
                    _box(
                        "copy",
                        QT_TRANSLATE_NOOP("catalog", "Crear copia para restauración"),
                        default=True,
                    ),
                    needs_option=("action", "prepare"),
                ),
                # Only WSL's disk grows and does not shrink.
                *(
                    [
                        replace(
                            _box(
                                "compact",
                                QT_TRANSLATE_NOOP(
                                    "catalog", "Compactar disco (apaga WSL un momento)"
                                ),
                            ),
                            needs_option=("action", "prepare"),
                        )
                    ]
                    if HOST.system == "Windows"
                    else []
                ),
            ],
            stub=True,
        )
    )

    registry.register(
        Capability(
            id="sample_server",
            tools=("wsl",),
            name=QT_TRANSLATE_NOOP("catalog", "Servidor de ejemplo"),
            group=QT_TRANSLATE_NOOP("catalog", "Pruebas"),
            kind="live",
            alone=True,
            icon="📡",
            view="web",
            requires_repo=targets.SAMPLE_SERVER,
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Levanta el servidor del repo con sus datos de ejemplo, y lo borra al detenerlo.",
            ),
            axes=[
                _box(
                    "push",
                    QT_TRANSLATE_NOOP("catalog", "Mandar notificaciones de verdad"),
                    default=False,
                ),
            ],
            stub=True,
        )
    )

    # --- Emulators ---
    #
    # The four buttons belong to the machine, not the repo: an AVD
    # serves any project, like the SDK. Installing the virtual machine,
    # creating the AVD and starting it are three buttons, because each
    # has its own catalog of options: a step with options of its own no
    # longer fits in a checkbox (ADR-0027).
    registry.register(
        Capability(
            id="install_system_image",
            tools=("java", "android"),
            name=QT_TRANSLATE_NOOP("catalog", "Instalar imagen de sistema"),
            group=QT_TRANSLATE_NOOP("catalog", "Emuladores"),
            kind="once",
            icon="💿",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Descarga del SDK la imagen de sistema sobre la que corre un AVD.",
            ),
            axes=[
                AxisDef(
                    "image",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Máquina virtual"),
                    source=ANDROID_IMAGES,
                    facets=_IMAGE_FACETS,
                )
            ],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="create_avd",
            tools=("android",),
            name=QT_TRANSLATE_NOOP("catalog", "Crear AVD"),
            group=QT_TRANSLATE_NOOP("catalog", "Emuladores"),
            kind="once",
            icon="🧱",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Crea un dispositivo virtual con un modelo del catálogo del SDK.",
            ),
            axes=[
                # No `facets`, unlike «Instalar máquina»: here the list
                # is what is downloaded, almost always one or two.
                # Splitting two entries in three lists saves no reading
                # and suggests a catalog behind: the control's shape
                # would say something false about how many options there
                # are.
                AxisDef(
                    "image",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Máquina virtual (instaladas)"),
                    source=ANDROID_IMAGES_INSTALLED,
                ),
                AxisDef(
                    "device",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Dispositivo"),
                    source=ANDROID_DEVICES,
                ),
            ],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="launch_emulator",
            tools=("android",),
            name=QT_TRANSLATE_NOOP("catalog", "Abrir emulador"),
            group=QT_TRANSLATE_NOOP("catalog", "Emuladores"),
            kind="live",
            icon="📲",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Arranca uno de los AVD creados y sigue su salida hasta que se cierra.",
            ),
            axes=[
                AxisDef(
                    "avd",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "AVD"),
                    source=ANDROID_AVDS,
                ),
                _box(
                    "wipe",
                    QT_TRANSLATE_NOOP("catalog", "Borrar datos al arrancar"),
                    value="wipe_data",
                    danger=True,
                ),
                # Closing the tab still closes it (ADR-0111).
                _box("keep", QT_TRANSLATE_NOOP("catalog", "Seguir abierto al cerrar Consola")),
                # As administrator or root, and it works after
                # restarting or signing in again (ADR-0110).
                _box("accelerate", QT_TRANSLATE_NOOP("catalog", "Activar aceleración si falta")),
                # The three flags truly written. A yes or no choice,
                # which is exactly a checkbox. The flag's name IS the
                # value: so no translating table is needed, and
                # `services/tasks/emulators.py` adds them as they are.
                AxisDef(
                    "boot_flags",
                    ["-no-snapshot-load", "-no-snapshot-save", "-no-window"],
                    "checks",
                    select="many",
                    checked_by_default=False,
                    allow_empty=True,
                    label=QT_TRANSLATE_NOOP("catalog", "Opciones de arranque"),
                    labels={
                        "-no-snapshot-load": QT_TRANSLATE_NOOP(
                            "catalog", "Arranque en frío (ignora el snapshot)"
                        ),
                        "-no-snapshot-save": QT_TRANSLATE_NOOP(
                            "catalog", "No guardar el snapshot al cerrar"
                        ),
                        "-no-window": QT_TRANSLATE_NOOP(
                            "catalog", "Sin ventana (headless, solo adb)"
                        ),
                    },
                ),
                # Rendering is exclusive, not a checkbox: asking for
                # host and software at once means nothing.
                AxisDef(
                    "gpu",
                    ["host", "software"],
                    "scope",
                    label=QT_TRANSLATE_NOOP("catalog", "GPU"),
                    labels={
                        "host": QT_TRANSLATE_NOOP("catalog", "Host (GPU real)"),
                        "software": QT_TRANSLATE_NOOP("catalog", "Software (swiftshader)"),
                    },
                ),
                # What is left of the command line, for a flag not above
                # (`-memory 4096`, `-http-proxy ...`). It adds to the
                # checkboxes and `services/android.py`'s usual flags
                # (`-no-boot-anim`, `-netdelay none`) instead of
                # replacing them. One line because it is a command line:
                # it splits in tokens as a shell would, and `-memory
                # 4096` is two.
                AxisDef(
                    "flags",
                    [""],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Flags extra del emulador"),
                ),
            ],
            live_state=ANDROID_RUNNING,
            stub=True,
        )
    )
    # The log stays in a file after the tab closes, and also after
    # Consola closes (ADR-0115).
    registry.register(
        Capability(
            id="view_emulator_log",
            tools=("android",),
            name=QT_TRANSLATE_NOOP("catalog", "Ver log del emulador"),
            group=QT_TRANSLATE_NOOP("catalog", "Emuladores"),
            kind="live",
            icon="📜",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Muestra el log del emulador elegido y lo sigue mientras corre.",
            ),
            axes=[
                AxisDef(
                    "avd",
                    [],
                    "buttons",
                    label=QT_TRANSLATE_NOOP("catalog", "AVD"),
                    source=EMULATOR_LOG_AVDS,
                ),
                AxisDef(
                    "log",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Log"),
                    source=EMULATOR_LOGS,
                    follows_newest=True,
                    needs_option=("avd", ""),
                ),
            ],
            stub=True,
        )
    )
    # Hidden atomic capabilities.
    #
    # Stopping is no rail button: closing the emulator's tab stops it,
    # and for orphans, an emulator from an earlier session or started
    # from Android Studio, there is the panel's status header ✕, where
    # they show. It stays a capability because the runner runs it like
    # any other, with its log in the console.
    registry.register(
        Capability(
            id="stop_emulator",
            tools=("android",),
            name=QT_TRANSLATE_NOOP("catalog", "Apagar emulador"),
            group=QT_TRANSLATE_NOOP("catalog", "Emuladores"),
            kind="once",
            icon="⏹",
            scope="machine",
            description=QT_TRANSLATE_NOOP("catalog", "Apaga por adb el emulador indicado."),
            # No panel draws for this capability, but the axis is
            # declared anyway: it is the only way the serial the ✕
            # passes reaches the function. The declaration is the
            # contract, whether or not anyone drew it.
            axes=[
                AxisDef(
                    "serial",
                    [],
                    "pick",
                    label=QT_TRANSLATE_NOOP("catalog", "Emulador"),
                    source=ANDROID_RUNNING,
                )
            ],
            hidden=True,
            stub=True,
        )
    )
    # One cleaning button for the two things taking disk: the AVD weighs
    # hundreds of MB and the virtual machine several GB. Deleting one is
    # checking a box, not another button (ADR-0004).
    registry.register(
        Capability(
            id="purge_emulators",
            tools=("android",),
            name=QT_TRANSLATE_NOOP("catalog", "Borrar AVDs e imágenes"),
            group=QT_TRANSLATE_NOOP("catalog", "Emuladores"),
            kind="destructive",
            icon="🗑️",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Borra los AVD y las imágenes de sistema marcados.",
            ),
            axes=[
                AxisDef(
                    "avds",
                    [],
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "AVD"),
                    source=ANDROID_AVDS,
                    checked_by_default=False,
                    allow_empty=True,
                ),
                AxisDef(
                    "images",
                    [],
                    "checks",
                    select="many",
                    label=QT_TRANSLATE_NOOP("catalog", "Máquinas virtuales"),
                    source=ANDROID_IMAGES_INSTALLED,
                    checked_by_default=False,
                    allow_empty=True,
                ),
            ],
            dry_run=True,
            stub=True,
        )
    )

    # --- this machine ---
    #
    # Everything a developer's machine has, with canone's program: no
    # other button installs a tool (ADR-0163). Each box says how the
    # tool is now, and what is right cannot be checked. On a NixOS it
    # also runs with none, for what changed in its configuration
    # (ADR-0167).
    registry.register(
        Capability(
            id="prepare_machine",
            tools=(
                "git",
                "gh",
                "python",
                "pnpm",
                "ssh",
                "postgres",
                "wsl",
                "java",
                "android",
                "flutter",
            ),
            name=QT_TRANSLATE_NOOP("catalog", "Preparar este equipo"),
            group=QT_TRANSLATE_NOOP("catalog", "Equipo"),
            kind="once",
            icon="🧰",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Instala en este equipo las herramientas que faltan, en la versión de canone.",
            ),
            axes=[
                AxisDef(
                    "tools",
                    [],
                    "checks",
                    select="many",
                    source=MACHINE_TOOLS,
                    allow_empty=HOST.system != "Windows",
                    remembered=False,
                    label=QT_TRANSLATE_NOOP("catalog", "Herramientas"),
                ),
                AxisDef(
                    "android_dir",
                    [workstation.android_default()],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Carpeta del SDK de Android"),
                ),
                AxisDef(
                    "flutter_dir",
                    [workstation.flutter_default()],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Carpeta de Flutter"),
                ),
            ],
            stub=True,
        )
    )

    # Only Windows limits what programs ask for together to the RAM plus
    # the page files (`services/page_file.py`).
    if HOST.system == "Windows":
        registry.register(
            Capability(
                id="set_page_file",
                name=QT_TRANSLATE_NOOP("catalog", "Paginación de Windows"),
                group=QT_TRANSLATE_NOOP("catalog", "Equipo"),
                kind="once",
                icon="📈",
                scope="machine",
                description=QT_TRANSLATE_NOOP(
                    "catalog",
                    "Pone la paginación también en otros discos, o vuelve a la automática.",
                ),
                axes=[
                    AxisDef(
                        "action",
                        ["add", "automatic"],
                        "buttons",
                        label=QT_TRANSLATE_NOOP("catalog", "Acción"),
                        labels={
                            "add": QT_TRANSLATE_NOOP("catalog", "También en otros discos"),
                            "automatic": QT_TRANSLATE_NOOP("catalog", "Volver a la automática"),
                        },
                        default="add",
                        remembered=False,
                    ),
                    # Each box says the size recommended: the space of
                    # each disk is in the bar.
                    AxisDef(
                        "drives",
                        [],
                        "checks",
                        select="many",
                        label=QT_TRANSLATE_NOOP("catalog", "Discos"),
                        source=PAGE_FILE_DRIVES,
                        checked_by_default=False,
                        remembered=False,
                        needs_option=("action", "add"),
                    ),
                    AxisDef("sizes", [], "fields", source=PAGE_FILE_SIZES, required=True),
                ],
                stub=True,
            )
        )

    # --- Consola ---
    #
    # What Consola keeps on this machine, to take it away before
    # formatting (`tasks/consola.py`). The last group: it is used
    # seldom, and it is of the app, not of a tool.
    registry.register(
        Capability(
            id="export_settings",
            name=QT_TRANSLATE_NOOP("catalog", "Exportar configuración"),
            group=QT_TRANSLATE_NOOP("catalog", "Configuración"),
            kind="once",
            icon="📤",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Copia a un archivo lo que Consola guarda en este equipo.",
            ),
            axes=[
                AxisDef(
                    "folder",
                    [""],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Carpeta destino"),
                    required=True,
                ),
            ],
            stub=True,
        )
    )
    registry.register(
        Capability(
            id="import_settings",
            name=QT_TRANSLATE_NOOP("catalog", "Importar configuración"),
            group=QT_TRANSLATE_NOOP("catalog", "Configuración"),
            kind="destructive",
            icon="📥",
            scope="machine",
            description=QT_TRANSLATE_NOOP(
                "catalog",
                "Reemplaza lo que Consola guarda en este equipo por un archivo exportado.",
            ),
            axes=[
                AxisDef(
                    "file",
                    [""],
                    "field",
                    label=QT_TRANSLATE_NOOP("catalog", "Archivo"),
                    required=True,
                ),
            ],
            stub=True,
        )
    )
    # The declarations above keep their source texts: they also build on
    # import, before the translator exists.
    for cap in registry.get_all():
        registry.register(_translated(cap))


def _translated(cap: Capability) -> Capability:
    """Return the capability with its texts in the interface language.

    `group` stays as declared: it keys `GROUP_ICONS` and the order of
    the menu, which translates it when showing it.
    """

    def text(source: str) -> str:
        return QCoreApplication.translate("catalog", source)

    axes = [
        replace(
            axis,
            label=text(axis.label),
            labels={value: text(label) for value, label in axis.labels.items()},
            facets=tuple(replace(facet, label=text(facet.label)) for facet in axis.facets),
        )
        for axis in cap.axes
    ]
    steps = [replace(step, label=text(step.label)) for step in cap.steps]
    return replace(
        cap, name=text(cap.name), description=text(cap.description), axes=axes, steps=steps
    )
