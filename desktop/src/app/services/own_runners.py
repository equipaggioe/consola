"""The runners of this PC: when they run.

runner.md of canone, «Windows» and «WSL». Each system of this PC has one
mode for all its runners, of every repo, saved in QSettings:

- `always`: they run from the start of the PC. The services of Windows
  start with it, and a task of this account keeps the distro of WSL
  alive from its logon: WSL stops a distro when its last session ends,
  even with the runner running as a service. On Linux, the container's
  unit starts with the system.
- `consola`: they run while Consola is open. The services do not start
  with Windows and this account starts and stops them; a session of
  Consola keeps the distro alive. On Linux, Consola starts and stops the
  container, which a polkit rule lets this account do.
- `off`: they do not run until the mode changes.

«Linux local» is a distro of WSL on Windows, and on Linux a
container of systemd-nspawn, `/var/lib/machines/<distro>`
(`tasks/runners.py`): the runner changes the machine it is installed on,
and the developer's is left alone. What needs an administrator, the
start of the services of Windows and enabling the container, is in
`tasks/runners.py::_put_mode`; the rest is here.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path, PurePosixPath

from PySide6.QtCore import QSettings

from app.services.errors import TaskError
from app.services.host import HOST, winreg_module
from app.services.language import QT_TRANSLATE_NOOP

WINDOWS = "windows"
WSL = "wsl"
# «Máquinas de runners»: each system has one machine for the runners of
# every repo, or none (empty), saved in QSettings with the name of its
# runners (`tasks/runners.py`).
NONE = ""
SYSTEM_MACHINES = {"linux": ("wsl", "ssh"), "windows": ("windows", "windows_ssh")}
# In the panel's order: first the default (`saved_mode`).
MODES = ("consola", "always", "off")
MODE_LABELS = {
    "consola": QT_TRANSLATE_NOOP("catalog", "Solo con Consola abierta"),
    "always": QT_TRANSLATE_NOOP("catalog", "Siempre"),
    "off": QT_TRANSLATE_NOOP("catalog", "Apagados"),
}
# The task of this account that keeps the distro alive in `always`. Its
# session runs `--exec sleep infinity`, and Consola's `-- sleep
# infinity`: each is ended without the other.
TASK = "consola-runner-wsl"
_TASK_SESSION = "--exec sleep infinity"
# The distro has a runner: runner.py leaves its service here.
_RUNNERS = "ls /etc/systemd/system/actions.runner.*"
# On Linux: the settings of the container, which Consola writes only
# when it creates it for the runners.
NSPAWN = PurePosixPath("/etc/systemd/nspawn")
# Where systemd-nspawn looks for the container.
MACHINES = PurePosixPath("/var/lib/machines")
# The template of its unit on a NixOS, which stays when systemd changes.
NIXOS_UNIT = "/run/current-system/systemd/lib/systemd/system/systemd-nspawn@.service"

# What Consola started, to stop it when it closes.
_services: set[str] = set()
_alive: subprocess.Popen[bytes] | None = None
_lock = threading.Lock()
# No window for each `sc`, `wsl` and `powershell`: Consola is a window
# application.
_QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def saved_mode(system: str) -> str:
    """Return the mode chosen for the system, `consola` if none."""
    value = str(QSettings().value(f"machine/runners/{system}", "") or "")
    return value if value in MODES else "consola"


def save_mode(system: str, mode: str) -> None:
    """Keep the mode chosen for the system."""
    QSettings().setValue(f"machine/runners/{system}", mode)


def machine(system: str) -> str:
    """Return the machine of the runners of the system, or empty."""
    value = str(QSettings().value(f"machine/runner-machine/{system}", "") or "")
    return value if value in SYSTEM_MACHINES[system] else NONE


def here(system: str) -> bool:
    """Return whether the runners of a system of this PC run on it.

    `windows` or `wsl`, as the modes: its machine of «Máquinas de
    runners» is this PC.
    """
    if system == WINDOWS:
        return machine("windows") == WINDOWS
    return machine("linux") == WSL


def runner(system: str) -> str:
    """Return the name of the runners of the system's machine.

    Kept on choosing it: leaving a machine that does not answer still
    finds its runners on GitHub.
    """
    return str(QSettings().value(f"machine/runner-name/{system}", "") or "")


def choose(system: str, chosen: str, name: str) -> None:
    """Keep the machine of the runners of the system and their name.

    Empty, none.
    """
    QSettings().setValue(f"machine/runner-machine/{system}", chosen)
    QSettings().setValue(f"machine/runner-name/{system}", name)


def wished(repository: str) -> set[str]:
    """Return the repo's jobs that wait for a machine of their system.

    The RUNNER_ variables that asked for the runner of their own when
    their system was left with no machine: they run on GitHub, and go
    back to their runner when the system gets one (`tasks/runners.py`).
    """
    raw = str(QSettings().value(f"{_WISH}/{repository}", "") or "")
    try:
        found = json.loads(raw) if raw else []
    except json.JSONDecodeError:
        return set()
    return {str(variable) for variable in found} if isinstance(found, list) else set()


def wish(repository: str, variables: set[str]) -> None:
    """Keep those jobs of the repo as waiting; none, forget it."""
    key = f"{_WISH}/{repository}"
    if variables:
        QSettings().setValue(key, json.dumps(sorted(variables)))
    else:
        QSettings().remove(key)


_WISH = "machine/runner-wish"


def mode(system: str, distro: str = "") -> str:
    """Return the mode the system is in.

    `always` is what the PC says: a service that starts with Windows,
    the task of WSL, or the container's unit enabled. The other two are
    what was chosen. Chosen with no runner, `always` waits for the
    first one, which takes it on installing; with a runner and none of
    those, it is gone, and the runners follow Consola.
    """
    if system == WINDOWS:
        always = "Automatic" in windows_services().values()
    elif HOST.system == "Windows":
        always = _task_exists()
    else:
        always = bool(distro) and enabled(distro)
    if always:
        return "always"
    saved = saved_mode(system)
    if saved == "always" and installed(system, distro):
        return "consola"
    return saved


def installed(system: str, distro: str) -> bool:
    """Return whether the system of this PC has a runner.

    Asking WSL starts the distro, which stops again if nothing keeps it.
    On Linux, the container is only of the runners.
    """
    if system == WINDOWS:
        return bool(windows_services())
    if not distro:
        return False
    if HOST.system == "Windows":
        return _run(_wsl(distro, "sh", "-c", _RUNNERS)) == 0
    return container(distro)


def exists(distro: str) -> bool:
    """Return whether the distro, or the container on Linux, exists."""
    if HOST.system != "Windows":
        return container(distro)
    try:
        listed = subprocess.run(
            ["wsl.exe", "--list", "--quiet"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=60,
            creationflags=_QUIET,
            # Without it, wsl.exe answers in UTF-16.
            env={**os.environ, "WSL_UTF8": "1"},
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return distro.lower() in {line.strip().lower() for line in listed.splitlines()}


def folder(distro: str) -> str:
    """Return the distro's folder if «Carpeta de la distro» is empty.

    On Windows, where WSL has it, from the registry; nothing if it does
    not exist yet, since WSL chooses it on creating it. On Linux,
    /var/lib/machines/<distro>.
    """
    if not distro:
        return ""
    if HOST.system != "Windows":
        return str(MACHINES / distro)
    winreg = winreg_module()
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _LXSS) as root:
            for index in range(winreg.QueryInfoKey(root)[0]):
                with winreg.OpenKey(root, winreg.EnumKey(root, index)) as entry:
                    name = winreg.QueryValueEx(entry, "DistributionName")[0]
                    if str(name).lower() == distro.lower():
                        path = str(winreg.QueryValueEx(entry, "BasePath")[0])
                        return path.removeprefix("\\\\?\\")
    except OSError:
        return ""
    return ""


_LXSS = r"Software\Microsoft\Windows\CurrentVersion\Lxss"


def container(distro: str) -> bool:
    """Return whether Consola created the container on this Linux."""
    return Path(NSPAWN / f"{distro}.nspawn").is_file()


def unit(distro: str) -> str:
    """Return the unit of systemd that boots the container."""
    return f"systemd-nspawn@{distro}.service"


def windows_services() -> dict[str, str]:
    """Return the runner services of this PC, with their start."""
    if HOST.system != "Windows":
        return {}
    listed = _powershell(
        "Get-Service 'actions.runner.*' | ForEach-Object { \"$($_.Name) $($_.StartType)\" }"
    )
    pairs = (line.split() for line in listed.splitlines())
    return {pair[0]: pair[1] for pair in pairs if len(pair) == 2}


def start(distro: str) -> None:
    """Start, in a thread, the runners their mode asks for.

    Listing the services and starting a distro take seconds.
    """
    threading.Thread(target=start_now, args=(distro,), daemon=True).start()


def units() -> PurePosixPath:
    """Return where the files of the container's unit go.

    On a NixOS, `/etc/systemd/system` is of its configuration and
    read-only. systemd also reads the other, which nothing rewrites.
    """
    folder = "/etc/systemd/system.control" if HOST.nixos else "/etc/systemd/system"
    return PurePosixPath(folder)


def wanted_link(distro: str) -> PurePosixPath:
    """Return the link that starts the container with the system."""
    return units() / "machines.target.wants" / unit(distro)


def enabled(distro: str) -> bool:
    """Return whether the container starts with the system.

    On a NixOS systemd calls the unit static, linked or not.
    """
    if HOST.nixos:
        return Path(wanted_link(distro)).is_symlink()
    return _run(["systemctl", "is-enabled", "--quiet", unit(distro)]) == 0


def start_now(distro: str) -> list[str]:
    """Start them and return what runs: the services and the distro.

    Called again, it starts only what is not running. In `always` it
    starts the task of WSL, or the container, if it stopped: installing
    a runner terminates the distro.
    """
    with _lock:
        if HOST.system != "Windows":
            if not distro or not container(distro):
                return []
            # `off` stops it too: installing a runner boots it.
            if mode(WSL, distro) == "off":
                _run(["systemctl", "stop", unit(distro)])
                return []
            return [distro] if _start_container(distro) else []
        running = _start_services() if saved_mode(WINDOWS) == "consola" else []
        if not distro:
            return running
        wsl = mode(WSL, distro)
        # `always` without the task is the one chosen with no runner.
        if wsl == "always" and _task_exists():
            _powershell(
                f"$t = Get-ScheduledTask -TaskName '{TASK}' -ErrorAction SilentlyContinue; "
                f"if ($t -and $t.State -ne 'Running') {{ Start-ScheduledTask -TaskName '{TASK}' }}"
            )
            return [*running, distro]
        if wsl == "consola" and _keep_session(distro):
            return [*running, distro]
        return running


def stop(distro: str = "") -> list[str]:
    """Stop what follows Consola, when it closes, and return it.

    In `consola`, every service of a runner that does not start with
    Windows, not only those Consola started: one started by hand stops
    too. And Consola's session of WSL, or the container. A running job
    is cut.
    """
    with _lock:
        if HOST.system != "Windows":
            if distro and container(distro) and mode(WSL, distro) == "consola":
                _run(["systemctl", "stop", unit(distro)])
                return [distro]
            return []
        stopped = _stop_services() if saved_mode(WINDOWS) == "consola" else []
        if _end_session():
            stopped.append("WSL")
        return stopped


# --- the modes ---


def windows_now(wanted: str) -> list[str]:
    """Start or stop the services as `consola` or `off` say."""
    with _lock:
        return _start_services() if wanted == "consola" else _stop_services()


def container_now(distro: str, wanted: str) -> None:
    """Start or stop the container as `consola` or `off` say.

    The polkit rule of the container lets this account do it.
    """
    with _lock:
        done = (
            _start_container(distro)
            if wanted == "consola"
            else _run(["systemctl", "stop", unit(distro)]) == 0
        )
        if not done:
            verb = "start" if wanted == "consola" else "stop"
            raise TaskError(f"systemctl {verb} {unit(distro)}")


def wsl_mode(distro: str, wanted: str) -> None:
    """Put WSL in the mode: the task, Consola's session, or none."""
    with _lock:
        if wanted == "always":
            _register_task(distro)
            _end_session()
        elif wanted == "consola":
            _keep_session(distro)
            _drop_task(distro)
        else:
            _drop_task(distro)
            _end_session()
            _run(["wsl.exe", "--terminate", distro])


