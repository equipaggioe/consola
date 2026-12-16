"""Runners group: runners of GitHub Actions of their own.

runner.md of canone.

A machine takes the jobs of the private repos in place of GitHub's.
canone's `runner.py` prepares a Debian 13 machine, by SSH or in WSL,
and `runner.ps1` a Windows PC; Consola gets from GitHub the token of
the open repo and gives it to them by stdin. Each button chooses the
machine: Linux by SSH or in WSL, Windows on this PC or by SSH; their
data are the machine's settings, kept for all of them. Where each job
runs is the repo's RUNNER_<JOB> variable (repositorio.md of canone,
«CI»), which «Jobs en el runner propio» changes.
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
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any

from PySide6.QtCore import QCoreApplication

from app.services import canone, own_runners, process, ssh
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


# --- in a container of this Linux ---
#
# «Linux en esta PC» on Linux: a Debian 13 booted by systemd-nspawn, as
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
        f"/etc/systemd/system/{unit}.d/consola.conf": (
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
        raise TaskError(
            QCoreApplication.translate(
                "runners",
                "Falta {0}: se instala con sudo apt install debootstrap systemd-container.",
            ).format(", ".join(missing))
        )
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
    as_root(ctx, ["systemctl", "disable", "--now", own_runners.unit(distro)], check=False)
    # Its folder, also if /var/lib/machines/<distro> points to another.
    home = str(MACHINES / distro)
    real = f'target=$(readlink -f {home}) && [ "$target" != / ] && rm -rf "$target" {home}'
    as_root(ctx, ["sh", "-c", real])
    as_root(ctx, ["rm", "-f", *_container_files(distro)])
    as_root(ctx, ["rm", "-rf", f"/etc/systemd/system/{own_runners.unit(distro)}.d"])
    as_root(ctx, ["systemctl", "daemon-reload"])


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
    """Delete the distro of «Linux en esta PC», with all it has."""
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
        raise TaskError(QCoreApplication.translate("runners", "Esta máquina no es Windows."))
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


def _repository(ctx: TaskContext, *, private: bool) -> tuple[str, str]:
    """Return the owner and the name of the open repo on GitHub.

    With `private`, a public repo stops: anyone's pull request would run
    on the machine (repositorio.md of canone, «CI»).
    """
    repo, _ = _repo(ctx.root)
    if private:
        answer = ctx.capture([*_gh(), "api", f"repos/{repo}", "--jq", ".private"], timeout=30.0)
        if answer.strip() != "true":
            raise TaskError(
                QCoreApplication.translate(
                    "runners",
                    "{0} es público: corre solo en GitHub, porque el pull request de cualquiera "
                    "correría en la máquina.",
                ).format(repo)
            )
    login, name = repo.split("/", 1)
    return login, name


def _linux_entry(ctx: TaskContext) -> Access:
    """Enter the machine of «Runner de Linux por SSH»."""
    return _ssh_entry(
        ctx,
        ctx.config.require("LINUX_RUNNER_HOST"),
        ctx.config.get("LINUX_RUNNER_USER") or "root",
        ctx.config.require("LINUX_RUNNER_KEY"),
        ctx.config.port("LINUX_RUNNER_PORT", 22),
    )


def _on_linux(
    ctx: TaskContext,
    machine: str,
    arguments: list[str],
    tokens: str,
    entry: Access | None = None,
) -> None:
    """Run `runner.py` by SSH or in the distro of this PC."""
    if machine == "wsl":
        distro = ctx.config.require("WSL_RUNNER_DISTRO")
        if HOST.system == "Windows":
            _in_wsl(ctx, distro, arguments, tokens)
        else:
            _in_container(ctx, distro, arguments, tokens)
        return
    _by_ssh(ctx, entry or _linux_entry(ctx), arguments, tokens)


def runner_name(config: Config, machine: str) -> str:
    """Return the name of the runners of the machine: `<host>-linux`.

    It asks the machine, with no sudo: `runner.py` names them by its
    `hostname`, and `runner.ps1` by its COMPUTERNAME.
    """
    if machine == "ssh":
        remote = ssh.Remote(
            config.require("LINUX_RUNNER_HOST"),
            config.get("LINUX_RUNNER_USER") or "root",
            ssh.resolve_identity(config.require("LINUX_RUNNER_KEY")),
            config.port("LINUX_RUNNER_PORT", 22),
        )
        return f"{ssh.capture(remote, 'hostname').strip()}-linux"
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


def others_on(config: Config, root: Path, machine: str) -> list[str]:
    """Return the other repos with their runner on the machine.

    Only without them can the machine be uninstalled, unless their
    runners are removed too.
    """
    repo, _ = _repo(root)
    login, name = repo.split("/", 1)
    found = repositories_on(process.capture, login, runner_name(config, machine))
    return [repository for repository in found if repository != name]


# The machines «Quitar runner propio» can offer, with the keys each
# needs.
_MACHINES = {
    "wsl": ("WSL_RUNNER_DISTRO",),
    "ssh": ("LINUX_RUNNER_HOST", "LINUX_RUNNER_KEY"),
    "windows": (),
    "windows_ssh": ("WINDOWS_RUNNER_HOST", "WINDOWS_RUNNER_USER", "WINDOWS_RUNNER_KEY"),
}


def installed_machines(config: Config, root: Path) -> list[str]:
    """Return the machines where the open repo has its runner.

    GitHub says the names of the repo's runners, and each machine its
    own (`runner_name`). A machine without its data, or that does not
    answer, is left out: removing from it would fail too.
    """
    repo, _ = _repo(root)
    names = process.capture(
        [*_gh(), "api", f"repos/{repo}/actions/runners", "--jq", ".runners[].name"],
        timeout=30.0,
    )
    registered = set(names.lower().split())
    found = []
    for machine, keys in _MACHINES.items():
        if machine == "windows" and HOST.system != "Windows":
            continue
        if not all(config.get(key) for key in keys):
            continue
        try:
            name = runner_name(config, machine)
        except TaskError:
            continue
        if name.lower() in registered:
            found.append(machine)
    return found


def _jobs(ctx: TaskContext, machine: str) -> int:
    """Return how many jobs the machine of Linux runs at a time."""
    raw = ctx.config.get("WSL_RUNNER_JOBS" if machine == "wsl" else "LINUX_RUNNER_JOBS") or "1"
    if not raw.isdigit() or int(raw) < 1:
        raise TaskError(
            QCoreApplication.translate(
                "runners", "La máquina corre al menos un job a la vez, no {0}."
            ).format(raw)
        )
    return int(raw)


def install_runner(ctx: TaskContext, machine: str = "ssh", create: bool = False) -> None:
    """Prepare the machine and register the runner of the open repo.

    Both are idempotent: run again, it prepares again and registers only
    what is missing. On Linux it also sets again how many jobs the
    machine runs at a time. On this PC the runner takes the mode of its
    system, «Runners de esta PC» (`services/own_runners.py`), also one
    chosen before it had a runner: on Windows, with `-Manual` unless it
    is `always`; on Linux, the mode is put again on the distro. With
    `create`, «Linux en esta PC» first creates its distro
    (`create_machine`).
    """
    login, name = _repository(ctx, private=True)
    if machine == "wsl" and create:
        create_machine(
            ctx, ctx.config.require("WSL_RUNNER_DISTRO"), ctx.config.get("WSL_RUNNER_DIR")
        )
    tokens = _tokens(ctx, login, [name], "registration")
    windows = ["install", "-Owner", login, "-Repositories", name]
    if machine == "windows":
        always = own_runners.mode(own_runners.WINDOWS) == "always"
        _on_windows(ctx, windows if always else [*windows, "-Manual"], tokens)
    elif machine == "windows_ssh":
        _windows_by_ssh(ctx, windows, tokens)
    else:
        jobs = _jobs(ctx, machine)
        _on_linux(ctx, machine, ["install", login, name, "--jobs", str(jobs)], tokens)
    # The new runner starts now as its mode says, not on the next start:
    # `-Manual` leaves it stopped, and WSL was just terminated.
    if machine == "wsl":
        distro = ctx.config.require("WSL_RUNNER_DISTRO")
        _wsl_power(ctx, distro, own_runners.saved_mode(own_runners.WSL))
    elif machine == "windows":
        own_runners.start("")
    ctx.ok(QCoreApplication.translate("runners", "Runner registrado en {0}.").format(name))


def _remove(
    ctx: TaskContext,
    machine: str,
    login: str,
    repositories: list[str],
    *,
    uninstall: bool,
    entry: Access | None = None,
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
        _on_linux(ctx, machine, linux, tokens, entry)
    # Without runners, nothing keeps the distro alive.
    if machine == "wsl" and uninstall:
        own_runners.forget_wsl(ctx.config.require("WSL_RUNNER_DISTRO"))


def remove_runner(
    ctx: TaskContext,
    machine: str = "ssh",
    every: bool = False,
    uninstall: bool = False,
    drop: bool = False,
) -> None:
    """Unregister the runner of the open repo from the machine.

    With `every`, the runners of every repo of the account that GitHub
    sees on that machine, by its name. With `uninstall`, the program
    then takes the runners off the machine; it fails, and removes
    nothing, if another repo keeps its runner there. With `drop` too,
    «Linux en esta PC» then deletes its distro (`drop_machine`). A
    public repo can remove the runner it should not have had.
    """
    login, name = _repository(ctx, private=False)
    entry = _linux_entry(ctx) if machine == "ssh" else None
    repositories = [name]
    if every or uninstall:
        runner = runner_name(ctx.config, machine)
        found = repositories_on(ctx.capture, login, runner)
        ctx.info(
            QCoreApplication.translate("runners", "{0} sirve a: {1}.").format(
                runner, ", ".join(found) or QCoreApplication.translate("runners", "ninguno")
            )
        )
        others = [repository for repository in found if repository != name]
        if every:
            repositories = found
        elif others:
            raise TaskError(
                QCoreApplication.translate(
                    "runners",
                    "La máquina no se desinstala: quedan los runners de {0}. Marca «Quitar los "
                    "runners de todos los repos».",
                ).format(", ".join(others))
            )
        elif name not in found:
            repositories = list[str]()
    if not repositories and not uninstall:
        ctx.ok(QCoreApplication.translate("runners", "La máquina no tiene runners que quitar."))
        return
    _remove(ctx, machine, login, repositories, uninstall=uninstall, entry=entry)
    if repositories:
        ctx.ok(
            QCoreApplication.translate("runners", "Runner quitado de {0}.").format(
                ", ".join(repositories)
            )
        )
    if uninstall:
        ctx.ok(QCoreApplication.translate("runners", "Máquina desinstalada."))
        if machine == "wsl" and drop:
            drop_machine(ctx, ctx.config.require("WSL_RUNNER_DISTRO"))


def create_distro(ctx: TaskContext) -> None:
    """Create the distro of «Linux en esta PC», with no repo (ADR-0109).

    The same as the box «Crear distro» of «Instalar runner propio»,
    without registering a runner.
    """
    create_machine(ctx, ctx.config.require("WSL_RUNNER_DISTRO"), ctx.config.get("WSL_RUNNER_DIR"))


def uninstall_machine(ctx: TaskContext, machine: str = "ssh", drop: bool = False) -> None:
    """Take every runner off the machine and uninstall it (ADR-0109).

    With no repo: the runners of every repo of the account that GitHub
    sees on that machine, by its name. The same as «Quitar runner
    propio» with «Quitar runners de todos los repos» and «Desinstalar
    máquina», and `drop` as its «Borrar distro». The machine's runner
    name is typed to confirm. A distro with no runner is deleted without
    uninstalling: there is nothing to take off, and maybe no program.
    """
    entry = _linux_entry(ctx) if machine == "ssh" else None
    login = owner(ctx)
    runner = runner_name(ctx.config, machine)
    found = repositories_on(ctx.capture, login, runner)
    drop = drop and machine == "wsl"
    distro = ctx.config.require("WSL_RUNNER_DISTRO") if drop else ""
    ctx.info(
        QCoreApplication.translate("runners", "{0} sirve a: {1}.").format(
            runner, ", ".join(found) or QCoreApplication.translate("runners", "ninguno")
        )
    )
    question = (
        QCoreApplication.translate(
            "runners",
            "Escribe {0} para quitar sus runners, desinstalar la máquina y borrar la distro "
            "{1} con todo lo que tiene.",
        ).format(runner, distro)
        if drop
        else QCoreApplication.translate(
            "runners", "Escribe {0} para quitar sus runners y desinstalar la máquina."
        ).format(runner)
    )
    if not ctx.confirm(question, danger=True, expect=runner):
        ctx.warn(QCoreApplication.translate("runners", "Cancelado: no se quitó nada."))
        return
    if found or not drop:
        _remove(ctx, machine, login, found, uninstall=True, entry=entry)
        if found:
            ctx.ok(
                QCoreApplication.translate("runners", "Runner quitado de {0}.").format(
                    ", ".join(found)
                )
            )
        ctx.ok(QCoreApplication.translate("runners", "Máquina desinstalada."))
    if drop:
        drop_machine(ctx, distro)


def runners_power(ctx: TaskContext, windows: str = "", wsl: str = "") -> None:
    """Put the runners of this PC of each system in its mode.

    `services/own_runners.py`. An empty mode is a system the panel does
    not show: Windows outside Windows. A system with no runner only
    saves it, and its first runner takes it on installing
    (`install_runner`). Changing the start of the services of Windows,
    to or from `always`, is `runner.ps1 mode`, and Windows asks for the
    administrator; the rest needs no administrator. Stopping cuts a
    running job.
    """
    if windows in own_runners.MODES:
        present = own_runners.installed(own_runners.WINDOWS, "")
        if present and (windows == "always") != (
            own_runners.mode(own_runners.WINDOWS) == "always"
        ):
            _on_windows(ctx, ["mode"] if windows == "always" else ["mode", "-Manual"], "")
        own_runners.save_mode(own_runners.WINDOWS, windows)
        if present and windows != "always":
            own_runners.windows_now(windows)
        _power_said(ctx, "Windows", windows, present)
    if wsl in own_runners.MODES:
        distro = ctx.config.require("WSL_RUNNER_DISTRO")
        present = own_runners.installed(own_runners.WSL, distro)
        if present:
            _wsl_power(ctx, distro, wsl)
        own_runners.save_mode(own_runners.WSL, wsl)
        _power_said(ctx, "Linux", wsl, present)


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
                "Esta PC todavía no tiene runners de {0}: el modo se aplica al instalar el "
                "primero.",
            ).format(system)
        )


def _container_mode(ctx: TaskContext, distro: str, wanted: str) -> None:
    """Put the container in the mode.

    Enabling its unit, or disabling it, takes sudo; starting and
    stopping it, only the polkit rule.
    """
    unit = own_runners.unit(distro)
    if wanted == "always":
        # The unit is wanted by machines.target, which Debian enables;
        # not every Linux does.
        as_root(ctx, ["systemctl", "enable", "machines.target"])
        as_root(ctx, ["systemctl", "enable", "--now", unit])
        return
    if own_runners.mode(own_runners.WSL, distro) == "always":
        as_root(ctx, ["systemctl", "disable", unit])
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


def _windows_build_tools(registered: list[dict[str, Any]], config: Config) -> bool | None:
    """Return whether the PC of the repo's Windows runner has them.

    `runner.ps1` names it `<PC>-windows`: if it is this PC's, they are
    looked for here; if it is another's, on the Windows PC of the
    machine's settings, by SSH. None when it is not known.
    """
    names = {
        str(runner.get("name", "")).lower()
        for runner in registered
        if "windows" in {str(label["name"]).lower() for label in runner.get("labels", [])}
    }
    if not names:
        return None
    if f"{_computer()}-windows".lower() in names:
        return _build_tools()
    if config.get("WINDOWS_RUNNER_HOST"):
        return _remote_build_tools(config)
    return None


def job_state(
    capture: Callable[..., str], root: Path, config: Config
) -> tuple[str, dict[str, list[str]], dict[str, str], Marks]:
    """Return the repo, its jobs, its GitHub variables and their boxes.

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
    marks = canone.job_marks(
        found,
        values,
        private=private.strip() == "true",
        registered=registered,
        build_tools=(
            _windows_build_tools(registered, config) if "RUNNER_DESKTOP_WINDOWS" in found else None
        ),
    )
    return repo, found, values, marks


