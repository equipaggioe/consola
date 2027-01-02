"""Runners group: runners of GitHub Actions of their own.

runner.md of canone.

A machine takes the jobs of the private repos in place of GitHub's.
canone's `runner.py` prepares a Debian 13 machine, by SSH or in WSL,
and `runner.ps1` a Windows PC; Consola gets from GitHub the token of
each repo and gives it to them by stdin. «Máquinas de runners» chooses,
for every repo, one machine of Linux, by SSH or on this PC, and one of
Windows, on this PC or by SSH, or none; their data are the machine's
settings. Where each job runs is the repo's RUNNER_<JOB> variable
(repositorio.md of canone, «CI»), which «Jobs propios» changes: a repo
has the runner of a system while one of its jobs asks for it.
"""

from __future__ import annotations

import getpass
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import time
import webbrowser
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any

from PySide6.QtCore import QCoreApplication

from app.services import canone, memory, own_runners, process, ssh, wsl_config
from app.services.context import TaskContext
from app.services.elevation import as_admin, as_root
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.language import QT_TRANSLATE_NOOP
from app.services.registry import Marks, registry
from app.services.tasks.vps_release import _gh, _repo
from app.services.tasks.vps_setup import PYTHON, Access

# Where `runner.py` goes on the machine. Deleted at the end.
REMOTE = "/tmp/consola-runner.py"
# How each machine of the runners reads, in «Máquinas de runners» and
# in what the tasks say.
MACHINE_LABELS = {
    "wsl": QT_TRANSLATE_NOOP("catalog", "Linux local"),
    "ssh": QT_TRANSLATE_NOOP("catalog", "Linux por SSH"),
    "windows": QT_TRANSLATE_NOOP("catalog", "Windows local"),
    "windows_ssh": QT_TRANSLATE_NOOP("catalog", "Windows por SSH"),
}


# Runs the command elevated, with its stdin and its output in files:
# an elevated process takes no stdin from here.
def program(ctx: TaskContext, name: str) -> Path:
    """Return a program of `plantilla/runner/` of the canone copy."""
    path = Path(ctx.config.require("CANONE_DIR")) / "plantilla" / "runner" / name
    if not path.is_file():
        raise TaskError(
            QCoreApplication.translate(
                "runners", "No hay {0}: «Carpeta de canone» tiene que ser la carpeta de canone."
            ).format(path)
        )
    return path


def owner(ctx: TaskContext) -> str:
    """Return the GitHub account whose repos the runners serve."""
    return ctx.capture([*_gh(), "api", "user", "--jq", ".login"], timeout=30.0).strip()


def _tokens(ctx: TaskContext, login: str, repositories: list[str], kind: str) -> str:
    """Return a token per line and repo: `registration` or `remove`."""
    tokens = []
    for repository in repositories:
        token = ctx.capture(
            [
                *_gh(),
                "api",
                "-X",
                "POST",
                f"repos/{login}/{repository}/actions/runners/{kind}-token",
            ]
            + ["--jq", ".token"],
            timeout=30.0,
        ).strip()
        ctx.guard(token)
        tokens.append(token)
    return "\n".join(tokens) + "\n"


# --- by SSH ---


def _ssh_entry(ctx: TaskContext, host: str, user: str, key: str, port: int) -> Access:
    """Enter the machine as root, or as an account with sudo."""
    if not host or not user or not key:
        raise TaskError(
            QCoreApplication.translate(
                "runners", "Por SSH hacen falta la máquina, la cuenta y la llave."
            )
        )
    remote = ssh.Remote(host, user, ssh.resolve_identity(key), port)
    if not ssh.reachable(remote):
        raise TaskError(
            QCoreApplication.translate("runners", "No se entra a {0} con la llave {1}.").format(
                remote.target, key
            )
        )
    if user == "root":
        return Access(remote)
    password = ctx.ask(
        QCoreApplication.translate("runners", "Contraseña de {0} (la de sudo)").format(user),
        secret=True,
    )
    ctx.guard(password)
    return Access(remote, password)


def _by_ssh(ctx: TaskContext, entry: Access, arguments: list[str], tokens: str) -> None:
    entry.run(ctx, PYTHON)
    ssh.upload(ctx, entry.remote, program(ctx, "runner.py"), REMOTE)
    try:
        entry.run(ctx, " ".join(["python3", REMOTE, *map(ssh.quote, arguments)]), text=tokens)
    finally:
        entry.run(ctx, f"rm -f {REMOTE}", check=False)


# --- in WSL ---


def _wsl(distro: str, *command: str) -> list[str]:
    return ["wsl.exe", "--distribution", distro, "--user", "root", "--", *command]


def _in_wsl(ctx: TaskContext, distro: str, arguments: list[str], tokens: str) -> None:
    """Run `runner.py` as root in the distro, with systemd running.

    The script goes in by stdin and not by /mnt: `runner.py` leaves the
    disks of Windows unmounted.
    """
    if not distro:
        raise TaskError(QCoreApplication.translate("runners", "Falta la distro de WSL."))
    if ctx.capture(_wsl(distro, "cat", "/proc/1/comm"), timeout=60.0).strip() != "systemd":
        ctx.info(
            QCoreApplication.translate(
                "runners", "{0} arranca sin systemd: se enciende y se reinicia la distro."
            ).format(distro)
        )
        ctx.run(
            _wsl(distro, "sh", "-c", "printf '[boot]\\nsystemd=true\\n' >> /etc/wsl.conf"),
        )
        ctx.run(["wsl.exe", "--terminate", distro])
    ctx.run(_wsl(distro, "sh", "-c", PYTHON))
    script = program(ctx, "runner.py").read_text(encoding="utf-8")
    ctx.run(_wsl(distro, "sh", "-c", f"cat > {REMOTE}"), stdin_text=script, echo=False)
    try:
        ctx.run(_wsl(distro, "python3", REMOTE, *arguments), stdin_text=tokens)
    finally:
        ctx.run(_wsl(distro, "rm", "-f", REMOTE), check=False, echo=False)
    # The disks of Windows stay unmounted from the next start on.
    ctx.run(["wsl.exe", "--terminate", distro])


def busy(ctx: TaskContext, distro: str) -> bool:
    """Return whether a runner of the distro is running a job.

    The pattern does not match itself: `sh -c` carries it in its own
    command line, and plain `Runner.Worker` found `sh` every time.
    """
    found = ctx.capture(
        _wsl(distro, "sh", "-c", "pgrep -f '[R]unner\\.Worker' || true"), timeout=60.0
    )
    return bool(found.strip())


# --- in a container of this Linux ---
#
# «Linux local» on Linux: a Debian 13 booted by systemd-nspawn, as
# canone tests runner.py, so the runner changes the container and not
# the developer's machine.

MACHINES = own_runners.MACHINES
# Where runner.py goes in the container: not /tmp, which is a tmpfs once
# it boots.
REMOTE_IN_CONTAINER = "/var/tmp/consola-runner.py"
# Without it, wsl.exe writes its own messages in UTF-16.
WSL_ENV = {"WSL_UTF8": "1"}


def boot(ctx: TaskContext, distro: str) -> None:
    """Start the container and wait for its systemd.

    Started again while it fails: stopped while it booted, it does not
    start for some seconds (`own_runners._start_container`).
    """
    start = ["systemctl", "start", own_runners.unit(distro)]
    probe = ["systemd-run", f"--machine={distro}", "--wait", "--quiet", "--collect", "true"]
    for attempt in range(120):
        if attempt % 5 == 0:
            as_root(ctx, start, check=False, echo=attempt == 0)
        if as_root(ctx, probe, check=False, echo=False) == 0:
            return
        time.sleep(1)
    raise TaskError(
        QCoreApplication.translate("runners", "El contenedor {0} no arrancó.").format(distro)
    )


def _in_container(ctx: TaskContext, distro: str, arguments: list[str], tokens: str) -> None:
    """Run `runner.py` as root in the container, tokens by stdin."""
    if not own_runners.container(distro):
        raise TaskError(
            QCoreApplication.translate(
                "runners", "No existe el contenedor {0}: marca «Crear distro»."
            ).format(distro)
        )
    boot(ctx, distro)
    script = program(ctx, "runner.py").read_text(encoding="utf-8")
    inside = MACHINES / distro / REMOTE_IN_CONTAINER.lstrip("/")
    as_root(ctx, ["sh", "-c", f"cat > {inside}"], text=script, echo=False)
    try:
        as_root(
            ctx,
            ["systemd-run", f"--machine={distro}", "--pipe", "--wait", "--quiet", "--collect"]
            + ["python3", REMOTE_IN_CONTAINER, *arguments],
            text=tokens,
        )
    finally:
        as_root(ctx, ["rm", "-f", str(inside)], check=False, echo=False)


