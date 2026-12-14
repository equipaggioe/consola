"""Runners group: runners of GitHub Actions of their own.

runner.md of canone.

A machine takes the jobs of the private repos in place of GitHub's.
canone's `runner.py` prepares a Debian 13 machine, by SSH or in WSL,
and `runner.ps1` a Windows PC; Consola gets from GitHub the token of
each repo and gives it to them by stdin. Where each job runs is the
repo's RUNNER_<JOB> variable (repositorio.md of canone, «CI»), which
«Dónde corre» changes.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services import canone, process, ssh
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.registry import registry
from app.services.tasks.vps_release import _gh, _repo
from app.services.tasks.vps_setup import PYTHON, Access

# Where `runner.py` goes on the machine. Deleted at the end.
REMOTE = "/tmp/consola-runner.py"
# Runs the command elevated, with its stdin and its output in files:
# an elevated process takes no stdin from here.
_ELEVATE = r"""param([string] $Command, [string] $Tokens, [string] $Log)
$process = Start-Process -FilePath cmd.exe -Verb RunAs -Wait -PassThru -WindowStyle Hidden `
    -ArgumentList "/c $Command < `"$Tokens`" > `"$Log`" 2>&1"
exit $process.ExitCode
"""
MACHINES = ("ssh", "windows", "wsl")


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


def private_repositories() -> list[str]:
    """Return the private repos of the account.

    A runner of its own serves only them: a public repo runs only on
    GitHub, since anyone's pull request would run on the machine
    (repositorio.md of canone, «CI»).
    """
    gh = _gh()
    login = process.capture([*gh, "api", "user", "--jq", ".login"], timeout=30.0).strip()
    listed = process.capture(
        [*gh, "repo", "list", login, "--visibility", "private", "--limit", "200"]
        + ["--json", "name", "--jq", ".[].name"],
        timeout=30.0,
    )
    return sorted(listed.split())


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


def _chosen(repositories: list[str]) -> list[str]:
    if not repositories:
        raise TaskError(QCoreApplication.translate("runners", "No hay repositorios elegidos."))
    return repositories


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
    with tempfile.TemporaryDirectory() as folder:
        launcher = Path(folder) / "elevate.ps1"
        launcher.write_text(_ELEVATE, encoding="utf-8")
        secrets = Path(folder) / "tokens"
        secrets.write_text(tokens, encoding="ascii")
        log = Path(folder) / "runner.log"
        # Created here, the log is of this account: `>` of the elevated
        # cmd empties it and keeps its permissions.
        log.touch()
        command = subprocess.list2cmdline(
            [
                "powershell",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
                *arguments,
            ]
        )
        ctx.info(QCoreApplication.translate("runners", "Windows pide el administrador."))
        code = ctx.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(launcher)]
            + ["-Command", command, "-Tokens", str(secrets), "-Log", str(log)],
            check=False,
        )
        if log.is_file():
            for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
                ctx.info(ctx.mask(line))
        if code != 0:
            raise TaskError(
                QCoreApplication.translate("runners", "runner.ps1 terminó con {0}.").format(code)
            )


# --- atomic ---


def install_runner(
    ctx: TaskContext,
    machine: str = "ssh",
    host: str = "",
    user: str = "root",
    key: str = "",
    port: int = 22,
    distro: str = "",
    repositories: list[str] | None = None,
    jobs: int = 1,
    active_start: int = 8,
    active_end: int = 23,
    manual: bool = False,
    release: bool = False,
) -> None:
    """Register a runner of the machine in each chosen repo.

    On Linux, `jobs` is how many jobs the machine runs at a time, for
    every repo: the others wait. Run again, it sets it again.
    """
    chosen = _chosen(list(repositories or []))
    if jobs < 1:
        raise TaskError(
            QCoreApplication.translate("runners", "La máquina corre al menos un job a la vez.")
        )
    login = owner(ctx)
    tokens = _tokens(ctx, login, chosen, "registration")
    linux = ["install", login, *chosen, "--jobs", str(jobs)]
    if machine == "windows":
        arguments = ["install", "-Owner", login, "-Repositories", ",".join(chosen)]
        arguments += ["-ActiveStart", str(active_start), "-ActiveEnd", str(active_end)]
        arguments += ["-Manual"] * manual + ["-Release"] * release
        _on_windows(ctx, arguments, tokens)
    elif machine == "wsl":
        _in_wsl(ctx, distro, linux, tokens)
    else:
        _by_ssh(ctx, _ssh_entry(ctx, host, user, key, port), linux, tokens)
    ctx.ok(
        QCoreApplication.translate("runners", "Runner registrado en {0}.").format(
            ", ".join(chosen)
        )
    )


def remove_runner(
    ctx: TaskContext,
    machine: str = "ssh",
    host: str = "",
    user: str = "root",
    key: str = "",
    port: int = 22,
    distro: str = "",
    repositories: list[str] | None = None,
) -> None:
    """Unregister the runner of the machine from each chosen repo."""
    chosen = _chosen(list(repositories or []))
    login = owner(ctx)
    tokens = _tokens(ctx, login, chosen, "remove")
    if machine == "windows":
        _on_windows(ctx, ["remove", "-Owner", login, "-Repositories", ",".join(chosen)], tokens)
    elif machine == "wsl":
        _in_wsl(ctx, distro, ["remove", login, *chosen], tokens)
    else:
        _by_ssh(ctx, _ssh_entry(ctx, host, user, key, port), ["remove", login, *chosen], tokens)
    ctx.ok(
        QCoreApplication.translate("runners", "Runner quitado de {0}.").format(", ".join(chosen))
    )


def _services(ctx: TaskContext) -> list[str]:
    """Return the services of the runners of this Windows."""
    listed = ctx.capture(
        ["powershell", "-NoProfile", "-Command", "(Get-Service 'actions.runner.*').Name"],
        timeout=60.0,
    )
    return listed.split()


def run_runners(ctx: TaskContext, distro: str = "") -> None:
    """Keep the runners of this PC on while the tab is open.

    On the PC of development they run only while Consola starts them
    (runner.md of canone, «Windows»): it starts the services of
    `runner.ps1 -Manual` and, with a distro, keeps WSL alive by
    following the journal of its runners. WSL stops a distro when its
    last session ends, even with the runner running as a service.
    Closing the tab stops them.
    """
    services = _services(ctx) if HOST.system == "Windows" else []
    if not services and not distro:
        raise TaskError(QCoreApplication.translate("runners", "Esta PC no tiene runners."))

    def stop() -> None:
        for service in services:
            subprocess.run(["sc.exe", "stop", service], check=False, capture_output=True)

    ctx.on_cancel(stop)
    try:
        for service in services:
            ctx.run(["sc.exe", "start", service])
        if distro:
            ctx.run(
                _wsl(
                    distro, "journalctl", "--follow", "--no-hostname", "--unit", "actions.runner.*"
                ),
                check=False,
            )
        else:
            ctx.info(
                QCoreApplication.translate(
                    "runners", "Los runners corren hasta cerrar la pestaña."
                )
            )
            ctx.wait_cancelled()
    finally:
        stop()


def runner_jobs(ctx: TaskContext, jobs: list[str] | None = None, runner: str = "") -> None:
    """Show where each job of the repo runs, and move the chosen ones.

    A public repo runs only on GitHub.
    """
    repo, _ = _repo(ctx.root)
    found = canone.runner_variables(ctx.root)
    if not found:
        raise TaskError(
            QCoreApplication.translate(
                "runners", "Los workflows del repo no leen su runs-on de una variable RUNNER_."
            )
        )
    gh = _gh()
    listed = json.loads(
        ctx.capture(
            [*gh, "variable", "list", "--repo", repo, "--json", "name,value"], timeout=30.0
        )
    )
    values = {item["name"]: item["value"] for item in listed}
    chosen = list(jobs or [])
    if chosen:
        if runner not in canone.RUNNER_VALUES:
            raise TaskError(QCoreApplication.translate("runners", "Elige dónde corren."))
        private = ctx.capture([*gh, "api", f"repos/{repo}", "--jq", ".private"], timeout=30.0)
        if private.strip() != "true" and canone.runner_labels(runner):
            raise TaskError(
                QCoreApplication.translate(
                    "runners",
                    "{0} es público: corre solo en GitHub, porque el pull request de cualquiera "
                    "correría en la máquina.",
                ).format(repo)
            )
        for variable in chosen:
            ctx.run([*gh, "variable", "set", variable, "--repo", repo, "--body", runner])
            values[variable] = runner
    for variable, names in found.items():
        value = values.get(variable) or QCoreApplication.translate("runners", "falta")
        ctx.info(f"{variable}  {value}  ←  {', '.join(names)}")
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


def bind_all() -> None:
    """Register the group's functions in the catalog."""
    registry.bind("install_runner", install_runner)
    registry.bind("remove_runner", remove_runner)
    registry.bind("run_runners", run_runners)
    registry.bind("runner_jobs", runner_jobs)