def runner_jobs(
    ctx: TaskContext, ci: list[str] | None = None, release: list[str] | None = None
) -> None:
    """Put each checked job on its own runner, the rest on GitHub.

    Each job keeps its system: the box only chooses between GitHub's
    machine and the runner of its own. A job that cannot move
    (`canone.job_marks`) is left as it is.
    """
    repo, found, values, marks = job_state(ctx.capture, ctx.root, ctx.config)
    chosen = set(ci or []) | set(release or [])
    for variable in found:
        # A job that cannot go to its runner stays where it is if
        # checked (`canone.job_marks`): only GitHub is always open.
        if variable in marks.disabled or (variable in chosen and variable in marks.reasons):
            continue
        system = canone.runner_system(values[variable])
        wanted = canone.RUNNERS[system][1 if variable in chosen else 0]
        if json.loads(values[variable]) == json.loads(wanted):
            continue
        ctx.run([*_gh(), "variable", "set", variable, "--repo", repo, "--body", wanted])
        values[variable] = wanted
    for variable in found:
        value = values.get(variable)
        where = (
            QCoreApplication.translate("runners", "runner propio")
            if value and canone.runner_labels(value)
            else QCoreApplication.translate("runners", "GitHub")
        )
        reason = marks.reasons.get(variable, "")
        ctx.info(f"{marks.labels[variable]}: {where}" + (f"  ({reason})" if reason else ""))
    for variable in sorted(set(values) - set(found)):
        if variable.startswith("RUNNER_"):
            ctx.warn(
                QCoreApplication.translate("runners", "{0} no es de ningún job.").format(variable)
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
    used = {
        variable: values[variable]
        for variable in canone.runner_variables(ctx.root)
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
            ).format(variable, used[variable])
        )