def _container_files(distro: str) -> dict[str, str]:
    """Return the files of the container on the host, with their text.

    The .nspawn boots it with systemd, without its own users, with the
    network and the name of this PC: the runner is `<PC>-linux`, like
    the one of WSL. The API of /proc/sys is writable for the `sysctl` of
    runner.py, which, not being of a namespace, is that of this PC. The
    polkit rule lets this account start and stop it without sudo.
    """
    unit = own_runners.unit(distro)
    return {
        str(own_runners.NSPAWN / f"{distro}.nspawn"): (
            "[Exec]\nBoot=yes\nPrivateUsers=no\n"
            f"Hostname={socket.gethostname()}\nResolvConf=copy-host\n\n"
            "[Network]\nVirtualEthernet=no\n"
        ),
        str(own_runners.units() / f"{unit}.d" / "consola.conf"): (
            "[Service]\nEnvironment=SYSTEMD_NSPAWN_API_VFS_WRITABLE=1\n"
        ),
        f"/etc/polkit-1/rules.d/50-consola-{distro}.rules": (
            "polkit.addRule(function (action, subject) {\n"
            '    if (action.id == "org.freedesktop.systemd1.manage-units" &&\n'
            f'        action.lookup("unit") == "{unit}" &&\n'
            f'        subject.user == "{getpass.getuser()}" &&\n'
            '        ["start", "stop"].indexOf(action.lookup("verb")) >= 0) {\n'
            "        return polkit.Result.YES;\n"
            "    }\n"
            "});\n"
        ),
    }


def _create_container(ctx: TaskContext, distro: str, folder: str = "", image: str = "") -> None:
    """Create the container: a Debian 13 of debootstrap, its files.

    In `folder` if given, which /var/lib/machines/<distro> points to:
    systemd-nspawn looks for it there. With `image`, a `tar.gz` of a
    container, from it instead of debootstrap.
    """
    missing = [tool for tool in ("debootstrap", "systemd-nspawn") if not shutil.which(tool)]
    if missing:
        how = (
            QCoreApplication.translate("runners", "Falta {0}: lo instala «Preparar este equipo».")
            if HOST.nixos
            else QCoreApplication.translate(
                "runners",
                "Falta {0}: se instala con sudo apt install debootstrap systemd-container.",
            )
        )
        raise TaskError(how.format(", ".join(missing)))
    home = str(MACHINES / distro)
    target = folder or home
    if folder and not PurePosixPath(folder).is_absolute():
        raise TaskError(
            QCoreApplication.translate(
                "runners", "«Carpeta de la distro» tiene que ser una ruta completa: {0}"
            ).format(folder)
        )
    empty = f'test ! -e {shlex.quote(target)} || test -z "$(ls -A {shlex.quote(target)})"'
    if as_root(ctx, ["sh", "-c", empty], check=False, echo=False) != 0:
        raise TaskError(QCoreApplication.translate("runners", "{0} no está vacía.").format(target))
    if image:
        as_root(ctx, ["sh", "-c", f"mkdir -p {shlex.quote(target)}"])
        as_root(ctx, ["tar", "--numeric-owner", "-C", target, "-xzpf", image])
    else:
        as_root(
            ctx,
            ["debootstrap", "--variant=minbase"]
            + ["--include=systemd,systemd-sysv,dbus,ca-certificates,python3", "trixie"]
            + [target, "http://deb.debian.org/debian"],
        )
    if folder:
        as_root(ctx, ["sh", "-c", f"mkdir -p {MACHINES} && ln -sfn {shlex.quote(folder)} {home}"])
    for path, text in _container_files(distro).items():
        folder = str(PurePosixPath(path).parent)
        as_root(ctx, ["sh", "-c", f"mkdir -p {folder} && cat > {path}"], text=text, echo=False)
    as_root(ctx, ["systemctl", "daemon-reload"])
    # polkit reads its rules on its own; restarted, without waiting.
    as_root(ctx, ["systemctl", "try-restart", "polkit.service"], check=False)


def _drop_container(ctx: TaskContext, distro: str) -> None:
    """Delete the container and its files."""
    _disable(ctx, distro)
    as_root(ctx, ["systemctl", "stop", own_runners.unit(distro)], check=False)
    # Its folder, also if /var/lib/machines/<distro> points to another.
    home = str(MACHINES / distro)
    real = f'target=$(readlink -f {home}) && [ "$target" != / ] && rm -rf "$target" {home}'
    as_root(ctx, ["sh", "-c", real])
    as_root(ctx, ["rm", "-f", *_container_files(distro)])
    as_root(ctx, ["rm", "-rf", str(own_runners.units() / f"{own_runners.unit(distro)}.d")])
    as_root(ctx, ["systemctl", "daemon-reload"])


def _enable(ctx: TaskContext, distro: str) -> None:
    """Make the container start with the system."""
    if HOST.nixos:
        # What `systemctl enable` does, where a NixOS lets it write.
        link = own_runners.wanted_link(distro)
        as_root(ctx, ["mkdir", "-p", str(link.parent)])
        as_root(ctx, ["ln", "-sfn", own_runners.NIXOS_UNIT, str(link)])
        as_root(ctx, ["systemctl", "daemon-reload"])
        return
    # The unit is wanted by machines.target, which Debian enables; not
    # every Linux does.
    as_root(ctx, ["systemctl", "enable", "machines.target"])
    as_root(ctx, ["systemctl", "enable", own_runners.unit(distro)])


def _disable(ctx: TaskContext, distro: str) -> None:
    """Make the container not start with the system."""
    if HOST.nixos:
        as_root(ctx, ["rm", "-f", str(own_runners.wanted_link(distro))])
        as_root(ctx, ["systemctl", "daemon-reload"])
        return
    as_root(ctx, ["systemctl", "disable", own_runners.unit(distro)], check=False)


def _check_name(distro: str) -> None:
    """Stop a name that is not a plain one: it goes in paths of root."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", distro):
        raise TaskError(
            QCoreApplication.translate(
                "runners", "«{0}» no sirve de nombre de distro: letras, números, . _ y -."
            ).format(distro)
        )


def create_machine(ctx: TaskContext, distro: str, folder: str = "", image: str = "") -> None:
    """Create a Debian 13 of its own: of the runners, or of the tests.

    On Windows, `wsl --install Debian`, which is Debian 13, without
    launching it: Consola always enters as root. On Linux, a container.
    In `folder`, «Carpeta de la distro», if given. With `image`, a
    `tar.gz` exported from one (`tasks/testing.py`), from it: on
    Windows, `wsl --import`, which needs the folder.
    """
    _check_name(distro)
    if own_runners.exists(distro):
        raise TaskError(
            QCoreApplication.translate("runners", "La distro «{0}» ya existe.").format(distro)
        )
    ctx.info(QCoreApplication.translate("runners", "Se crea la distro {0}.").format(distro))
    if HOST.system == "Windows" and image:
        ctx.run(["wsl.exe", "--import", distro, folder, image], env=WSL_ENV)
    elif HOST.system == "Windows":
        where = ["--location", folder] if folder else []
        ctx.run(
            ["wsl.exe", "--install", "Debian", "--name", distro, *where, "--no-launch"],
            env=WSL_ENV,
        )
    else:
        _create_container(ctx, distro, folder, image)


def drop_machine(ctx: TaskContext, distro: str) -> None:
    """Delete the distro of «Linux local», with all it has."""
    _check_name(distro)
    if not own_runners.exists(distro):
        return
    if HOST.system == "Windows":
        ctx.run(["wsl.exe", "--unregister", distro], env=WSL_ENV)
    else:
        _drop_container(ctx, distro)
    ctx.ok(QCoreApplication.translate("runners", "Distro {0} borrada.").format(distro))


# --- on this Windows ---


def _on_windows(ctx: TaskContext, arguments: list[str], tokens: str) -> None:
    """Run `runner.ps1` elevated, its tokens and output in files.

    Windows asks for the administrator once. An elevated process takes
    no stdin from here: `cmd` gives it the tokens from a file of this
    account, deleted at the end.
    """
    if HOST.system != "Windows":
        raise TaskError(QCoreApplication.translate("runners", "Este equipo no es Windows."))
    script = program(ctx, "runner.ps1")
    command = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)]
    code = as_admin(ctx, [*command, *arguments], text=tokens)
    if code != 0:
        raise TaskError(
            QCoreApplication.translate("runners", "runner.ps1 terminó con {0}.").format(code)
        )


# --- Windows by SSH ---

# Where `runner.ps1` goes on the PC: the account's folder, where a
# session of OpenSSH starts. Deleted at the end.
REMOTE_PS1 = "consola-runner.ps1"


def _windows_remote(config: Config) -> ssh.Remote:
    """Return the Windows PC of the machine's settings."""
    return ssh.Remote(
        config.require("WINDOWS_RUNNER_HOST"),
        config.require("WINDOWS_RUNNER_USER"),
        ssh.resolve_identity(config.require("WINDOWS_RUNNER_KEY")),
        config.port("WINDOWS_RUNNER_PORT", 22),
    )


def _windows_by_ssh(ctx: TaskContext, arguments: list[str], tokens: str) -> None:
    """Run `runner.ps1` on a Windows PC with OpenSSH, tokens by stdin.

    The account is an administrator's: OpenSSH gives it its elevated
    session, which `runner.ps1` needs. The shell is `cmd`, the default
    of OpenSSH on Windows.
    """
    remote = _windows_remote(ctx.config)
    if not ssh.reachable(remote):
        raise TaskError(
            QCoreApplication.translate("runners", "No se entra a {0} con la llave {1}.").format(
                remote.target, remote.identity
            )
        )
    ssh.upload(ctx, remote, program(ctx, "runner.ps1"), REMOTE_PS1, make_parent=False)
    command = subprocess.list2cmdline(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", REMOTE_PS1, *arguments]
    )
    try:
        ssh.run(ctx, remote, command, stdin_text=tokens)
    finally:
        ssh.run(ctx, remote, f"del {REMOTE_PS1}", check=False, echo=False)