def forget_wsl(distro: str) -> None:
    """Take off what kept the distro alive: its runners are gone."""
    with _lock:
        if HOST.system == "Windows":
            _drop_task(distro)
        _end_session()


# --- internal ---


def _start_container(distro: str) -> bool:
    """Start the container's unit, again if it fails at first.

    Stopped while it booted, systemd-nspawn leaves for some seconds a
    mount point of the container that does not let it start.
    """
    for attempt in range(_STARTS):
        if attempt:
            time.sleep(2)
        if _run(["systemctl", "start", unit(distro)]) == 0:
            return True
    return False


_STARTS = 5


def _start_services() -> list[str]:
    for service, start_type in windows_services().items():
        # 1056: it was already running.
        if start_type == "Manual" and _run(["sc.exe", "start", service]) in (0, 1056):
            _services.add(service)
    return sorted(_services)


def _stop_services() -> list[str]:
    manual = [name for name, kind in windows_services().items() if kind == "Manual"]
    stopped = sorted(_services | set(manual))
    for service in stopped:
        _run(["sc.exe", "stop", service])
    _services.clear()
    return stopped


def _keep_session(distro: str) -> bool:
    """Open Consola's session of WSL, if the distro has a runner."""
    global _alive
    if _alive is not None and _alive.poll() is None:
        return True
    if _run(_wsl(distro, "sh", "-c", _RUNNERS)) != 0:
        return False
    _alive = subprocess.Popen(
        _wsl(distro, "sleep", "infinity"),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=_QUIET,
    )
    return True