def prepare_machine(ctx: TaskContext, machine: str = "ssh", create: bool = False) -> None:
    """Prepare the machine for its runners and register none (ADR-0109).

    What «Instalar runner propio» does to the machine, with no repo:
    `runner.py prepare` or `runner.ps1 prepare` of canone. The pair of
    «Desinstalar máquina»: a new machine is ready before its first
    runner, and one whose programs changed in canone takes them. On
    Linux it also sets how many jobs the machine runs at a time. With
    `create`, «Linux en esta PC» first creates its distro.
    """
    if machine == "wsl" and create:
        create_machine(
            ctx, ctx.config.require("WSL_RUNNER_DISTRO"), ctx.config.get("WSL_RUNNER_DIR")
        )
    if machine == "windows":
        _on_windows(ctx, ["prepare"], "")
    elif machine == "windows_ssh":
        _windows_by_ssh(ctx, ["prepare"], "")
    else:
        _on_linux(ctx, machine, ["prepare", "--jobs", str(_jobs(ctx, machine))], "")
    ctx.ok(QCoreApplication.translate("runners", "Máquina lista para sus runners."))


# --- the state of the runners and the queue ---

# The machines by SSH that «Estado de los runners» asks: those of this
# PC have «Runners de esta PC».
_SSH_MACHINES = ("ssh", "windows_ssh")