def _remote_build_tools(config: Config) -> bool | None:
    """Return whether the Windows PC of the settings has Build Tools.

    None if it is not reached.
    """
    vswhere = r"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
    # `cmd /c` drops the first and the last quote of a line with a
    # parenthesis between them: the outer pair is for it.
    command = (
        f'""{vswhere}" -latest -products * -requires '
        'Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath"'
    )
    try:
        remote = _windows_remote(config)
        if not ssh.reachable(remote):
            return None
        return bool(ssh.capture(remote, command, check=False).strip())
    except TaskError:
        return None


# --- atomic ---


def _linux_entry(ctx: TaskContext) -> Access:
    """Enter the machine of «Runner de Linux por SSH»."""
    return _ssh_entry(
        ctx,
        ctx.config.require("LINUX_RUNNER_HOST"),
        ctx.config.get("LINUX_RUNNER_USER") or "root",
        ctx.config.require("LINUX_RUNNER_KEY"),
        ctx.config.port("LINUX_RUNNER_PORT", 22),
    )


def _on_linux(ctx: TaskContext, machine: str, arguments: list[str], tokens: str) -> None:
    """Run `runner.py` by SSH or in the distro of this PC."""
    if machine == "wsl":
        distro = ctx.config.require("WSL_RUNNER_DISTRO")
        if HOST.system == "Windows":
            _in_wsl(ctx, distro, arguments, tokens)
        else:
            _in_container(ctx, distro, arguments, tokens)
        return
    _by_ssh(ctx, _linux_entry(ctx), arguments, tokens)


def runner_name(config: Config, machine: str) -> str:
    """Return the name of the runners of the machine: `<host>-linux`.

    It asks the machine, with no sudo: `runner.py` names them by its
    `hostname`, and `runner.ps1` by its COMPUTERNAME.
    """
    if machine == "ssh":
        return f"{ssh.capture(remote_of(config, machine), 'hostname').strip()}-linux"
    if machine == "wsl":
        # The container takes the name of this PC (`_container_files`).
        if HOST.system != "Windows":
            return f"{socket.gethostname()}-linux"
        distro = config.require("WSL_RUNNER_DISTRO")
        return f"{process.capture(_wsl(distro, 'hostname'), timeout=60.0).strip()}-linux"
    if machine == "windows_ssh":
        remote = _windows_remote(config)
        return f"{ssh.capture(remote, 'echo %COMPUTERNAME%').strip()}-windows"
    return f"{_computer()}-windows"


def remote_of(config: Config, machine: str) -> ssh.Remote:
    """Return a machine by SSH of «Máquinas de runners».

    `ssh` or `windows_ssh`, from the machine's settings; `TaskError` if
    a key is missing.
    """
    if machine == "windows_ssh":
        return _windows_remote(config)
    return ssh.Remote(
        config.require("LINUX_RUNNER_HOST"),
        config.get("LINUX_RUNNER_USER") or "root",
        ssh.resolve_identity(config.require("LINUX_RUNNER_KEY")),
        config.port("LINUX_RUNNER_PORT", 22),
    )


def _computer() -> str:
    """Return the name runner.ps1 gives this PC: its COMPUTERNAME."""
    return os.environ.get("COMPUTERNAME") or socket.gethostname()


def repositories_on(capture: Callable[..., str], login: str, runner: str) -> list[str]:
    """Return the repos of the account with a runner of that name."""
    gh = _gh()
    listed = capture(
        [*gh, "repo", "list", login, "--limit", "200", "--json", "name", "--jq", ".[].name"],
        timeout=60.0,
    ).split()
    found = []
    for repository in sorted(listed):
        try:
            names = capture(
                [*gh, "api", f"repos/{login}/{repository}/actions/runners"]
                + ["--jq", ".runners[].name"],
                timeout=30.0,
            ).split()
        except TaskError:
            continue
        if runner.lower() in {name.lower() for name in names}:
            found.append(repository)
    return found


# The keys each machine by SSH needs (`runners_status`).
_MACHINES = {
    "ssh": ("LINUX_RUNNER_HOST", "LINUX_RUNNER_KEY"),
    "windows_ssh": ("WINDOWS_RUNNER_HOST", "WINDOWS_RUNNER_USER", "WINDOWS_RUNNER_KEY"),
}


_JOBS = {
    "wsl": "WSL_RUNNER_JOBS",
    "ssh": "LINUX_RUNNER_JOBS",
    "windows": "WINDOWS_PC_RUNNER_JOBS",
    "windows_ssh": "WINDOWS_RUNNER_JOBS",
}


def _jobs(ctx: TaskContext, machine: str) -> int:
    """Return how many jobs the machine runs at a time."""
    raw = ctx.config.get(_JOBS[machine]) or "1"
    if not raw.isdigit() or int(raw) < 1:
        raise TaskError(
            QCoreApplication.translate(
                "runners", "La máquina corre al menos un job a la vez, no {0}."
            ).format(raw)
        )
    return int(raw)


_MEMORY = {
    "wsl": "WSL_RUNNER_MEMORY",
    "ssh": "LINUX_RUNNER_MEMORY",
    "windows": "WINDOWS_PC_RUNNER_MEMORY",
    "windows_ssh": "WINDOWS_RUNNER_MEMORY",
}
# runner.md of canone, «Memoria»: what the programs take if not given.
MEMORY = "90%"


def _memory(ctx: TaskContext, machine: str) -> str:
    """Return the memory the jobs of the machine take at most, together.

    As canone takes it: `4G`, `50%` (`services/memory.py`).
    """
    try:
        return memory.normalize(ctx.config.get(_MEMORY[machine]) or MEMORY)
    except ValueError as exc:
        raise TaskError(str(exc)) from exc


def _over_wsl(ctx: TaskContext, cap: str) -> None:
    """Warn if the jobs of «Linux local» may take more than WSL.

    WSL's cap holds first, so the jobs' would never be reached. A
    percentage is of WSL's, and never passes it.
    """
    if HOST.system != "Windows" or cap.endswith("%"):
        return
    target = wsl_config.path()
    text = target.read_text(encoding="utf-8") if target.is_file() else ""
    whole = wsl_config.limit(text)
    if memory.to_bytes(cap, whole) > whole:
        ctx.warn(
            QCoreApplication.translate(
                "runners",
                "Los jobs locales pueden tomar {0} GB, pero WSL tiene {1} GB: el tope que "
                "manda es el de WSL, «Memoria de WSL».",
            ).format(memory.gb(memory.to_bytes(cap, whole)), memory.gb(whole))
        )


def _install(
    ctx: TaskContext, machine: str, login: str, repositories: list[str], prepare: bool
) -> None:
    """Register on the machine those repos' runners, and only that.

    With `prepare`, it prepares the machine first: what only «Máquinas
    de runners» does, which also sets again how many jobs it runs at a
    time; with no repo, it only prepares. «Jobs propios» only registers,
    and canone's program stops if the machine is not prepared. On this
    PC a new runner takes the mode of its system
    (`services/own_runners.py`), also one chosen before it had a runner:
    on Windows, with `-Manual` unless it is `always`; on Linux, the mode
    is put again on the distro.
    """
    tokens = _tokens(ctx, login, repositories, "registration") if repositories else ""
    if machine in own_runners.SYSTEM_MACHINES["windows"]:
        windows = (
            ["install", "-Owner", login, "-Repositories", ",".join(repositories)]
            if repositories
            else ["prepare"]
        )
        if prepare:
            windows += (["-Prepare"] if repositories else []) + ["-Jobs", str(_jobs(ctx, machine))]
            windows += ["-Memory", _memory(ctx, machine)]
        if machine == "windows_ssh":
            _windows_by_ssh(ctx, windows, tokens)
        elif repositories and own_runners.mode(own_runners.WINDOWS) != "always":
            _on_windows(ctx, [*windows, "-Manual"], tokens)
        else:
            _on_windows(ctx, windows, tokens)
    else:
        linux = ["install", login, *repositories] if repositories else ["prepare"]
        if prepare:
            cap = _memory(ctx, machine)
            linux += (["--prepare"] if repositories else []) + ["--jobs", str(_jobs(ctx, machine))]
            linux += ["--memory", cap]
            if machine == "wsl":
                _over_wsl(ctx, cap)
        _on_linux(ctx, machine, linux, tokens)
    if not repositories:
        return
    # The new runner starts now as its mode says, not on the next start:
    # `-Manual` leaves it stopped, and WSL was just terminated.
    if machine == "wsl":
        distro = ctx.config.require("WSL_RUNNER_DISTRO")
        _wsl_power(ctx, distro, own_runners.saved_mode(own_runners.WSL))
    elif machine == "windows":
        own_runners.start("")


