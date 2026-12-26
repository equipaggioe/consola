"""What Consola passes to canone's programs (ADR-0059).

canone fixes each program by its interface: `install.py` by its
arguments, `credentials.py` by the lines it reads from stdin,
`deploy.py` by the tag and the release's file names, `packages.py` by
the options it shares with `install.py` (ADR-0131 of canone). The swap
the machine needs before `install.py` is left to whoever prepares it.
All that is built here from `config.env` and the repo, with no effects
but asking `packages.py --list`: it can be tested without a VPS.
"""

from __future__ import annotations

import ast
import base64
import json
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from PySide6.QtCore import QCoreApplication

from app.services import envfile, fields, issued, process, toolchain
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.language import QT_TRANSLATE_NOOP
from app.services.registry import Marks
from app.services.settings import get_setting, names

# The web pieces `install.py --without` leaves out, by their folder.
SURFACES = ("web", "panel", "landing")
# The path of each web piece on the app's domain, its `paths.base`; the
# landing goes at the root, without one (ADR-0262 of canone).
BASES = {"web": "/web", "panel": "/panel"}
# The folder a piece's skeleton goes in when none is written: the first
# place repositorio.md of canone gives its kind («Crear esqueleto»).
SKELETON_FOLDERS = {"sveltekit": "web", "qt": "desktop", "flet": "mobile", "flutter": "mobile"}
# The tasks of the server, `python -m app.tasks <task>`. A server
# without `sweep` keeps no files of its users, and installs without
# its timer; `TIMERS` gives the others their calendar,
# `BROWSER_TIMERS` that of those that drive Chromium (ADR-0172 of
# canone), and `WORKERS` names those that run without end (ADR-0251 of
# canone).
TASKS = Path("src") / "app" / "tasks.py"
RELEASE = Path(".github") / "workflows" / "release.yml"
# The browser features the app uses, one per line (ADR-0136 of canone).
PERMISSIONS = Path("permissions")
# The constant of the server's config.py with the megabytes of its
# largest upload (despliegue.md of canone, «Caddy»).
UPLOAD = "UPLOAD_MB"
_DESKTOP = re.compile(r"^\s+archivo: desktop-(linux|windows|macos)\.", re.M)
# Each app of mobile/ that the release brings as its universal APK
# (despliegue.md of canone, «Versiones»).
_MOBILE = re.compile(r'gh release upload "\$GITHUB_REF_NAME" (mobile(?:-[a-z]+)?)\.apk')
# Each app of Flutter that the release builds for the web, as a PWA at
# its route (despliegue.md of canone, «Caddy»): a step of release.yml
# with `flutter build web --base-href /<name>/` and its working
# directory.
_STEP = re.compile(r"\n\s+- ")
_BASE_HREF = re.compile(r"flutter build web\b[^\n]*?--base-href /([a-z][a-z0-9-]*)/")
_WORKING_DIRECTORY = re.compile(r"^\s+working-directory: (mobile(?:-[a-z]+)?)\s*$", re.M)
# Each piece in Java that release.yml builds with canone's
# `scripts/java.py` (java.md of canone).
_JAVA = re.compile(r"scripts/java\.py ([a-z][a-z0-9-]*) ")
_GITHUB = re.compile(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$")
# A tag `deploy.py` deploys (despliegue.md of canone, «Versiones»).
_TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")
PARTS = ("major", "minor", "patch")
# The state, in a line of its own of the README (repositorio.md of
# canone).
_STATE = re.compile(r"^Estado: (en desarrollo|en producción)$", re.M)
DEVELOPMENT = "en desarrollo"
# What `database.py` receives (despliegue.md of canone, «PostgreSQL»).
DATABASE_COMMANDS = ("empty", "migrate", "seed", "seed --mock")


def infra_dir(config: Config) -> Path:
    """Return `plantilla/infra/` of the local canone copy.

    See `CANONE_DIR`.
    """
    folder = Path(config.require("CANONE_DIR")) / "plantilla" / "infra"
    if not (folder / "install.py").is_file():
        raise TaskError(
            QCoreApplication.translate(
                "canone",
                "No hay install.py en {0}: «Carpeta de canone» tiene que ser "
                "la carpeta de canone.",
            ).format(folder)
        )
    return folder


def flutter_version(config: Config) -> str:
    """Return the version of Flutter of `stack.md` of canone.

    Its row in the block «Flutter»: `| Flutter | 3.50.1 | — |`.
    """
    stack = Path(config.require("CANONE_DIR")) / "stack.md"
    found = _FLUTTER.search(stack.read_text(encoding="utf-8")) if stack.is_file() else None
    if found is None:
        raise TaskError(
            QCoreApplication.translate(
                "canone",
                "No hay versión de Flutter en {0}: «Carpeta de canone» tiene que ser "
                "la carpeta de canone.",
            ).format(stack)
        )
    return found.group(1)


_FLUTTER = re.compile(r"^\| Flutter \| (\d+\.\d+\.\d+) \|", re.M)


def script(config: Config, name: str) -> Path:
    """Return a program of `scripts/` of the local canone copy.

    See `CANONE_DIR`.
    """
    program = Path(config.require("CANONE_DIR")) / "scripts" / name
    if not program.is_file():
        raise TaskError(
            QCoreApplication.translate(
                "canone",
                "No hay {0}: «Carpeta de canone» tiene que ser la carpeta de canone.",
            ).format(program)
        )
    return program


def template(config: Config) -> Path:
    """`plantilla/` of the local copy of canone.

    See `CANONE_DIR`.
    """
    folder = Path(config.require("CANONE_DIR")) / "plantilla"
    if not (folder / "qt" / "pyproject.toml").is_file():
        raise TaskError(
            QCoreApplication.translate(
                "canone",
                "No hay qt/pyproject.toml en {0}: «Carpeta de canone» tiene que ser "
                "la carpeta de canone.",
            ).format(folder)
        )
    return folder


def spa_template(config: Config) -> Path:
    """`plantilla/sveltekit/` of the local copy of canone.

    See `CANONE_DIR`.
    """
    folder = Path(config.require("CANONE_DIR")) / "plantilla" / "sveltekit"
    if not (folder / "vite.config.ts").is_file():
        raise TaskError(
            QCoreApplication.translate(
                "canone",
                "No hay vite.config.ts en {0}: «Carpeta de canone» tiene que ser "
                "la carpeta de canone.",
            ).format(folder)
        )
    return folder


def origin(root: Path) -> tuple[str, str]:
    """Return the repo's GitHub owner and name, from its origin remote.

    The name is canone's `<app>`: it names the account, the database,
    the units and the VPS's folders.
    """
    url = process.capture(["git", "remote", "get-url", "origin"], cwd=root)
    found = _GITHUB.search(url.strip())
    if found is None:
        raise TaskError(
            QCoreApplication.translate("canone", "origin no es un repo de GitHub: {0}").format(url)
        )
    return found.group(1), found.group(2)


def state(root: Path) -> str:
    """Return the state the repo's README declares.

    It is the only place it is declared: «Configurar VPS» marks the
    machine for development by it, and Consola does not empty a database
    whose repo is in production. A README that does not declare it
    stops: no state is assumed.
    """
    readme = root / "README.md"
    found = _STATE.search(readme.read_text(encoding="utf-8")) if readme.is_file() else None
    if found is None:
        raise TaskError(
            QCoreApplication.translate(
                "canone",
                "{0} no declara su estado: falta una línea «Estado: en desarrollo» o "
                "«Estado: en producción».",
            ).format(readme)
        )
    return found.group(1)


def database_command(app: str, command: str) -> str:
    """Return `database.py` with a command; `install.py` installs it."""
    if command not in DATABASE_COMMANDS:
        raise TaskError(
            QCoreApplication.translate("canone", "database.py no tiene el comando {0!r}.").format(
                command
            )
        )
    return f"/usr/local/sbin/{app}-database {command}"


def calls(root: Path, config: Config) -> bool:
    """Return whether the app relays calls: `install.py --turn`.

    The repo says so in its code: an app with calls reads `turn_secret`,
    which `install.py` writes only with `--turn`, and canone makes every
    `Settings` field required (ADR-0085).
    """
    return fields.TURN in fields.settings_fields(root / config.get("SERVER_DIR"))


def mail_host(root: Path, config: Config) -> str | None:
    """Return the host of `install.py --mail`, or None without it.

    The repo says so in its code: the app that delivers email reads
    `mail_secret`, which `install.py` writes only with `--mail`. Postfix
    answers as the host and receives for it, the domain the app sends
    its notices to: `EMAIL_BOUNCE_DOMAIN` (despliegue.md of canone,
    «Correo»).
    """
    if fields.MAIL not in fields.settings_fields(root / config.get("SERVER_DIR")):
        return None
    return config.require("EMAIL_BOUNCE_DOMAIN")


# The `<app>` of Equipaggio, canone's instrument (README of canone,
# «Instrumentos»): its machine is the one that receives the journal.
EQUIPAGGIO = "equipaggio"


def central(app: str) -> bool:
    """Return whether the machine receives the journal: `--central`.

    Only the machine of Equipaggio, and it sends none: without `--logs`
    («Registros» of canone's despliegue.md). It is not chosen: it is
    the repo, by its `<app>` (`origin`).
    """
    return app == EQUIPAGGIO


def package_args(root: Path, config: Config, app: str) -> list[str]:
    """Return the options of `packages.py`.

    Those of `install.py` that add a package, with the same names.
    `app` is canone's `<app>` (`origin`).
    """
    args: list[str] = []
    for extension in envfile.split_list(config.get("DB_EXTENSIONS")):
        args += ["--extension", extension]
    if calls(root, config):
        args.append("--turn")
    host = mail_host(root, config)
    if host is not None:
        args += ["--mail", host]
    if central(app):
        args.append("--central")
    elif _logs(config):
        args.append("--logs")
    for piece in java_pieces(root):
        args += ["--java", piece]
    server = root / config.get("SERVER_DIR")
    # A repo without the tasks of canone has no task that drives
    # Chromium; `install_args` stops on it.
    if (server / TASKS).is_file():
        for task, calendar in browsers(server):
            args += ["--browser", f"{task}={calendar}"]
    return args


def packages(root: Path, config: Config, app: str) -> list[str]:
    """Return the packages `packages.py` installs for this repo.

    It asks `packages.py --list` of the local canone copy, with the
    local Python: the list lives only in canone (despliegue.md of
    canone, «Máquina»; ADR-0131 of canone).
    """
    return _listed(config, package_args(root, config, app))


def installable(config: Config) -> list[str]:
    """Return every package `packages.py` can install (`--all`)."""
    return _listed(config, ["--all"])


def _listed(config: Config, options: list[str]) -> list[str]:
    """Return what `packages.py --list` prints with those options."""
    program = infra_dir(config) / "packages.py"
    if not program.is_file():
        raise TaskError(
            QCoreApplication.translate(
                "canone", "No hay packages.py en {0}: actualiza la copia de canone."
            ).format(program.parent)
        )
    argv = [*toolchain.python_cmd(), str(program), "--list", *options]
    return process.capture(argv, timeout=30).split()


def published(variables: Mapping[str, str], piece: str, platform: str) -> bool:
    """Return whether the repo publishes `piece` on `platform`.

    Its GitHub variable `RELEASE_<PIEZA>_<PLATAFORMA>` says `true`
    (transversal.md of canone, «Distribución»): `release.yml` builds a
    piece only then, and `deploy.py` would wait for an installable the
    release does not bring.
    """
    return variables.get(f"RELEASE_{piece.upper().replace('-', '_')}_{platform}") == "true"


# repositorio.md of canone, «CI»: each job reads its runs-on from
# RUNNER_<JOB>, and the desktop matrix of release.yml takes the runner
# of each system from RUNNER_DESKTOP_<SISTEMA>.
CI = Path(".github") / "workflows" / "ci.yml"
_JOB = re.compile(r"^  ([\w-]+):\s*$")
_RUNS_ON = re.compile(r"^    runs-on:\s*(.+?)\s*$")
_NAME = re.compile(r"^    name:\s*(.+?)\s*$")
_FROM_VARIABLE = re.compile(r"^\$\{\{ fromJSON\(vars\.(RUNNER_\w+)\) \}\}$")
MATRIX = "${{ matrix.os }}"
# What only macOS builds, as `verificar.py` of canone finds it.
_MACOS = re.compile(r"flutter build (?:ios|ipa)|flet build (?:ipa|macos)")
SYSTEMS = ("LINUX", "WINDOWS", "MACOS")
# The values canone accepts, as GitHub stores them: a machine of
# GitHub, or a runner of its own.
RUNNERS = {
    "linux": ('"ubuntu-latest"', '["self-hosted", "linux"]'),
    "windows": ('"windows-latest"', '["self-hosted", "windows"]'),
    "macos": ('"macos-latest"', '["self-hosted", "macos"]'),
}
SYSTEM_NAMES = {
    "linux": QT_TRANSLATE_NOOP("canone", "Linux"),
    "windows": QT_TRANSLATE_NOOP("canone", "Windows"),
    "macos": QT_TRANSLATE_NOOP("canone", "macOS"),
}
# What each job of canone's workflows does, by its variable: a box
# reads by it and not by the variable (12_interfaz.md, §5). The desktop
# matrix has one variable per system, for the installers of `desktop`
# and `flet-desktop`.
JOB_NAMES = {
    "RUNNER_CANONE": QT_TRANSLATE_NOOP("canone", "Comprobación de canone"),
    "RUNNER_SERVER": QT_TRANSLATE_NOOP("canone", "Servidor"),
    "RUNNER_DESKTOP": QT_TRANSLATE_NOOP("canone", "Escritorio"),
    "RUNNER_FLET": QT_TRANSLATE_NOOP("canone", "Flet"),
    "RUNNER_WEB": QT_TRANSLATE_NOOP("canone", "Web"),
    "RUNNER_FLUTTER": QT_TRANSLATE_NOOP("canone", "Flutter"),
    "RUNNER_IOS": QT_TRANSLATE_NOOP("canone", "iOS"),
    "RUNNER_ANDROID": QT_TRANSLATE_NOOP("canone", "Android"),
    "RUNNER_ARTIFACT": QT_TRANSLATE_NOOP("canone", "Artefacto del servidor"),
    "RUNNER_SYSTEMS": QT_TRANSLATE_NOOP("canone", "Sistemas que se publican"),
    "RUNNER_DESKTOP_LINUX": QT_TRANSLATE_NOOP("canone", "Instaladores de escritorio"),
    "RUNNER_DESKTOP_WINDOWS": QT_TRANSLATE_NOOP("canone", "Instaladores de escritorio"),
    "RUNNER_DESKTOP_MACOS": QT_TRANSLATE_NOOP("canone", "Instaladores de escritorio"),
    "RUNNER_MOBILE": QT_TRANSLATE_NOOP("canone", "App móvil, Android"),
    "RUNNER_MOBILE_IOS": QT_TRANSLATE_NOOP("canone", "App móvil, iOS"),
    "RUNNER_FLET_MOBILE": QT_TRANSLATE_NOOP("canone", "App móvil de Flet, Android"),
    "RUNNER_FLET_IOS": QT_TRANSLATE_NOOP("canone", "App móvil de Flet, iOS"),
    "RUNNER_CHECKSUMS": QT_TRANSLATE_NOOP("canone", "Sumas de verificación"),
}


def job_name(variable: str, jobs: Sequence[str] = ()) -> str:
    """Return what the jobs of a RUNNER_ variable do: «Android».

    A job of canone reads by `JOB_NAMES`. One the repo adds reads by
    its `name:` in the workflow, or by its key if it has none
    (`runner_variables`); with no workflow at hand, by its variable.
    """
    name = JOB_NAMES.get(variable)
    if name:
        return QCoreApplication.translate("canone", name)
    return ", ".join(dict.fromkeys(job.rsplit(" (", 1)[0] for job in jobs)) or variable


def _workflow_jobs(root: Path) -> list[tuple[str, dict[str, str]]]:
    """Return each job of ci.yml and release.yml with its workflow.

    A job is its `key`, its `runs_on` and its `name`, if it has one with
    no expression, in any order, and its `system` if only macOS builds
    it.
    """
    found: list[tuple[str, dict[str, str]]] = []
    for workflow in (CI, RELEASE):
        path = root / workflow
        if not path.is_file():
            continue
        jobs: list[dict[str, str]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if named := _JOB.match(line):
                jobs.append({"key": named[1]})
            elif jobs and (runs_on := _RUNS_ON.match(line)):
                jobs[-1]["runs_on"] = runs_on[1]
            elif jobs and (title := _NAME.match(line)) and "${{" not in title[1]:
                jobs[-1]["name"] = title[1].strip("'\"")
            elif jobs and _MACOS.search(line):
                jobs[-1]["system"] = "macos"
        found += [(workflow.name, job) for job in jobs]
    return found


def runner_variables(root: Path) -> dict[str, list[str]]:
    """Return each RUNNER_ variable of the workflows, with its jobs.

    A job is `<key> (<workflow>)`, or `<name> (<workflow>)` if it has a
    `name:` with no expression; two jobs with one key in `ci.yml` and
    `release.yml` share the variable. The desktop matrix gives one
    variable per system, `<job> <system> (release.yml)`.
    """
    found: dict[str, list[str]] = {}
    for workflow, job in _workflow_jobs(root):
        runs_on = job.get("runs_on", "")
        if runs_on == MATRIX:
            for system in SYSTEMS:
                found.setdefault(f"RUNNER_DESKTOP_{system}", []).append(
                    f"{job['key']} {system.lower()} ({workflow})"
                )
        elif variable := _FROM_VARIABLE.match(runs_on):
            name = job.get("name", job["key"])
            found.setdefault(variable[1], []).append(f"{name} ({workflow})")
    return found


def job_systems(root: Path) -> dict[str, str]:
    """Return the system each RUNNER_ variable of the workflows needs.

    It is that of a variable GitHub does not have yet: one that exists
    says its own (`runner_system`). The desktop matrix names it, a job
    that builds for iOS or macOS needs macOS, and the rest is Linux, as
    in the workflows of canone.
    """
    found: dict[str, str] = {}
    for _, job in _workflow_jobs(root):
        runs_on = job.get("runs_on", "")
        if runs_on == MATRIX:
            found |= {f"RUNNER_DESKTOP_{system}": system.lower() for system in SYSTEMS}
        elif variable := _FROM_VARIABLE.match(runs_on):
            system = job.get("system", "linux")
            if system == "macos" or variable[1] not in found:
                found[variable[1]] = system
    return found


def unnamed_jobs(root: Path) -> list[str]:
    """Return the jobs with no nickname, `<key> (<workflow>)`.

    A job of canone has its own in `JOB_NAMES`; one the repo adds, its
    `name:` (12_interfaz.md, §3). Without it, it reads by its key.
    """
    unnamed = []
    for workflow, job in _workflow_jobs(root):
        variable = _FROM_VARIABLE.match(job.get("runs_on", ""))
        if variable and variable[1] not in JOB_NAMES and "name" not in job:
            unnamed.append(f"{job['key']} ({workflow})")
    return unnamed


def runner_labels(value: str) -> list[str]:
    """Return the labels a runner of its own needs, none for GitHub."""
    parsed = json.loads(value)
    return [str(label) for label in parsed] if isinstance(parsed, list) else []


def runner_system(value: str) -> str:
    """Return the system of a runs-on of canone, or empty if not one.

    It compares the JSON and not the text: GitHub keeps what was
    written, with or without spaces.
    """
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return ""
    for system, pair in RUNNERS.items():
        if any(parsed == json.loads(option) for option in pair):
            return system
    return ""


def job_label(variable: str, jobs: Sequence[str], system: str = "") -> str:
    """Return how a RUNNER_ variable reads: what its jobs do.

    «Android · Linux»: the box goes under its workflow, «CI» or
    «Release» (`job_workflow`). A variable of both goes under «CI» and
    says it moves the release's job too. A job canone does not name
    reads by its own name.
    """
    text = job_name(variable, jobs)
    if variable.startswith("RUNNER_DESKTOP_"):
        system = variable.removeprefix("RUNNER_DESKTOP_").lower()
    parts = [text]
    if system in SYSTEM_NAMES:
        parts.append(QCoreApplication.translate("canone", SYSTEM_NAMES[system]))
    if {job_workflow([job]) for job in jobs} == {"ci", "release"}:
        parts.append(QCoreApplication.translate("canone", "también el del release"))
    return " · ".join(parts)


def job_workflow(jobs: Sequence[str]) -> str:
    """Return «ci» if one of its jobs is in ci.yml, else «release»."""
    return "ci" if any(job.endswith("(ci.yml)") for job in jobs) else "release"


def own_systems(registered: Sequence[Mapping[str, Any]]) -> set[str]:
    """Return the systems of a repo's runners of its own, in lower case.

    `registered` is `GET /repos/{repo}/actions/runners`'s list.
    """
    return {
        str(label["name"]).lower()
        for runner in registered
        if "self-hosted" in {str(label["name"]).lower() for label in runner.get("labels", [])}
        for label in runner.get("labels", [])
    } & set(RUNNERS)


def job_marks(
    found: Mapping[str, Sequence[str]],
    values: Mapping[str, str],
    systems: Mapping[str, str],
    *,
    private: bool,
    machines: Mapping[str, bool],
    build_tools: bool | None,
) -> Marks:
    """Return where each job runs and which can move, with why not.

    A box checked is a job on a runner of its own. A job cannot go to
    it when the repo is public, its system is macOS (canone has no
    runner for it), no machine takes the runners of its system
    (`machines`, «Máquinas de runners») or, for the Windows installers,
    the PC of the runners of Windows lacks the Build Tools: its box is
    disabled if on GitHub, and only unchecks if not, since GitHub is
    always a way back. With no machine it is disabled and unchecked:
    the job runs on GitHub, or passes to it on running the task. A job
    whose variable is no runs-on of canone cannot change at all.

    A missing variable is of the system of `systems` (`job_systems`),
    unchecked, and the task creates it: its warning says so. Not one
    of the desktop matrix whose system the repo does not publish: canone
    rejects it.
    `build_tools` is None when it is not known.
    """
    checked: set[str] = set()
    disabled: set[str] = set()
    reasons: dict[str, str] = {}
    labels: dict[str, str] = {}
    warnings: dict[str, str] = {}
    for variable, jobs in found.items():
        value = values.get(variable)
        system = systems[variable] if value is None else runner_system(value)
        labels[variable] = job_label(variable, jobs, system)
        if value is None:
            if not published_job(variable, values):
                disabled.add(variable)
                reasons[variable] = QCoreApplication.translate(
                    "canone", "El repo no publica este instalador: {0} no es true en GitHub."
                ).format(variable.replace("RUNNER_", "RELEASE_", 1))
                continue
            warnings[variable] = QCoreApplication.translate(
                "canone", "falta su variable, se crea al ejecutar"
            )
        if not system:
            disabled.add(variable)
            reasons[variable] = QCoreApplication.translate(
                "canone", "{0} vale {1}, que no es un runs-on de canone."
            ).format(variable, value)
            continue
        if value is not None and runner_labels(value):
            checked.add(variable)
        system_name = QCoreApplication.translate("canone", SYSTEM_NAMES[system])
        if not private:
            reasons[variable] = QCoreApplication.translate(
                "canone",
                "El repo es público: corre solo en GitHub, porque el pull request de cualquiera "
                "correría en la máquina.",
            )
        elif system == "macos":
            reasons[variable] = QCoreApplication.translate(
                "canone", "canone no tiene runner propio de macOS."
            )
        elif not machines.get(system):
            # It runs on GitHub, or passes to it on running the task.
            reasons[variable] = QCoreApplication.translate(
                "canone", "Falta la máquina de {0}: se elige en «Máquinas de runners»."
            ).format(system_name)
            checked.discard(variable)
            disabled.add(variable)
        elif variable == "RUNNER_DESKTOP_WINDOWS" and build_tools is False:
            reasons[variable] = QCoreApplication.translate(
                "canone",
                "La máquina de los runners de Windows no tiene las Build Tools con MSVC x64, "
                "que el instalador de Windows necesita.",
            )
        if variable in reasons and variable not in checked:
            disabled.add(variable)
    return Marks(frozenset(checked), frozenset(disabled), reasons, labels, warnings)


def published_job(variable: str, values: Mapping[str, str]) -> bool:
    """Return whether canone wants the RUNNER_ variable to exist.

    One of the desktop matrix, only if the repo publishes that system.
    """
    if not variable.startswith("RUNNER_DESKTOP_"):
        return True
    return values.get(variable.replace("RUNNER_", "RELEASE_", 1)) == "true"


def waiting(values: Mapping[str, str], runners: Sequence[Mapping[str, Any]]) -> list[str]:
    """Return the variables whose runner of its own is not connected.

    `runners` is `GET /repos/{repo}/actions/runners`'s list. A job takes
    a runner online that has every label it asks for, in any case.
    """
    online = [
        {str(label["name"]).casefold() for label in runner["labels"]}
        for runner in runners
        if runner["status"] == "online"
    ]
    stuck = []
    for variable, value in values.items():
        wanted = {label.casefold() for label in runner_labels(value)}
        if wanted and not any(wanted <= labels for labels in online):
            stuck.append(variable)
    return stuck


def desktops(root: Path) -> list[str]:
    """Return each `desktop-<system>` of the repo's `release.yml`."""
    release = root / RELEASE
    if not release.is_file():
        return []
    return _DESKTOP.findall(release.read_text(encoding="utf-8"))


def mobiles(root: Path) -> list[str]:
    """Return each app of mobile/ whose APK `release.yml` uploads."""
    release = root / RELEASE
    if not release.is_file():
        return []
    return list(dict.fromkeys(_MOBILE.findall(release.read_text(encoding="utf-8"))))


def pwas(root: Path) -> list[tuple[str, str]]:
    """Return each app of mobile/ that `release.yml` builds as a PWA.

    Each one with its route.
    """
    release = root / RELEASE
    if not release.is_file():
        return []
    found: dict[str, str] = {}
    for step in _STEP.split(release.read_text(encoding="utf-8")):
        route = _BASE_HREF.search(step)
        piece = _WORKING_DIRECTORY.search(step)
        if route and piece:
            found[piece[1]] = route[1]
    return list(found.items())


def java_pieces(root: Path) -> list[str]:
    """Return each piece in Java that `release.yml` builds."""
    release = root / RELEASE
    if not release.is_file():
        return []
    return list(dict.fromkeys(_JAVA.findall(release.read_text(encoding="utf-8"))))


def permissions(root: Path) -> list[str]:
    """Return each line of the repo's `permissions`, for `--allow`.

    Without the file, the app allows none.
    """
    path = root / PERMISSIONS
    if not path.is_file():
        return []
    return path.read_text(encoding="utf-8").splitlines()


def upload(server: Path) -> int | None:
    """Return `UPLOAD_MB` of the server's `config.py`, for `--upload`.

    The megabytes of its largest upload (ADR-0331 of canone). Without
    the constant, Caddy keeps canone's limit.
    """
    path = server / fields.CONFIG
    if not path.is_file():
        return None
    for node in ast.parse(path.read_text(encoding="utf-8"), filename=str(path)).body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            name = node.target.id
        else:
            continue
        if name != UPLOAD:
            continue
        value = node.value.value if isinstance(node.value, ast.Constant) else None
        if type(value) is not int:
            raise TaskError(
                QCoreApplication.translate("canone", "{0} de {1} no es un número entero.").format(
                    UPLOAD, path
                )
            )
        return value
    return None


def valkey_memory(meminfo: str, percent: str) -> str:
    """Return that percent of `MemTotal`, as Valkey's `maxmemory` in MB.

    `meminfo` is the VPS's `/proc/meminfo`. ADR-0086.
    """
    found = re.search(r"^MemTotal:\s+(\d+) kB$", meminfo, re.M)
    if found is None:
        raise TaskError(
            QCoreApplication.translate("canone", "/proc/meminfo del VPS no trae MemTotal.")
        )
    return valkey_share(int(found.group(1)) * 1024, percent)


def valkey_share(total: int, percent: str) -> str:
    """Return that percent of `total` bytes, as `maxmemory` in MB.

    What «Configurar VPS» gives Valkey with `VALKEY_MEMORY` empty, and
    the watermark of that key (`EnvPanel.set_vps_memory`).
    """
    try:
        share = float(percent)
    except ValueError:
        raise TaskError(
            QCoreApplication.translate(
                "canone", "{0} tiene que ser un número, como 12.5: {1!r}."
            ).format(names(["VALKEY_PERCENT"]), percent)
        ) from None
    if not 0 < share <= 100:
        raise TaskError(
            QCoreApplication.translate("canone", "{0} va de 0 a 100: {1}.").format(
                names(["VALKEY_PERCENT"]), percent
            )
        )
    return f"{max(1, int(total * share / 100 / 2**20))}mb"


def proxies(output: str) -> list[str]:
    """Return the addresses canone's `proxies.py` printed, one per line.

    `nat.md` of canone: each opened a connection with a PROXY header.
    """
    return [line.strip() for line in output.splitlines() if line.strip()]


def _dictionary(path: Path, name: str) -> ast.Dict | None:
    """Return the literal dictionary `name` of the module at `path`.

    None if the module does not declare it as a literal.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if isinstance(node, ast.AnnAssign):
            target = node.target
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
        else:
            continue
        if isinstance(target, ast.Name) and target.id == name:
            return node.value if isinstance(node.value, ast.Dict) else None
    return None


def _tasks_file(server: Path) -> Path:
    path = server / TASKS
    if not path.is_file():
        raise TaskError(
            QCoreApplication.translate(
                "canone", "No hay {0}: el servidor no trae las tareas de canone."
            ).format(path)
        )
    return path


def tasks(server: Path) -> list[str]:
    """Return the keys of `TASKS` in the server's `tasks.py`.

    It is read with `ast`, like the `Settings` fields: importing it asks
    for the repo's venv and its credentials.
    """
    path = _tasks_file(server)
    found = _dictionary(path, "TASKS")
    if found is None:
        raise TaskError(
            QCoreApplication.translate("canone", "{0} no declara el diccionario TASKS.").format(
                path
            )
        )
    return [
        k.value for k in found.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)
    ]


def timers(server: Path) -> list[tuple[str, str]]:
    """Return each task of `TIMERS` with its `OnCalendar=`.

    `TIMERS` names the tasks with a calendar of their own, which
    `install.py --task` gives a timer (fastapi.md of canone, «Tareas»).
    Without it there are none.
    """
    return _calendars(server, "TIMERS")


def browsers(server: Path) -> list[tuple[str, str]]:
    """Return each task of `BROWSER_TIMERS` with its `OnCalendar=`.

    `BROWSER_TIMERS` names the tasks that drive Chromium, which
    `install.py --browser` runs in the unit that lets Chromium run
    (ADR-0172 of canone). A task goes in only one of the two
    dictionaries. Without it there are none.
    """
    found = _calendars(server, "BROWSER_TIMERS")
    both = {task for task, _ in timers(server)} & {task for task, _ in found}
    if both:
        raise TaskError(
            QCoreApplication.translate(
                "canone", "{0}: {1} está en TIMERS y en BROWSER_TIMERS."
            ).format(server / TASKS, ", ".join(sorted(both)))
        )
    return found


def workers(server: Path) -> list[str]:
    """Return each task of `WORKERS`.

    `WORKERS` names the tasks that run without end, with the seconds
    between their rounds, which `install.py --worker` runs in a unit of
    their own (fastapi.md of canone, «Tareas»). The seconds stay in the
    code: `install.py` does not take them. A task of `WORKERS` goes in
    no other dictionary. Without it there are none.
    """
    path = _tasks_file(server)
    found = _dictionary(path, "WORKERS")
    if found is None:
        return []
    declared = tasks(server)
    timed = {task for task, _ in timers(server)} | {task for task, _ in browsers(server)}
    names = []
    for key in found.keys:
        if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
            raise TaskError(
                QCoreApplication.translate("canone", "{0}: cada tarea de {1} es un texto.").format(
                    path, "WORKERS"
                )
            )
        if key.value not in declared:
            raise TaskError(
                QCoreApplication.translate("canone", "{0}: {1} está en {2} y no en TASKS.").format(
                    path, key.value, "WORKERS"
                )
            )
        if key.value in timed:
            raise TaskError(
                QCoreApplication.translate(
                    "canone", "{0}: {1} está en WORKERS y en TIMERS o BROWSER_TIMERS."
                ).format(path, key.value)
            )
        names.append(key.value)
    return names


def _calendars(server: Path, name: str) -> list[tuple[str, str]]:
    """Return each task of the dictionary `name` with its calendar."""
    path = _tasks_file(server)
    found = _dictionary(path, name)
    if found is None:
        return []
    declared = tasks(server)
    pairs = []
    for key, value in zip(found.keys, found.values, strict=True):
        if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
            raise TaskError(
                QCoreApplication.translate("canone", "{0}: cada tarea de {1} es un texto.").format(
                    path, name
                )
            )
        if not (isinstance(value, ast.Constant) and isinstance(value.value, str) and value.value):
            raise TaskError(
                QCoreApplication.translate(
                    "canone", "{0}: el calendario de {1} en {2} es un texto, como minutely."
                ).format(path, key.value, name)
            )
        if key.value not in declared:
            raise TaskError(
                QCoreApplication.translate("canone", "{0}: {1} está en {2} y no en TASKS.").format(
                    path, key.value, name
                )
            )
        pairs.append((key.value, value.value))
    return pairs


def without(root: Path, config: Config) -> list[str]:
    """Return the pieces the repo lacks.

    A web piece by its folder at the root, and `sweep` by the server's
    tasks.
    """
    missing = [piece for piece in SURFACES if not (root / piece).is_dir()]
    if "sweep" not in tasks(root / config.get("SERVER_DIR")):
        missing.append("sweep")
    return missing


def _logs(config: Config) -> tuple[str, str, str] | None:
    """Return `--logs`, `--logs-key` and `--logs-ip`: all three or none.

    ADR-0100 of canone.
    """
    logs, key, ip = (config.get(k) for k in ("LOGS", "LOGS_KEY", "LOGS_IP"))
    if not (logs or key or ip):
        return None
    if not (logs and key and ip):
        raise TaskError(
            QCoreApplication.translate("canone", "{0} van los tres juntos o ninguno.").format(
                names(["LOGS", "LOGS_KEY", "LOGS_IP"])
            )
        )
    return logs, key, ip


def install_args(
    root: Path,
    config: Config,
    app: str,
    owner: str,
    keys: tuple[str, str],
    memory: str,
    variables: Mapping[str, str],
) -> list[str]:
    """Return the arguments of `install.py`, without the program.

    `memory` is Valkey's `maxmemory`: `VALKEY_MEMORY`, or the share of
    the VPS's memory that `VALKEY_PERCENT` gives (`valkey_memory`).

    `keys` are the two public keys: `VPS_KEY_NAME`'s and the one kept
    elsewhere. They are the account's two `--key` and the releases' two
    `--signer`. On a machine that has them, `install.py` adds nothing.

    `variables` are the repo's GitHub variables: a `desktop-<system>`
    or an APK of `release.yml` goes as `--desktop` or `--mobile`, and a
    PWA as `--pwa`, only if the repo publishes it (`published`).

    `--development` goes if the README says `Estado: en desarrollo`:
    `database.py` empties the database only on a machine with that mark,
    and `install.py` without it deletes it.
    """
    args = [
        app,
        config.require("DOMAIN"),
        memory,
        "--owner",
        owner,
        "--admin",
        config.require("VPS_USER"),
    ]
    for key in keys:
        args += ["--key", key]
    for key in keys:
        args += ["--signer", key]
    if config.flag("PRIVATE"):
        args.append("--private")
    if state(root) == DEVELOPMENT:
        args.append("--development")
    for system in desktops(root):
        if published(variables, "desktop", system.upper()):
            args += ["--desktop", system]
    for piece in mobiles(root):
        if published(variables, piece, "ANDROID"):
            args += ["--mobile", piece]
    for piece, route in pwas(root):
        if published(variables, piece, "WEB"):
            args += ["--pwa", f"{piece}={route}"]
    for piece in without(root, config):
        args += ["--without", piece]
    for function in permissions(root):
        args += ["--allow", function]
    megabytes = upload(root / config.get("SERVER_DIR"))
    if megabytes is not None:
        args += ["--upload", str(megabytes)]
    for piece in java_pieces(root):
        args += ["--java", piece]
    for task, calendar in timers(root / config.get("SERVER_DIR")):
        args += ["--task", f"{task}={calendar}"]
    for task, calendar in browsers(root / config.get("SERVER_DIR")):
        args += ["--browser", f"{task}={calendar}"]
    for task in workers(root / config.get("SERVER_DIR")):
        args += ["--worker", task]
    for extension in envfile.split_list(config.get("DB_EXTENSIONS")):
        args += ["--extension", extension]
    if calls(root, config):
        args.append("--turn")
        if config.get("TURN_IP"):
            args += ["--turn-ip", config.get("TURN_IP")]
    elif config.get("TURN_IP"):
        raise TaskError(
            QCoreApplication.translate(
                "canone",
                "{0} sin {1} en Settings: --turn-ip necesita --turn. Bórrala de config.env.",
            ).format(names(["TURN_IP"]), fields.TURN)
        )
    # `nat.md` of canone: the PROXY header of the provider's TCP proxy.
    for proxy in envfile.split_list(config.get("VPS_PROXY")):
        args += ["--proxy", proxy]
    host = mail_host(root, config)
    domains = envfile.split_list(config.get("MAIL_DOMAINS"))
    if host is not None:
        args += ["--mail", host]
        for domain in domains:
            args += ["--mail-domain", domain]
    elif domains:
        raise TaskError(
            QCoreApplication.translate(
                "canone",
                "{0} sin {1} en Settings: --mail-domain necesita --mail. Bórrala de config.env.",
            ).format(names(["MAIL_DOMAINS"]), fields.MAIL)
        )
    if central(app):
        args.append("--central")
        return args
    logs = _logs(config)
    if logs is not None:
        args += ["--logs", logs[0], "--logs-key", logs[1], "--logs-ip", logs[2]]
    return args


def next_tag(tags: list[str], part: str) -> str:
    """Return the tag after the highest of `tags`, bumping `part`.

    Those that are not `vX.Y.Z` do not count. With none it bumps from
    `v0.0.0`.
    """
    if part not in PARTS:
        raise TaskError(
            QCoreApplication.translate("canone", "No se sube {0!r}: es una de {1}.").format(
                part, ", ".join(PARTS)
            )
        )
    versions = [tuple(map(int, m.groups())) for m in map(_TAG.fullmatch, tags) if m]
    major, minor, patch = max(versions, default=(0, 0, 0))
    if part == "major":
        return f"v{major + 1}.0.0"
    if part == "minor":
        return f"v{major}.{minor + 1}.0"
    return f"v{major}.{minor}.{patch + 1}"


def checksum(app: str, tag: str) -> str:
    """Return the release's `.sha256`, with each file's SHA-256."""
    return f"{app}-{tag}.sha256"


def signature(app: str, tag: str) -> str:
    """Return the signature's name, which `deploy.py` looks for."""
    return f"{checksum(app, tag)}.sig"


def signed(app: str, releases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return the published releases with their signature, in order.

    `releases` is the answer of `GET /repos/{owner}/{repo}/releases`.
    """
    return [
        r
        for r in releases
        if not r["draft"] and signature(app, r["tag_name"]) in {a["name"] for a in r["assets"]}
    ]


# The `Settings` field with the minimum version of each piece
# (transversal.md of canone, «Versión mínima de cliente»).
MIN_VERSIONS = "min_client_versions"
# `RELEASE_<PIEZA>_<PLATAFORMA>` (transversal.md of canone,
# «Distribución»).
_RELEASE_VARIABLE = re.compile(r"RELEASE_([A-Z0-9_]+?)_(ANDROID|IOS|LINUX|MACOS|WINDOWS)")


def published_pieces(variables: Mapping[str, str]) -> list[str]:
    """Return each piece the repo publishes on some platform, sorted.

    The piece is the one of its `User-Agent`:
    `RELEASE_MOBILE_CUSTOMER_IOS` is `mobile-customer`, as `published`
    writes it the other way.
    """
    pieces = {
        match[1].lower().replace("_", "-")
        for name, value in variables.items()
        if value == "true" and (match := _RELEASE_VARIABLE.fullmatch(name))
    }
    return sorted(pieces)


def min_versions(text: str) -> dict[str, str]:
    """Return `MIN_CLIENT_VERSIONS`, `{pieza: versión}`; empty is none.

    It stops if it is not a JSON object of texts: the server would not
    start with it.
    """
    if not text.strip():
        return {}
    try:
        value = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TaskError(
            QCoreApplication.translate("canone", "{0} no es JSON: {1}").format(
                fields.label(MIN_VERSIONS), exc
            )
        ) from exc
    if not isinstance(value, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in value.items()
    ):
        raise TaskError(
            QCoreApplication.translate(
                "canone", "{0} tiene que ser un objeto de textos, como {1}."
            ).format(fields.label(MIN_VERSIONS), '{"mobile": "1.0.4"}')
        )
    return value


def unpublished_minimums(
    minimums: Mapping[str, str], pieces: Sequence[str], versions: Sequence[str]
) -> list[str]:
    """Return `pieza=versión` for each minimum that is no release.

    transversal.md of canone, «Versión mínima de cliente»: the minimum
    of a piece is the version of a published release, so the app it
    leaves out always has one to update to. `versions` are those of the
    signed releases, without the `v`. A key that is no piece the repo
    publishes, like the `Dart` of an app from before its `User-Agent`,
    is not compared: it leaves out no app that can update.
    """
    return [
        f"{piece}={version}"
        for piece, version in minimums.items()
        if piece in pieces and version not in versions
    ]


# A public key as `ssh-keygen` writes it: type and base64. The base64 of
# a key always starts with `AAAA`, the length of its type.
_KEY = re.compile(r"(\S+) (AAAA[A-Za-z0-9+/]+=*)")


def public_keys(text: str) -> set[str]:
    """Return the public keys in a text, as `type base64`.

    It reads a `.pub` and an `allowed_signers`, whose lines put the
    principal and its options before the key. The comment is left out:
    the same key can carry another one.
    """
    return {f"{kind} {body}" for kind, body in _KEY.findall(text)}


def signer(armored: str) -> str:
    """Return the public key that made an SSH signature: `type base64`.

    It is the key that `ssh-keygen -Y find-principals` looks for in
    `allowed_signers`: the signature carries it after the `SSHSIG` mark
    and its version (PROTOCOL.sshsig of OpenSSH).
    """
    body = "".join(line for line in armored.splitlines() if not line.startswith("-----"))
    blob = base64.b64decode(body)
    if blob[:6] != b"SSHSIG":
        raise TaskError(QCoreApplication.translate("canone", "No es una firma SSH."))
    key = blob[14 : 14 + int.from_bytes(blob[10:14], "big")]
    kind = key[4 : 4 + int.from_bytes(key[:4], "big")].decode("ascii")
    return f"{kind} {base64.b64encode(key).decode('ascii')}"


def events_summary(events: dict[str, Any]) -> dict[str, str]:
    """Return `GET /api/health/events` with the log's names."""
    free, total = events["diskFreeBytes"] / 10**9, events["diskTotalBytes"] / 10**9
    none = QCoreApplication.translate("canone", "ninguno")
    return {
        QCoreApplication.translate("canone", "último evento"): events["lastEventAt"] or none,
        QCoreApplication.translate("canone", "último crítico"): events["lastCriticalAt"] or none,
        QCoreApplication.translate("canone", "último respaldo"): events["lastBackupAt"] or none,
        QCoreApplication.translate("canone", "disco libre"): QCoreApplication.translate(
            "canone", "{0:.1f} GB de {1:.1f} GB"
        ).format(free, total),
    }


def deploy_command(app: str, tag: str) -> str:
    """`deploy.py`, which `install.py` installs with the app's data.

    ADR-0106 of canone.
    """
    if not _TAG.fullmatch(tag):
        raise TaskError(
            QCoreApplication.translate("canone", "{0!r} no es un tag como v1.4.0.").format(tag)
        )
    return f"/usr/local/sbin/{app}-deploy {tag}"


def signers(app: str) -> str:
    """Return the VPS's `allowed_signers`: the keys `deploy.py` accepts.

    `install.py` writes it from its `--signer`, and only adds to it.
    """
    return f"/etc/{app}/allowed_signers"


def owner_url(url: str) -> str:
    """Return the same database as the schema's owner.

    That is the `<role>_owner` role of `install.py`.
    """
    parts = urlsplit(url)
    if not parts.username:
        raise TaskError(
            QCoreApplication.translate(
                "canone", "DATABASE_URL no nombra su rol: hace falta para entrar como el dueño."
            )
        )
    owner = parts.netloc.replace(parts.username, f"{parts.username}_owner", 1)
    return urlunsplit(parts._replace(netloc=owner))


def credential_files(server: Path, config: Config, *, owner: bool = False) -> dict[str, str]:
    """Return the development `app_<field>` files from `config.env`.

    They are the same as production (ADR-0069), except `database_url`,
    which is `DATABASE_URL`: the local database. With `owner`, it enters
    as the schema's owner, which Alembic uses. It stops before writing
    if a field's value is missing.
    """
    declared_fields = fields.settings_fields(server)
    missing = [field.upper() for field in declared_fields if not config.get(field.upper())]
    if missing:
        raise TaskError(
            QCoreApplication.translate("canone", "Faltan en config.env: {0}.").format(
                names(missing)
            )
        )
    files = {f"app_{field}": config.get(field.upper()) for field in declared_fields}
    if owner:
        files["app_database_url"] = owner_url(config.require("DATABASE_URL"))
    return files


def _token() -> str:
    """Return 32 random bytes in base64url, without padding."""
    return secrets.token_urlsafe(32)


def _fernet() -> str:
    """Return a Fernet key: 32 random bytes in base64url, padded."""
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")


def _aes() -> str:
    """Return an AES-256 key: 32 random bytes in base64, padded."""
    return base64.b64encode(secrets.token_bytes(32)).decode("ascii")


def _webhook_key() -> str:
    """Return `whpk_` and 32 random bytes in base64, with padding.

    No private key signs with it: only the server of Equipaggio, which
    sends itself no webhooks, takes one of these (`given_secrets`).
    """
    return "whpk_" + base64.b64encode(secrets.token_bytes(32)).decode("ascii")


# The secrets that are only random, and their format: those of canone's
# `Settings` (its autenticacion.md and fastapi.md), those a repo adds,
# and the password of the backups, which is no field.
RESTIC_PASSWORD = "restic_password"
GENERATED: dict[str, Callable[[], str]] = {
    "equipaggio_webhook_key": _webhook_key,
    "health_token": _token,
    "refresh_key": _token,
    "secret_key": _token,
    "vapid_key": _token,
    "jwt_key": _token,
    "biometric_key": _aes,
    "webhook_key": _fernet,
    "probe_token_key": _fernet,
    "dkim_domains_key": _fernet,
    RESTIC_PASSWORD: _token,
}


# The two of Equipaggio that are half of a pair, and how the comment
# with the other half starts in what its `generate-credentials` prints.
PAIRS = {"dkim_private_key": "# DKIM TXT: ", "license_signing_key": "# LICENSE_PUBLIC_KEY="}


# What a new value of each one breaks, for whoever replaces it.
REPLACING = {
    "jwt_key": QT_TRANSLATE_NOOP("canone", "hay que volver a vincular las terminales"),
    "secret_key": QT_TRANSLATE_NOOP("canone", "se pierden las huellas guardadas con la anterior"),
    "biometric_key": QT_TRANSLATE_NOOP("canone", "no se leen las imágenes guardadas"),
    "webhook_key": QT_TRANSLATE_NOOP(
        "canone", "hay que renovar la llave de webhooks de cada cliente"
    ),
    "probe_token_key": QT_TRANSLATE_NOOP(
        "canone", "hay que renovar el token de salud de cada producto"
    ),
    "dkim_domains_key": QT_TRANSLATE_NOOP(
        "canone", "hay que registrar otra vez los dominios propios"
    ),
    "dkim_private_key": QT_TRANSLATE_NOOP("canone", "hay que publicar otro registro en el DNS"),
    "license_signing_key": QT_TRANSLATE_NOOP("canone", "hay que publicar otra vez las apps"),
    RESTIC_PASSWORD: QT_TRANSLATE_NOOP(
        "canone", "los respaldos fallan hasta agregarla al repositorio de restic"
    ),
}


# The fields Equipaggio gives a product, since it also has to know them
# (ADR-0140): the key of its client, the public key of its webhooks,
# and the token its monitor sends.
EQUIPAGGIO_KEY = "equipaggio_key"
WEBHOOK_KEY = "equipaggio_webhook_key"
HEALTH_TOKEN = "health_token"
GIVEN = (EQUIPAGGIO_KEY, WEBHOOK_KEY, HEALTH_TOKEN)


# Not of canone's template: a repo declares it to sign its tokens. In
# these a new one only closes sessions, as `refresh_key`. Others also
# hash with it what they keep, and a new one no longer finds it.
SECRET_KEY = "secret_key"
SIGNS_ONLY = frozenset({"navetta", "vettore"})


def renewable_secrets(root: Path, config: Config) -> list[str]:
    """Return the fields of the repo that Consola gets a value for."""
    declared = fields.settings_fields(root / config.get("SERVER_DIR"))
    if declared:
        declared.append(RESTIC_PASSWORD)
    return [
        f for f in dict.fromkeys((*GIVEN, *GENERATED, *PAIRS, *issued.FIELDS)) if f in declared
    ]


def replacing(root: Path, config: Config, offered: Sequence[str]) -> dict[str, str]:
    """Return the delicate ones, with what replacing each one breaks.

    Something saved is lost, or a step is left to do by hand: the DKIM
    key is one only while Consola cannot publish it in the DNS.
    """
    broken = {f: text for f, text in REPLACING.items() if f in offered}
    if SECRET_KEY in broken and origin(root)[1] in SIGNS_ONLY:
        del broken[SECRET_KEY]
    if issued.by_cloudflare(config):
        broken.pop(issued.DKIM, None)
    return {f: QCoreApplication.translate("canone", text) for f, text in broken.items()}


def pair_values(printed: str, wanted: Sequence[str]) -> tuple[dict[str, str], dict[str, str]]:
    """Return the private halves by field, and the lines of the public.

    From what `generate-credentials` of Equipaggio prints: one
    `KEY=value` per line, and the public halves as comments.
    """
    lines = printed.splitlines()
    values = {
        f: line.partition("=")[2]
        for f in wanted
        for line in lines
        if line.startswith(f"{f.upper()}=")
    }
    public = {f: line for f in wanted for line in lines if line.startswith(PAIRS[f])}
    if len(values) != len(wanted) or len(public) != len(wanted):
        raise TaskError(
            QCoreApplication.translate(
                "canone", "generate-credentials de Equipaggio no dio {0}."
            ).format(names([f.upper() for f in wanted]))
        )
    return values, {f: line.removeprefix("# ") for f, line in public.items()}


def given_secrets(root: Path, config: Config) -> list[str]:
    """Return those of them that Equipaggio gives.

    None if the repo is no client of it, as its own server.
    """
    offered = renewable_secrets(root, config)
    return [f for f in GIVEN if f in offered] if EQUIPAGGIO_KEY in offered else []


def stored_command(app: str, wanted: Sequence[str]) -> str:
    """Return the command that prints which fields the VPS already has.

    `credentials.py` writes each one there, and only root reads it; the
    password of the backups, in the folder of their unit.
    """
    store = "/etc/credstore.encrypted"
    return (
        f"for f in {' '.join(wanted)}; do "
        f"if [ -e {store}/{app}/$f ] || [ -e {store}/{app}-backup/$f ]; then echo $f; fi; done"
    )


def credential_lines(root: Path, config: Config) -> str:
    """Return the `field=value` lines `credentials.py` reads.

    They come from each key's source (ADR-0063). It stops before sending
    anything if a key of `config` falls in no source, or if a field's
    value is missing. It looks at `config`, the one the task runs with,
    and not at the file again: a config built in memory is checked the
    same.
    """
    server = root / config.get("SERVER_DIR")
    declared_fields = fields.field_settings(server)
    if not declared_fields:
        raise TaskError(
            QCoreApplication.translate("canone", "No hay campos de Settings en {0}.").format(
                server / fields.CONFIG
            )
        )
    known = {s.key for s in declared_fields}
    foreign = sorted(k for k in config.values if k not in known and get_setting(k) is None)
    if foreign:
        raise TaskError(
            QCoreApplication.translate(
                "canone",
                "Estas claves de config.env no son de Consola ni campos de Settings: "
                "{0}. Bórralas antes de cargar las credenciales.",
            ).format(", ".join(foreign))
        )
    # The field is the key in lower case (`fields.field_settings`); the
    # label is only how the form reads it.
    pairs = [(s.key.lower(), s.key) for s in declared_fields]
    declared = fields.settings_fields(server)
    pairs.extend((field, field.upper()) for field in fields.FROM_CONSOLA if field in declared)
    pairs.append(("restic_password", "RESTIC_PASSWORD"))
    if config.flag("PRIVATE"):
        pairs.append(("github_token", "GITHUB_TOKEN"))
    missing = [key for _, key in pairs if not config.get(key)]
    if missing:
        raise TaskError(
            QCoreApplication.translate("canone", "Faltan en config.env: {0}.").format(
                names(missing)
            )
        )
    for field, key in pairs:
        if "\n" in config.get(key):
            raise TaskError(
                QCoreApplication.translate(
                    "canone", "{0} tiene un salto de linea: credentials.py lee una por linea."
                ).format(names([key]))
            )
    return "".join(f"{field}={config.get(key)}\n" for field, key in pairs)