def parse_status(output: str) -> tuple[dict[str, int], dict[str, str]]:
    """Read `status` of runner.py or runner.ps1.

    Return its counts (`jobs`, `busy`, `waiting`; Windows has none) and
    the state of each repo's runner.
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
    """Return what `status` prints on a machine by SSH.

    Linux gets the script by stdin, after the password of sudo if it
    is not root; Windows needs the file, deleted at the end.
    """
    if machine == "ssh":
        entry = _linux_entry(ctx)
        script = program(ctx, "runner.py").read_text(encoding="utf-8")
        return ssh.capture(
            entry.remote,
            entry.command("python3 - status"),
            stdin_text=entry.stdin(script),
            timeout=60.0,
        )
    remote = _windows_remote(ctx.config)
    ssh.upload(ctx, remote, program(ctx, "runner.ps1"), REMOTE_PS1, make_parent=False)
    command = subprocess.list2cmdline(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", REMOTE_PS1, "status"]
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


# The fields of a run in GitHub's queue that the state and the cancel
# show.
_RUN_FIELDS = "databaseId,workflowName,headBranch,createdAt,url"


def queued_runs(
    capture: Callable[..., str], login: str, repositories: list[str]
) -> list[dict[str, Any]]:
    """Return the runs of those repos that wait in GitHub's queue.

    Each with its repo, the oldest first. A queued run waits for a
    runner: one of its own that is off, busy or missing, or GitHub's.
    """
    runs: list[dict[str, Any]] = []
    for repository in repositories:
        try:
            answer = capture(
                [*_gh(), "run", "list", "--repo", f"{login}/{repository}"]
                + ["--status", "queued", "--json", _RUN_FIELDS],
                timeout=30.0,
            )
        except TaskError:
            continue
        runs += [{**run, "repository": repository} for run in json.loads(answer or "[]")]
    return sorted(runs, key=lambda run: str(run.get("createdAt", "")))


def run_label(run: dict[str, Any]) -> str:
    """Return how a queued run reads: repo, workflow, branch, since."""
    return QCoreApplication.translate("runners", "{0} · {1} · {2} · desde {3}").format(
        run["repository"],
        run.get("workflowName", ""),
        run.get("headBranch", ""),
        str(run.get("createdAt", "")).replace("T", " ").removesuffix("Z"),
    )


def runners_status(ctx: TaskContext) -> None:
    """Say how each machine of runners by SSH is set, and what waits.

    The machine, by `status` of canone's program: the jobs it runs at a
    time, the slots busy, the jobs that wait for one, and the service of
    each runner. GitHub, by the machine's runner name: whether each
    repo's runner is online and busy. Then the runs of the account that
    wait in GitHub's queue: they can be cancelled with «Cancelar jobs en
    espera».
    """
    machines = [m for m in _SSH_MACHINES if all(ctx.config.get(k) for k in _MACHINES[m])]
    login = owner(ctx)
    repositories = account_repositories(ctx.capture, login)
    registered = registered_runners(ctx.capture, login, repositories)
    if not machines:
        ctx.warn(
            QCoreApplication.translate(
                "runners", "La configuración de la máquina no tiene runners por SSH."
            )
        )
    for machine in machines:
        _say_machine(ctx, machine, registered)
    runs = queued_runs(ctx.capture, login, repositories)
    if not runs:
        ctx.ok(QCoreApplication.translate("runners", "Ningún job espera en la cola de GitHub."))
        return
    ctx.warn(
        QCoreApplication.translate("runners", "{0} esperan en la cola de GitHub:").format(
            len(runs)
        )
    )
    for run in runs:
        ctx.info(f"  {run_label(run)}  {run.get('url', '')}")


def _say_machine(
    ctx: TaskContext, machine: str, registered: dict[str, list[dict[str, Any]]]
) -> None:
    """Say how a machine is set and what GitHub says of its runners."""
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
    ctx.info(f"{_machine_label(machine)} ({name})")
    if "jobs" in counts:
        ctx.info(
            QCoreApplication.translate(
                "runners", "  {0} jobs a la vez: {1} corriendo, {2} esperando lugar."
            ).format(counts["jobs"], counts.get("busy", 0), counts.get("waiting", 0))
        )
    github = {
        repository: runner
        for repository, runners in registered.items()
        for runner in runners
        if str(runner.get("name", "")).lower() == name.lower()
    }
    for repository in sorted(set(states) | set(github)):
        service = states.get(repository, QCoreApplication.translate("runners", "sin instalar"))
        runner = github.get(repository)
        if runner is None:
            seen = QCoreApplication.translate("runners", "GitHub no lo tiene")
        elif runner.get("status") != "online":
            seen = QCoreApplication.translate("runners", "desconectado")
        elif runner.get("busy"):
            seen = QCoreApplication.translate("runners", "conectado, corriendo un job")
        else:
            seen = QCoreApplication.translate("runners", "conectado, libre")
        line = QCoreApplication.translate("runners", "  {0}: servicio {1}; {2}").format(
            repository, service, seen
        )
        if service in ("active", "running") and runner and runner.get("status") == "online":
            ctx.ok(line)
        else:
            ctx.warn(line)
    if not states and not github:
        ctx.info(QCoreApplication.translate("runners", "  Sin runners."))


def _machine_label(machine: str) -> str:
    """Return how the catalog names a machine of the runners."""
    labels = {
        "ssh": QT_TRANSLATE_NOOP("catalog", "Linux por SSH"),
        "windows_ssh": QT_TRANSLATE_NOOP("catalog", "Windows por SSH"),
    }
    return QCoreApplication.translate("catalog", labels.get(machine, machine))


def cancel_queued(ctx: TaskContext, runs: list[str] | None = None) -> None:
    """Cancel the checked runs that wait in GitHub's queue.

    Each value is `<repo>#<run id>` (`catalog.QUEUED_RUNS`). A run that
    started meanwhile is cancelled all the same: `gh run cancel` stops
    it.
    """
    login = owner(ctx)
    chosen = runs or []
    if not chosen:
        ctx.ok(QCoreApplication.translate("runners", "No se marcó ningún job."))
        return
    for value in chosen:
        repository, _, run_id = value.partition("#")
        ctx.run([*_gh(), "run", "cancel", run_id, "--repo", f"{login}/{repository}"])
    ctx.ok(QCoreApplication.translate("runners", "{0} jobs cancelados.").format(len(chosen)))


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("install_runner", install_runner)
    registry.bind("remove_runner", remove_runner)
    registry.bind("runner_jobs", runner_jobs)
    registry.bind("runners_power", runners_power)
    registry.bind("create_distro", create_distro)
    registry.bind("uninstall_machine", uninstall_machine)
    registry.bind("prepare_machine", prepare_machine)
    registry.bind("runners_status", runners_status)
    registry.bind("cancel_queued", cancel_queued)