def _remove(
    ctx: TaskContext,
    machine: str,
    login: str,
    repositories: list[str],
    *,
    uninstall: bool,
) -> None:
    """Unregister those repos' runners from the machine.

    With `uninstall`, the program then takes the runners off the
    machine.
    """
    tokens = _tokens(ctx, login, repositories, "remove") if repositories else ""
    windows = ["remove", "-Owner", login]
    windows += ["-Repositories", ",".join(repositories)] if repositories else []
    windows += ["-Uninstall"] if uninstall else []
    if machine == "windows":
        _on_windows(ctx, windows, tokens)
    elif machine == "windows_ssh":
        _windows_by_ssh(ctx, windows, tokens)
    else:
        linux = ["remove", login, *repositories] + (["--uninstall"] if uninstall else [])
        _on_linux(ctx, machine, linux, tokens)
    # Without runners, nothing keeps the distro alive.
    if machine == "wsl" and uninstall:
        own_runners.forget_wsl(ctx.config.require("WSL_RUNNER_DISTRO"))


def _unregister(
    ctx: TaskContext,
    machine: str,
    login: str,
    repositories: list[str],
    runner: str,
    *,
    uninstall: bool,
) -> None:
    """Take those repos' runners off the machine, or only off GitHub.

    A machine that does not answer, that lost its data or whose program
    fails, still lets its runners go: GitHub deletes those of its name
    (`_forget`), and what was installed stays on the machine. So a
    machine one lost control of is left too. Nothing is asked: the log
    says it.
    """
    try:
        _remove(ctx, machine, login, repositories, uninstall=uninstall)
    except TaskError as exc:
        ctx.warn(str(exc))
        ctx.warn(
            QCoreApplication.translate(
                "runners",
                "{0} no dejó sus runners: se borran solo en GitHub, y lo instalado queda en la "
                "máquina.",
            ).format(_machine_label(machine))
        )
        _forget(ctx, login, repositories, runner)


def _forget(ctx: TaskContext, login: str, repositories: list[str], runner: str) -> None:
    """Delete on GitHub the runners of that name of those repos."""
    gh = _gh()
    for repository in repositories:
        listed = json.loads(
            ctx.capture(
                [*gh, "api", f"repos/{login}/{repository}/actions/runners", "--jq", ".runners"],
                timeout=30.0,
            )
            or "[]"
        )
        for found in listed:
            if str(found.get("name", "")).lower() != runner.lower():
                continue
            ctx.run(
                [*gh, "api", "-X", "DELETE"]
                + [f"repos/{login}/{repository}/actions/runners/{found['id']}"]
            )
            ctx.ok(
                QCoreApplication.translate("runners", "{0}: {1} borrado en GitHub.").format(
                    repository, runner
                )
            )


def _asks(values: dict[str, str], system: str) -> list[str]:
    """Return the RUNNER_ variables that ask for the system's runner."""
    return [
        variable
        for variable, value in values.items()
        if variable.startswith("RUNNER_")
        and canone.runner_system(value) == system
        and canone.runner_labels(value)
    ]


# --- «Máquinas de runners» ---


def _account(ctx: TaskContext, login: str) -> dict[str, tuple[bool, dict[str, str]]]:
    """Return each repo of the account: whether private, its variables.

    A repo whose variables cannot be read, as one where the account is
    not admin, is left out.
    """
    listed = json.loads(
        ctx.capture(
            [*_gh(), "repo", "list", login, "--limit", "200", "--json", "name,isPrivate"],
            timeout=60.0,
        )
    )
    found: dict[str, tuple[bool, dict[str, str]]] = {}
    for item in sorted(listed, key=lambda item: str(item["name"])):
        repository = str(item["name"])
        try:
            variables = json.loads(
                ctx.capture(
                    [*_gh(), "variable", "list", "--repo", f"{login}/{repository}"]
                    + ["--json", "name,value"],
                    timeout=30.0,
                )
            )
        except TaskError:
            continue
        values = {str(v["name"]): str(v["value"]) for v in variables}
        found[repository] = (bool(item["isPrivate"]), values)
    return found


def _to_github(
    ctx: TaskContext, login: str, system: str, account: dict[str, tuple[bool, dict[str, str]]]
) -> None:
    """Pass every job of the system to GitHub, in every repo.

    Each one is kept as waiting (`own_runners.wish`): it goes back to
    its runner when the system gets a machine (`_back`).
    """
    github = canone.RUNNERS[system][0]
    moved = []
    for repository, (_, values) in account.items():
        asking = _asks(values, system)
        if not asking:
            continue
        own_runners.wish(repository, own_runners.wished(repository) | set(asking))
        for variable in asking:
            ctx.run(
                [*_gh(), "variable", "set", variable, "--repo", f"{login}/{repository}"]
                + ["--body", github]
            )
            values[variable] = github
            moved.append(f"{repository}: {canone.job_name(variable)}")
    if moved:
        ctx.ok(
            QCoreApplication.translate("runners", "Pasan a GitHub: {0}.").format(", ".join(moved))
        )


def _back(
    ctx: TaskContext, login: str, system: str, account: dict[str, tuple[bool, dict[str, str]]]
) -> None:
    """Put back on their runner the waiting jobs of the system.

    Only in the private repos: a public one runs only on GitHub. Either
    way they stop waiting, and so does a variable the repo no longer
    has.
    """
    own = canone.RUNNERS[system][1]
    back = []
    for repository, (private, values) in account.items():
        waiting = own_runners.wished(repository)
        done = {
            variable
            for variable in waiting
            if variable not in values or canone.runner_system(values[variable]) == system
        }
        if not done:
            continue
        own_runners.wish(repository, waiting - done)
        for variable in sorted(done):
            if not private or variable not in values or canone.runner_labels(values[variable]):
                continue
            ctx.run(
                [*_gh(), "variable", "set", variable, "--repo", f"{login}/{repository}"]
                + ["--body", own]
            )
            values[variable] = own
            back.append(f"{repository}: {canone.job_name(variable)}")
    if back:
        ctx.ok(
            QCoreApplication.translate("runners", "Vuelven al runner propio: {0}.").format(
                ", ".join(back)
            )
        )


def _stays(ctx: TaskContext, system: str, new: str, again: bool) -> bool:
    """Return whether the system keeps its machine and is not touched.

    Not with `again`, nor when its distro no longer exists: that one is
    created and prepared.
    """
    if again or new != own_runners.machine(system) or new == own_runners.NONE:
        return False
    return new != "wsl" or own_runners.exists(ctx.config.get("WSL_RUNNER_DISTRO"))


def _move(
    ctx: TaskContext,
    login: str,
    system: str,
    new: str,
    account: dict[str, tuple[bool, dict[str, str]]],
    again: bool = False,
) -> None:
    """Put the runners of the system on `new`, and off the old one.

    The repos that get a runner are the private ones with a job that
    asks for it. The new machine registers them before the old one gives
    them up, and then the old one is uninstalled: no job waits with no
    runner. With no machine, every job of the system passes to GitHub
    first, also one left asking for a runner with no machine, and waits
    for one (`_to_github`); with one, those come back first (`_back`).
    The same machine is not touched: it is slow, on this PC it asks for
    the administrator, and if it does not answer it stops the other
    system's change. With `again` it is prepared again and registers
    what is missing; a distro that no longer exists is created and
    prepared anyway.
    """
    none = own_runners.NONE
    old = own_runners.machine(system)
    leaving = old not in (none, new)
    # The old one is not asked: it may not answer any more.
    runner = own_runners.runner(system)
    distro = ctx.config.get("WSL_RUNNER_DISTRO")
    if _stays(ctx, system, new, again):
        return
    if new == none:
        _to_github(ctx, login, system, account)
    else:
        # «Linux local» creates its distro if it does not exist.
        if new == "wsl" and not own_runners.exists(distro):
            create_machine(ctx, distro, ctx.config.get("WSL_RUNNER_DIR"))
        name = runner_name(ctx.config, new)
        if leaving and name.lower() == runner.lower():
            raise TaskError(
                QCoreApplication.translate(
                    "runners",
                    "{0} y {1} se llaman {2}: GitHub no distinguiría sus runners.",
                ).format(_machine_label(old), _machine_label(new), runner)
            )
        _back(ctx, login, system, account)
        wanting = [
            repository
            for repository, (private, values) in account.items()
            if private and _asks(values, system)
        ]
        # Only what GitHub lacks with its name: a runner left on it
        # while it did not answer registers anew (ADR-0302 of canone).
        have = repositories_on(ctx.capture, login, name) if wanting else []
        _install(ctx, new, login, [r for r in wanting if r not in have], prepare=True)
        own_runners.choose(system, new, name)
        ctx.ok(
            QCoreApplication.translate("runners", "{0}: {1}, con los runners de {2}.").format(
                _system_label(system),
                _machine_label(new),
                ", ".join(wanting) or QCoreApplication.translate("runners", "ninguno"),
            )
        )
    if not leaving:
        return
    found = repositories_on(ctx.capture, login, runner) if runner else []
    _unregister(ctx, old, login, found, runner, uninstall=True)
    if new == none:
        own_runners.choose(system, none, "")
    ctx.ok(QCoreApplication.translate("runners", "{0} dejada.").format(_machine_label(old)))