def _end_session() -> bool:
    global _alive
    if _alive is None:
        return False
    _alive.terminate()
    _alive = None
    return True


def _task_exists() -> bool:
    if HOST.system != "Windows":
        return False
    found = _powershell(f"[bool](Get-ScheduledTask -TaskName '{TASK}' -ErrorAction Ignore)")
    return found.strip() == "True"


def _register_task(distro: str) -> None:
    """Register the task at the logon of this account, and start it.

    `conhost --headless` runs `wsl.exe` with no window. This account
    registers it without being an administrator.
    """
    command = f"--headless wsl.exe --distribution {distro} --user root {_TASK_SESSION}"
    _powershell(
        f"$a = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument '{command}'; "
        '$u = "$env:USERDOMAIN\\$env:USERNAME"; '
        "$t = New-ScheduledTaskTrigger -AtLogOn -User $u; "
        "$p = New-ScheduledTaskPrincipal -UserId $u -LogonType Interactive -RunLevel Limited; "
        "$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) "
        "-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries; "
        f"Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Principal $p "
        "-Settings $s -Force | Out-Null; "
        f"Start-ScheduledTask -TaskName '{TASK}'",
        check=True,
    )


def _drop_task(distro: str) -> None:
    """Unregister the task and end its session.

    Stopping the task ends `conhost` but not the `wsl.exe` it started.
    """
    _powershell(
        f"Unregister-ScheduledTask -TaskName '{TASK}' -Confirm:$false -ErrorAction Ignore; "
        "Get-CimInstance Win32_Process -Filter \"Name='wsl.exe'\" | "
        f"Where-Object {{ $_.CommandLine -like '*--distribution {distro} *{_TASK_SESSION}*' }} | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
    )


def _wsl(distro: str, *command: str) -> list[str]:
    return ["wsl.exe", "--distribution", distro, "--user", "root", "--", *command]


def _powershell(command: str, *, check: bool = False) -> str:
    """Run a command of PowerShell; with `check`, a failure raises."""
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            check=False,
            timeout=120,
            creationflags=_QUIET,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        if check:
            raise TaskError(str(exc)) from exc
        return ""
    if check and (done.returncode != 0 or done.stderr.strip()):
        raise TaskError(done.stderr.strip() or f"powershell: {done.returncode}")
    return done.stdout


def _run(argv: list[str]) -> int:
    try:
        return subprocess.run(
            argv, capture_output=True, check=False, timeout=120, creationflags=_QUIET
        ).returncode
    except (OSError, subprocess.TimeoutExpired):
        return -1