def runner_machines(
    ctx: TaskContext,
    linux: str = "",
    windows: str = "",
    again: bool = False,
    restart: bool = False,
    drop: bool = False,
    linux_mode: str = "",
    windows_mode: str = "",
) -> None:
    """Choose the machine of each system for the runners of every repo.

    Empty, none: it passes its jobs to GitHub and takes them off the one
    it had; another moves them (`_move`). «Linux local» first
    creates its distro if it does not exist. A system that keeps its
    machine is not touched, unless `again` prepares it again. On
    Windows, with «Linux local», «Memoria de WSL» goes to `.wslconfig`
    before anything (`settle_wsl`), and `restart` shuts WSL down at
    the end so it reads it (ADR-0135). With `drop`, the distro is
    deleted at the end, when it is not the machine of Linux. The mode of
    a system says when its runners of this PC run (`_put_mode`): with
    its machine elsewhere, or empty, it is left as it is. Nothing is
    asked: the log starts with what it will do to each system, the
    lines of «Al ejecutar» (`catalog.plan_lines`), and says what was
    done. GitHub is not asked when no system changes.
    """
    # Here: the catalog imports this module.
    from app.services.catalog import RUNNER_PLAN, plan_lines

    chosen = {"linux": linux, "windows": windows}
    for system, machine in chosen.items():
        if machine not in (own_runners.NONE, *own_runners.SYSTEM_MACHINES[system]):
            raise TaskError(f"{system}: {machine}")
    distro = ctx.config.get("WSL_RUNNER_DISTRO")
    if drop and (linux == "wsl" or not own_runners.exists(distro)):
        raise TaskError(
            QCoreApplication.translate(
                "runners", "La distro «{0}» no se borra: no existe o es la máquina de Linux."
            ).format(distro)
        )
    wsl = linux == "wsl" and HOST.system == "Windows"
    if restart and not wsl:
        raise TaskError(
            QCoreApplication.translate(
                "runners", "«Reiniciar WSL» va solo con «Linux local», en Windows."
            )
        )
    for system, line in plan_lines(RUNNER_PLAN, {**chosen, "again": again}):
        ctx.info(f"{system}. {line}.")
    modes = {
        own_runners.WSL: linux_mode if linux == "wsl" else "",
        own_runners.WINDOWS: windows_mode if windows == "windows" else "",
    }
    # What comes to this PC takes its mode as it installs (`_install`).
    for system, mode in modes.items():
        if mode and not own_runners.here(system):
            own_runners.save_mode(system, mode)
    changed = settle_wsl(ctx) if wsl else False
    moving = not all(_stays(ctx, system, machine, again) for system, machine in chosen.items())
    login = owner(ctx) if moving else ""
    account = _account(ctx, login) if moving else {}
    for system, machine in chosen.items():
        _move(ctx, login, system, machine, account, again)
    for system, mode in modes.items():
        if mode:
            _put_mode(ctx, system, mode)
    if restart:
        _restart_wsl(ctx)
    elif changed:
        ctx.info(
            QCoreApplication.translate(
                "runners",
                "WSL lo lee al arrancar: cuando se apaguen todas sus distros, o con «Reiniciar "
                "WSL».",
            )
        )
    if drop:
        drop_machine(ctx, distro)


def _system_label(system: str) -> str:
    """Return how a system reads: Linux, Windows."""
    return QCoreApplication.translate("canone", canone.SYSTEM_NAMES[system])


def _put_mode(ctx: TaskContext, system: str, wanted: str) -> None:
    """Put the runners of this PC of a system in another mode.

    `services/own_runners.py`. A system with no runner only saves it,
    and its first runner takes it on installing (`_install`). Changing
    the start of the services of Windows, to or from `always`, is
    `runner.ps1 mode`, and Windows asks for the administrator; the rest
    needs no administrator. Stopping cuts a running job.
    """
    on_windows = system == own_runners.WINDOWS
    distro = "" if on_windows else ctx.config.require("WSL_RUNNER_DISTRO")
    before = own_runners.mode(system, distro)
    if wanted == before:
        return
    present = own_runners.installed(system, distro)
    if on_windows:
        if present and "always" in (wanted, before):
            _on_windows(ctx, ["mode"] if wanted == "always" else ["mode", "-Manual"], "")
        own_runners.save_mode(system, wanted)
        if present and wanted != "always":
            own_runners.windows_now(wanted)
    else:
        if present:
            _wsl_power(ctx, distro, wanted)
        own_runners.save_mode(system, wanted)
    _power_said(ctx, "Windows" if on_windows else "Linux", wanted, present)


def settle_wsl(ctx: TaskContext) -> bool:
    """Write «Memoria de WSL» in `.wslconfig`; return if it changed.

    `services/wsl_config.py`: with `autoMemoryReclaim=dropCache`, for
    every distro. A value that is not a cap stops before anything. WSL
    reads it on its next start. «Distro de pruebas» writes it too.
    """
    target = wsl_config.path()
    before = target.read_text(encoding="utf-8") if target.is_file() else ""
    try:
        after = wsl_config.settled(before, ctx.config.get("WSL_MEMORY"))
    except ValueError as exc:
        raise TaskError(str(exc)) from exc
    whole = memory.gb(wsl_config.limit(after))
    if after == before:
        ctx.info(
            QCoreApplication.translate(
                "runners", "{0} ya dice que WSL toma a lo sumo {1} GB."
            ).format(target, whole)
        )
        return False
    target.write_text(after, encoding="utf-8")
    ctx.ok(
        QCoreApplication.translate(
            "runners", "{0}: WSL toma a lo sumo {1} GB y devuelve la caché a Windows."
        ).format(target, whole)
    )
    return True


def _restart_wsl(ctx: TaskContext) -> None:
    """Shut WSL down so it reads `.wslconfig`, and start the runners.

    It stops every distro, that of testing too, and starts the runners
    again as their mode asks. It stops first if the runner of «Distro
    local» is running a job.
    """
    distro = ctx.config.get("WSL_RUNNER_DISTRO")
    present = bool(distro) and own_runners.exists(distro)
    if present and busy(ctx, distro):
        raise TaskError(
            QCoreApplication.translate(
                "runners",
                "La distro {0} está corriendo un job de un runner: reinicia cuando termine.",
            ).format(distro)
        )
    ctx.info(QCoreApplication.translate("runners", "Se apaga WSL, con todas sus distros."))
    ctx.run(["wsl.exe", "--shutdown"], env=WSL_ENV)
    if present:
        own_runners.start_now(distro)
    target = wsl_config.path()
    whole = memory.gb(
        wsl_config.limit(target.read_text(encoding="utf-8") if target.is_file() else "")
    )
    ctx.ok(QCoreApplication.translate("runners", "WSL toma ahora a lo sumo {0} GB.").format(whole))


def _wsl_power(ctx: TaskContext, distro: str, wanted: str) -> None:
    """Put the distro, or the container on Linux, in the mode."""
    if HOST.system == "Windows":
        own_runners.wsl_mode(distro, wanted)
    else:
        _container_mode(ctx, distro, wanted)


def _power_said(ctx: TaskContext, system: str, wanted: str, present: bool) -> None:
    """Say the mode a system took, and if it waits for a runner."""
    label = QCoreApplication.translate("catalog", own_runners.MODE_LABELS[wanted])
    ctx.ok(QCoreApplication.translate("runners", "Runners de {0}: {1}.").format(system, label))
    if not present:
        ctx.info(
            QCoreApplication.translate(
                "runners",
                "Todavía no hay runners locales de {0}: el modo se aplica al instalar el primero.",
            ).format(system)
        )


def _container_mode(ctx: TaskContext, distro: str, wanted: str) -> None:
    """Put the container in the mode.

    Enabling its unit, or disabling it, takes sudo; starting and
    stopping it, only the polkit rule.
    """
    unit = own_runners.unit(distro)
    if wanted == "always":
        _enable(ctx, distro)
        as_root(ctx, ["systemctl", "start", unit])
        return
    if own_runners.mode(own_runners.WSL, distro) == "always":
        _disable(ctx, distro)
    own_runners.container_now(distro, wanted)


def _build_tools() -> bool | None:
    """Return whether this PC has the Build Tools with MSVC x64.

    The installers of Windows need them (runner.md of canone,
    «Windows»). None outside Windows, where it is not known.
    """
    if HOST.system != "Windows":
        return None
    vswhere = (
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
        / "Microsoft Visual Studio"
        / "Installer"
        / "vswhere.exe"
    )
    if not vswhere.is_file():
        return False
    found = subprocess.run(
        [str(vswhere), "-latest", "-products", "*", "-requires"]
        + ["Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
        capture_output=True,
        text=True,
        check=False,
    )
    return bool(found.stdout.strip())


def _windows_build_tools(config: Config) -> bool | None:
    """Return whether the PC of the runners of Windows has them.

    That of «Máquinas de runners»: this PC, looked for here; another,
    the Windows PC of the machine's settings, by SSH. None when there is
    none or it is not known.
    """
    chosen = own_runners.machine("windows")
    if chosen == "windows":
        return _build_tools()
    if chosen == "windows_ssh":
        return _remote_build_tools(config)
    return None


@dataclass(frozen=True)
class JobState:
    """What GitHub says of the open repo's jobs and runners.

    `values` are all its GitHub variables; `systems`, the system each
    job needs; `registered`, its runners.
    """

    repo: str
    found: dict[str, list[str]]
    systems: dict[str, str]
    values: dict[str, str]
    marks: Marks
    registered: list[dict[str, Any]]
    private: bool


def job_state(capture: Callable[..., str], root: Path, config: Config) -> JobState:
    """Return the repo's jobs, its GitHub variables and their boxes.

    The same for the panel, which draws the boxes, and for the task,
    which moves only those that can change.
    """
    repo, _ = _repo(root)
    found = canone.runner_variables(root)
    if not found:
        raise TaskError(
            QCoreApplication.translate(
                "runners", "Los workflows del repo no leen su runs-on de una variable RUNNER_."
            )
        )
    gh = _gh()
    listed = json.loads(
        capture([*gh, "variable", "list", "--repo", repo, "--json", "name,value"], timeout=30.0)
    )
    values = {item["name"]: item["value"] for item in listed}
    private = capture([*gh, "api", f"repos/{repo}", "--jq", ".private"], timeout=30.0)
    registered = json.loads(
        capture([*gh, "api", f"repos/{repo}/actions/runners", "--jq", ".runners"], timeout=30.0)
    )
    machines = {
        system: own_runners.machine(system) != own_runners.NONE
        for system in own_runners.SYSTEM_MACHINES
    }
    systems = canone.job_systems(root)
    marks = canone.job_marks(
        found,
        values,
        systems,
        private=private.strip() == "true",
        machines=machines,
        build_tools=_windows_build_tools(config) if "RUNNER_DESKTOP_WINDOWS" in found else None,
    )
    return JobState(repo, found, systems, values, marks, registered, private.strip() == "true")


def runner_jobs(
    ctx: TaskContext, ci: list[str] | None = None, release: list[str] | None = None
) -> None:
    """Put each checked job on its own runner, the rest on GitHub.

    Each job keeps its system: the box only chooses between GitHub's
    machine and the runner of its own. A job of a system with no machine
    passes to GitHub, if it still asked for its runner, and waits for
    one (`own_runners.wish`). Another job that cannot move
    (`canone.job_marks`) is left as it is. A variable GitHub lacks is
    created. Then the repo's runners follow its jobs (`_follow`).
    """
    state = job_state(ctx.capture, ctx.root, ctx.config)
    found, values, marks = state.found, state.values, state.marks
    chosen = set(ci or []) | set(release or [])
    name = state.repo.split("/", 1)[1]
    for system in own_runners.SYSTEM_MACHINES:
        if own_runners.machine(system) != own_runners.NONE:
            continue
        asking = [variable for variable in _asks(values, system) if variable in found]
        if not asking:
            continue
        own_runners.wish(name, own_runners.wished(name) | set(asking))
        github = canone.RUNNERS[system][0]
        for variable in asking:
            ctx.run([*_gh(), "variable", "set", variable, "--repo", state.repo, "--body", github])
            values[variable] = github
    for variable in found:
        if variable in values or not canone.published_job(variable, values):
            continue
        own = variable in chosen and variable not in marks.reasons
        wanted = canone.RUNNERS[state.systems[variable]][1 if own else 0]
        ctx.run([*_gh(), "variable", "set", variable, "--repo", state.repo, "--body", wanted])
        values[variable] = wanted
    for variable in found:
        # A job that cannot go to its runner stays where it is if
        # checked (`canone.job_marks`): only GitHub is always open.
        if variable in marks.disabled or (variable in chosen and variable in marks.reasons):
            continue
        system = canone.runner_system(values[variable])
        wanted = canone.RUNNERS[system][1 if variable in chosen else 0]
        if json.loads(values[variable]) == json.loads(wanted):
            continue
        ctx.run([*_gh(), "variable", "set", variable, "--repo", state.repo, "--body", wanted])
        values[variable] = wanted
    for variable in found:
        value = values.get(variable)
        where = (
            QCoreApplication.translate("runners", "runner propio")
            if value and canone.runner_labels(value)
            else QCoreApplication.translate("runners", "GitHub")
        )
        reason = marks.reasons.get(variable, "")
        system = canone.runner_system(value) if value else state.systems[variable]
        label = canone.job_label(variable, found[variable], system)
        ctx.info(f"{label}: {where}" + (f"  ({reason})" if reason else ""))
    for variable in sorted(set(values) - set(found)):
        if variable.startswith("RUNNER_"):
            ctx.warn(
                QCoreApplication.translate("runners", "{0} no es de ningún job.").format(variable)
            )
    _follow(ctx, state)


def _follow(ctx: TaskContext, state: JobState) -> None:
    """Register or remove the repo's runner of each system, as asked.

    On the machine of «Máquinas de runners»: a system with a job that
    asks for its runner gets it, and one with none gives it up. A system
    with no machine is left: none of its jobs can go to its runner
    (`canone.job_marks`). A public repo only gives them up.
    """
    login, name = state.repo.split("/", 1)
    jobs = {
        variable: state.values[variable] for variable in state.found if variable in state.values
    }
    have = canone.own_systems(state.registered)
    for system in own_runners.SYSTEM_MACHINES:
        machine = own_runners.machine(system)
        asks = bool(_asks(jobs, system)) and state.private
        if machine == own_runners.NONE or asks == (system in have):
            continue
        if asks:
            _install(ctx, machine, login, [name], prepare=False)
            ctx.ok(
                QCoreApplication.translate("runners", "Runner de {0} registrado en {1}.").format(
                    _system_label(system), _machine_label(machine)
                )
            )
        else:
            runner = own_runners.runner(system)
            _unregister(ctx, machine, login, [name], runner, uninstall=False)
            ctx.ok(
                QCoreApplication.translate(
                    "runners", "Runner de {0} quitado: ningún job lo pide."
                ).format(_system_label(system))
            )


def runners_ready(ctx: TaskContext) -> None:
    """Warn about each job whose runner of its own is not connected.

    The job would wait in GitHub's queue. `release.yml` runs `ci.yml`,
    so the jobs of both count; of the desktop matrix, only the systems
    the repo publishes.
    """
    repo, _ = _repo(ctx.root)
    gh = _gh()
    listed = json.loads(
        ctx.capture(
            [*gh, "variable", "list", "--repo", repo, "--json", "name,value"], timeout=30.0
        )
    )
    values = {item["name"]: item["value"] for item in listed}
    found = canone.runner_variables(ctx.root)
    used = {
        variable: values[variable]
        for variable in found
        if variable in values
        and (
            not variable.startswith("RUNNER_DESKTOP_")
            or values.get(variable.replace("RUNNER_", "RELEASE_")) == "true"
        )
    }
    if not any(canone.runner_labels(value) for value in used.values()):
        return
    runners = json.loads(
        ctx.capture(
            [*gh, "api", f"repos/{repo}/actions/runners", "--jq", ".runners"], timeout=30.0
        )
    )
    for variable in canone.waiting(used, runners):
        ctx.warn(
            QCoreApplication.translate(
                "runners",
                "{0} pide un runner propio {1}, y ninguno está conectado: el job espera "
                "en la cola.",
            ).format(canone.job_label(variable, found[variable]), used[variable])
        )


# --- the state of the runners and the queue ---

# The machines by SSH that «Estado de runners» asks: those of this
# PC have «Runners locales».
_SSH_MACHINES = ("ssh", "windows_ssh")


def parse_status(output: str) -> tuple[dict[str, int], dict[str, str]]:
    """Read `status` of runner.py or runner.ps1.

    Return its counts (`jobs`, `busy`, `waiting`) and the state of each
    repo's runner.
    """
    counts: dict[str, int] = {}
    states: dict[str, str] = {}
    for line in output.splitlines():
        words = line.split()
        if len(words) == 2 and words[0] in ("jobs", "busy", "waiting") and words[1].isdigit():
            counts[words[0]] = int(words[1])
        elif len(words) == 3 and words[0] == "runner":
            states[words[1]] = words[2]
    return counts, states


def _machine_status(ctx: TaskContext, machine: str) -> str:
    """Return what `status` prints on a machine by SSH."""
    if machine == "ssh":
        return _ask_linux(ctx, ["status"])
    return _ask_windows(ctx, ["status"])


def _ask_linux(ctx: TaskContext, arguments: list[str]) -> str:
    """Return what `runner.py` prints on the machine by SSH.

    It gets the script by stdin, after the password of sudo if the
    account is not root.
    """
    entry = _linux_entry(ctx)
    script = program(ctx, "runner.py").read_text(encoding="utf-8")
    return ssh.capture(
        entry.remote,
        entry.command(" ".join(["python3", "-", *map(ssh.quote, arguments)])),
        stdin_text=entry.stdin(script),
        timeout=60.0,
    )


def _ask_windows(ctx: TaskContext, arguments: list[str]) -> str:
    """Return what `runner.ps1` prints on the PC by SSH.

    It needs the file, deleted at the end.
    """
    remote = _windows_remote(ctx.config)
    ssh.upload(ctx, remote, program(ctx, "runner.ps1"), REMOTE_PS1, make_parent=False)
    command = subprocess.list2cmdline(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", REMOTE_PS1, *arguments]
    )
    try:
        return ssh.capture(remote, command, timeout=60.0)
    finally:
        ssh.run(ctx, remote, f"del {REMOTE_PS1}", check=False, echo=False)


def account_repositories(capture: Callable[..., str], login: str) -> list[str]:
    """Return the repos of the account, by name."""
    listed = capture(
        [*_gh(), "repo", "list", login, "--limit", "200", "--json", "name", "--jq", ".[].name"],
        timeout=60.0,
    )
    return sorted(listed.split())


def registered_runners(
    capture: Callable[..., str], login: str, repositories: list[str]
) -> dict[str, list[dict[str, Any]]]:
    """Return what GitHub says of the runners of each repo.

    Their name, `status` (online, offline) and `busy`. A repo whose
    runners cannot be read, as one where the account is not admin,
    has none.
    """
    found: dict[str, list[dict[str, Any]]] = {}
    for repository in repositories:
        try:
            answer = capture(
                [*_gh(), "api", f"repos/{login}/{repository}/actions/runners"]
                + ["--jq", ".runners"],
                timeout=30.0,
            )
        except TaskError:
            continue
        runners = json.loads(answer or "[]")
        if runners:
            found[repository] = runners
    return found


# The fields of a run that the state and the cancel show. `startedAt`
# is when its attempt started, running or waiting.
_RUN_FIELDS = "databaseId,workflowName,headBranch,startedAt,url,status,conclusion"
# How far back the runs are read. GitHub ends before that a run that
# waits or runs.
_RUN_DAYS = 14
# How many repos are asked at a time.
_AT_ONCE = 8
# A run of a tag of version: each one is of the same line as the others.
_VERSION_TAG = re.compile(r"^v\d")


def account_runs(
    capture: Callable[..., str], login: str, repositories: list[str]
) -> list[dict[str, Any]]:
    """Return the runs of those repos of the last days, oldest first.

    Each with its repo. A repo whose runs cannot be read has none. One
    with a job running is `in_progress`, although another waits.
    """
    # Out of the pool: without `gh` it stops, and does not read as no
    # runs.
    gh = _gh()
    since = (datetime.now(UTC) - timedelta(days=_RUN_DAYS)).date().isoformat()

    def read(repository: str) -> list[dict[str, Any]]:
        try:
            answer = capture(
                [*gh, "run", "list", "--repo", f"{login}/{repository}", "--limit", "100"]
                + ["--created", f">={since}", "--json", _RUN_FIELDS],
                timeout=30.0,
            )
        except TaskError:
            return []
        return [{**run, "repository": repository} for run in json.loads(answer or "[]")]

    def settle(run: dict[str, Any]) -> dict[str, Any]:
        # GitHub says `queued` of a run while one of its jobs waits,
        # also if another runs.
        if run.get("status") != "queued":
            return run
        where = f"repos/{login}/{run['repository']}/actions/runs/{run['databaseId']}/jobs"
        try:
            jobs = capture([*gh, "api", where, "--jq", ".jobs[].status"], timeout=30.0).split()
        except TaskError:
            return run
        return {**run, "status": "in_progress"} if "in_progress" in jobs else run

    with ThreadPoolExecutor(_AT_ONCE) as pool:
        listed = [run for found in pool.map(read, repositories) for run in found]
        runs = list(pool.map(settle, listed))
    return sorted(runs, key=lambda run: str(run.get("startedAt", "")))


def runs_in(runs: list[dict[str, Any]], status: str) -> list[dict[str, Any]]:
    """Return the runs in that status, of those of `account_runs`.

    `queued` waits for a runner: one of its own that is off, busy or
    missing, or GitHub's; `in_progress` runs, on either. `failed`, the
    latest first, has no later run of its workflow on its branch, or on
    another tag of version: that one says how it is now. One cancelled
    says nothing.
    """
    if status != "failed":
        return [run for run in runs if run.get("status") == status]
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    for run in runs:
        if run.get("conclusion") == "cancelled":
            continue
        branch = str(run.get("headBranch", ""))
        line = "v" if _VERSION_TAG.match(branch) else branch
        latest[run["repository"], str(run.get("workflowName", "")), line] = run
    failed = [r for r in latest.values() if r.get("conclusion") in ("failure", "timed_out")]
    return sorted(failed, key=lambda run: str(run.get("startedAt", "")), reverse=True)


def run_label(run: dict[str, Any]) -> str:
    """Return how a run reads: repo, workflow, branch, GitHub's id."""
    return QCoreApplication.translate("runners", "{0} · {1} · {2} · {3}").format(
        run["repository"],
        run.get("workflowName", ""),
        run.get("headBranch", ""),
        run.get("databaseId", ""),
    )


def run_since(run: dict[str, Any]) -> str:
    """Return since when a run runs or waits."""
    return QCoreApplication.translate("runners", "desde {0}").format(
        str(run.get("startedAt", "")).replace("T", " ").removesuffix("Z")
    )


def run_age(run: dict[str, Any], now: datetime) -> str:
    """Return how long ago a run started or began to wait."""
    minutes = int((now - datetime.fromisoformat(run["startedAt"])).total_seconds() // 60)
    if minutes < 60:
        return QCoreApplication.translate("runners", "hace {0} min").format(max(minutes, 0))
    if minutes < 24 * 60:
        return QCoreApplication.translate("runners", "hace {0} h").format(minutes // 60)
    return QCoreApplication.translate("runners", "hace {0} d").format(minutes // (24 * 60))


def runners_status(ctx: TaskContext) -> None:
    """Say how each machine of runners by SSH is set, and what waits.

    The machine, by `status` of canone's program: the jobs it runs at a
    time, the slots busy, the jobs that wait for one, and the service of
    each runner. GitHub, by the machine's runner name: whether each
    repo's runner is online and busy. Then the runs of the account that
    wait in GitHub's queue: «Gestionar jobs» opens or cancels them.
    """
    # Only the machines chosen in «Máquinas de runners»: the form shows
    # no other's data (`Setting.machine`).
    chosen = {own_runners.machine(system) for system in own_runners.SYSTEM_MACHINES}
    machines = [
        m for m in _SSH_MACHINES if m in chosen and all(ctx.config.get(k) for k in _MACHINES[m])
    ]
    login = owner(ctx)
    repositories = account_repositories(ctx.capture, login)
    registered = registered_runners(ctx.capture, login, repositories)
    if not machines:
        ctx.warn(
            QCoreApplication.translate(
                "runners",
                "«Máquinas de runners» no tiene una máquina por SSH con sus datos.",
            )
        )
    for machine in machines:
        _say_machine(ctx, machine, registered)
    runs = runs_in(account_runs(ctx.capture, login, repositories), "queued")
    if not runs:
        ctx.ok(QCoreApplication.translate("runners", "Ningún job espera en la cola de GitHub."))
        return
    ctx.warn(QCoreApplication.translate("runners", "En la cola de GitHub ({0})").format(len(runs)))
    now = datetime.now(UTC)
    for run in runs:
        parts = [run["repository"], run.get("workflowName", ""), run.get("headBranch", "")]
        ctx.info("  " + " · ".join([*parts, run_age(run, now)]))


def _say_machine(
    ctx: TaskContext, machine: str, registered: dict[str, list[dict[str, Any]]]
) -> None:
    """Say how a machine is and its runners, by what they need.

    First those with a fault, each with its own; then those that run a
    job, and last the free ones, on one line.
    """
    try:
        name = runner_name(ctx.config, machine)
        counts, states = parse_status(_machine_status(ctx, machine))
    except TaskError as exc:
        ctx.warn(
            QCoreApplication.translate("runners", "{0}: no contestó. {1}").format(
                _machine_label(machine), exc
            )
        )
        return
    title = _machine_label(machine)
    if "jobs" in counts:
        title = QCoreApplication.translate("runners", "{0} · {1} de {2} lugares ocupados").format(
            title, counts.get("busy", 0), counts["jobs"]
        )
        if counts.get("waiting"):
            title += QCoreApplication.translate("runners", " · {0} esperan lugar").format(
                counts["waiting"]
            )
    ctx.info(title)
    github = {
        repository: runner
        for repository, runners in registered.items()
        for runner in runners
        if str(runner.get("name", "")).lower() == name.lower()
    }
    if not states and not github:
        ctx.info(QCoreApplication.translate("runners", "  Sin runners."))
        return
    faults: list[str] = []
    busy: list[str] = []
    free: list[str] = []
    for repository in sorted(set(states) | set(github)):
        service = states.get(repository, QCoreApplication.translate("runners", "sin instalar"))
        runner = github.get(repository)
        if runner is None:
            seen = QCoreApplication.translate("runners", "GitHub no lo tiene")
        elif runner.get("status") != "online":
            seen = QCoreApplication.translate("runners", "GitHub lo ve desconectado")
        elif service not in ("active", "running"):
            seen = QCoreApplication.translate("runners", "GitHub lo ve conectado")
        else:
            (busy if runner.get("busy") else free).append(repository)
            continue
        faults.append(
            QCoreApplication.translate("runners", "    {0}: servicio {1}; {2}").format(
                repository, service, seen
            )
        )
    if faults:
        ctx.warn(
            QCoreApplication.translate("runners", "  Con problemas ({0}):").format(len(faults))
        )
        for fault in faults:
            ctx.warn(fault)
    else:
        ctx.ok(QCoreApplication.translate("runners", "  Con problemas: ninguno"))
    ctx.info(
        QCoreApplication.translate("runners", "  Corriendo: {0}").format(
            ", ".join(busy) or QCoreApplication.translate("runners", "ninguno")
        )
    )
    if free:
        ctx.info(
            QCoreApplication.translate("runners", "  Libres ({0}): {1}").format(
                len(free), ", ".join(free)
            )
        )


def _machine_label(machine: str) -> str:
    """Return how a machine of the runners reads."""
    return QCoreApplication.translate("catalog", MACHINE_LABELS[machine])


def manage_runs(
    ctx: TaskContext,
    action: str = "first",
    running: list[str] | None = None,
    queued: list[str] | None = None,
    failed: list[str] | None = None,
) -> None:
    """Put the checked runs ahead, cancel, rerun, show or open them.

    Each value is `<repo>#<run id>` (`catalog.RUNNING_RUNS`,
    `catalog.QUEUED_RUNS`, `catalog.FAILED_RUNS`).
    """
    chosen = [*(running or []), *(queued or []), *(failed or [])]
    if not chosen:
        ctx.ok(QCoreApplication.translate("runners", "No se marcó ningún job."))
        return
    if action == "first":
        _put_first(ctx, chosen)
    elif action == "rerun":
        _rerun(ctx, chosen)
    elif action == "log":
        _show_failed(ctx, chosen)
    elif action == "open":
        _open_runs(ctx, chosen)
    else:
        _cancel(ctx, chosen)


def _where(login: str, value: str) -> list[str]:
    """Return the arguments that name a run to `gh run`."""
    repository, _, run_id = value.partition("#")
    return [run_id, "--repo", f"{login}/{repository}"]


def _url(login: str, value: str) -> str:
    """Return the page of a run on GitHub."""
    repository, _, run_id = value.partition("#")
    return f"https://github.com/{login}/{repository}/actions/runs/{run_id}"


def _open_runs(ctx: TaskContext, chosen: list[str]) -> None:
    """Open the page of each run in the browser of the system."""
    login = owner(ctx)
    for value in chosen:
        url = _url(login, value)
        ctx.info(url)
        if not webbrowser.open(url):
            raise TaskError(
                QCoreApplication.translate("runners", "No se pudo abrir el navegador.")
            )


def _rerun(ctx: TaskContext, chosen: list[str]) -> None:
    """Run again the failed jobs of each run, and those they need."""
    login = owner(ctx)
    refused = [
        value
        for value in chosen
        if ctx.run([*_gh(), "run", "rerun", *_where(login, value), "--failed"], check=False) != 0
    ]
    if refused:
        raise TaskError(
            QCoreApplication.translate("runners", "GitHub no volvió a correr: {0}.").format(
                ", ".join(refused)
            )
        )
    ctx.ok(
        QCoreApplication.translate("runners", "Vuelve a correr lo que falló en {0}.").format(
            ", ".join(chosen)
        )
    )


def _show_failed(ctx: TaskContext, chosen: list[str]) -> None:
    """Log the step that failed of each failed job of each run."""
    login = owner(ctx)
    unread: list[str] = []
    for value in chosen:
        where = _where(login, value)
        ctx.info(f"{value}  {_url(login, value)}")
        try:
            printed = ctx.capture([*_gh(), "run", "view", *where, "--log-failed"], timeout=120.0)
        except TaskError as exc:
            ctx.warn(str(exc))
            unread.append(value)
            continue
        steps = failed_steps(printed)
        if not steps:
            ctx.warn(QCoreApplication.translate("runners", "GitHub no tiene log de lo que falló."))
        for job, lines in steps.items():
            ctx.warn(f"─── {job} ───")
            for line in lines:
                if line.startswith(_ERROR_MARK):
                    ctx.error(line.removeprefix(_ERROR_MARK))
                else:
                    ctx.info(line)
    if unread:
        raise TaskError(
            QCoreApplication.translate("runners", "Sin log: {0}.").format(", ".join(unread))
        )


# What GitHub's log marks: an error, and where the log of a step starts.
_ERROR_MARK = "##[error]"
_STEP_MARK = "##[group]Run "
# The time each line starts with, and the colors of a terminal.
_LOG_NOISE = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?|\x1b\[[\d;]*m")


def failed_steps(printed: str) -> dict[str, list[str]]:
    """Return, by job, the lines of the step that failed.

    From `gh run view --log-failed`: job, step, and time with the line,
    separated by tabs. When it does not know the step, `UNKNOWN STEP`,
    it prints the whole job: the step goes from its mark to the last
    error. A job with no error goes whole.
    """
    jobs: dict[str, list[str]] = {}
    for raw in printed.splitlines():
        parts = raw.split("\t", 2)
        if len(parts) == 3:
            jobs.setdefault(parts[0], []).append(_LOG_NOISE.sub("", parts[2]))
    for job, lines in jobs.items():
        errors = [i for i, line in enumerate(lines) if line.startswith(_ERROR_MARK)]
        if errors:
            starts = [i for i in range(errors[0]) if lines[i].startswith(_STEP_MARK)]
            jobs[job] = lines[starts[-1] if starts else 0 : errors[-1] + 1]
    return jobs


def _cancel(ctx: TaskContext, chosen: list[str]) -> None:
    """Cancel each run, whole.

    A queued run that started meanwhile is cancelled all the same, and
    one that ended is skipped: the list is of when the panel asked.
    """
    login = owner(ctx)
    cancelled = 0
    failed: list[str] = []
    for value in chosen:
        where = _where(login, value)
        if ctx.run([*_gh(), "run", "cancel", *where], check=False) == 0:
            cancelled += 1
        elif _ended(ctx, where):
            ctx.info(
                QCoreApplication.translate("runners", "{0} ya había terminado.").format(value)
            )
        else:
            failed.append(value)
    if failed:
        raise TaskError(
            QCoreApplication.translate(
                "runners", "{0} jobs cancelados. Sin cancelar: {1}."
            ).format(cancelled, ", ".join(failed))
        )
    ctx.ok(QCoreApplication.translate("runners", "{0} jobs cancelados.").format(cancelled))


def _ended(ctx: TaskContext, where: list[str]) -> bool:
    """Return whether GitHub says that the run ended."""
    try:
        status = ctx.capture(
            [*_gh(), "run", "view", *where, "--json", "status", "--jq", ".status"], timeout=30.0
        )
    except TaskError:
        return False
    return status.strip() == "completed"


def _put_first(ctx: TaskContext, chosen: list[str]) -> None:
    """Tell each machine of runners to take those runs first.

    `first` of canone's program (runner.md, «Jobs a la vez»). GitHub
    does not say on which machine a job waits, so all are told; one
    with none of them keeps its turns.
    """
    machines = [m for m in map(own_runners.machine, own_runners.SYSTEM_MACHINES) if m]
    if not machines:
        raise TaskError(
            QCoreApplication.translate(
                "runners", "«Máquinas de runners» no tiene ninguna máquina elegida."
            )
        )
    names = {value.partition("#")[2]: value for value in chosen}
    failed: list[str] = []
    for machine in machines:
        label = _machine_label(machine)
        try:
            printed = _first_on(ctx, machine, list(names))
        except TaskError as exc:
            ctx.warn(QCoreApplication.translate("runners", "{0}: {1}").format(label, exc))
            failed.append(label)
            continue
        if printed is None:
            continue
        waiting = parse_waits(printed)
        if not waiting:
            ctx.info(
                QCoreApplication.translate("runners", "{0}: ningún job espera lugar.").format(
                    label
                )
            )
            continue
        ctx.info(
            QCoreApplication.translate("runners", "{0}: esperan lugar, en este orden:").format(
                label
            )
        )
        for run_id in waiting:
            ctx.info(f"  {names.get(run_id, run_id)}")
    if failed:
        raise TaskError(
            QCoreApplication.translate("runners", "No cambió el orden en {0}.").format(
                ", ".join(failed)
            )
        )
    ctx.ok(
        QCoreApplication.translate("runners", "Los jobs marcados toman lugar antes que los demás.")
    )


def _first_on(ctx: TaskContext, machine: str, runs: list[str]) -> str | None:
    """Run `first` on the machine and return what it prints.

    None if it printed it in the log: on this Windows, elevated, and in
    the container of this Linux. The distro is not terminated after it,
    as `_in_wsl` does: its jobs run.
    """
    if machine == "ssh":
        return _ask_linux(ctx, ["first", *runs])
    if machine == "windows_ssh":
        return _ask_windows(ctx, ["first", "-Runs", ",".join(runs)])
    if machine == "windows":
        _on_windows(ctx, ["first", "-Runs", ",".join(runs)], "")
        return None
    distro = ctx.config.require("WSL_RUNNER_DISTRO")
    if HOST.system != "Windows":
        _in_container(ctx, distro, ["first", *runs], "")
        return None
    return process.capture(
        _wsl(distro, "python3", "-", "first", *runs),
        stdin_text=program(ctx, "runner.py").read_text(encoding="utf-8"),
        timeout=60.0,
    )


def parse_waits(output: str) -> list[str]:
    """Return the runs that wait for a slot, the next one first.

    From the `waits <run>` lines of `first`: a run with several jobs
    waiting is said once.
    """
    lines = [line.split() for line in output.splitlines()]
    return list(dict.fromkeys(w[1] for w in lines if len(w) == 2 and w[0] == "waits"))


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("runner_machines", runner_machines)
    registry.bind("runner_jobs", runner_jobs)
    registry.bind("runners_status", runners_status)
    registry.bind("manage_runs", manage_runs)
