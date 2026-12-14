"""The runners of this PC: when they run.

runner.md of canone, «Windows» and «WSL». Each system of this PC has one
mode for all its runners, of every repo, saved in QSettings:

- `always`: they run from the start of Windows. The services of Windows
  start with it, and a task of this account keeps the distro of WSL
  alive from its logon: WSL stops a distro when its last session ends,
  even with the runner running as a service.
- `consola`: they run while Consola is open. The services do not start
  with Windows and this account starts and stops them; a session of
  Consola keeps the distro alive.
- `off`: they do not run until the mode changes.

The start of the services of Windows changes with `runner.ps1 mode`,
elevated (`tasks/runners.py::runners_power`); the rest is here.
"""

from __future__ import annotations

import subprocess
import threading

from PySide6.QtCore import QSettings

from app.services.errors import TaskError
from app.services.host import HOST
from app.services.language import QT_TRANSLATE_NOOP

WINDOWS = "windows"
WSL = "wsl"
MODES = ("always", "consola", "off")
MODE_LABELS = {
    "always": QT_TRANSLATE_NOOP("catalog", "Siempre, con Windows"),
    "consola": QT_TRANSLATE_NOOP("catalog", "Solo con Consola abierta"),
    "off": QT_TRANSLATE_NOOP("catalog", "Apagados"),
}
# The task of this account that keeps the distro alive in `always`. Its
# session runs `--exec sleep infinity`, and Consola's `-- sleep
# infinity`: each is ended without the other.
TASK = "consola-runner-wsl"
_TASK_SESSION = "--exec sleep infinity"
# The distro has a runner: runner.py leaves its service here.
_RUNNERS = "ls /etc/systemd/system/actions.runner.*"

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


def mode(system: str) -> str:
    """Return the mode the system is in.

    `always` is what the PC says: a service that starts with Windows, or
    the task of WSL. The other two are what was chosen.
    """
    if system == WINDOWS:
        always = "Automatic" in windows_services().values()
    else:
        always = _task_exists()
    if always:
        return "always"
    saved = saved_mode(system)
    return saved if saved != "always" else "consola"


def installed(system: str, distro: str) -> bool:
    """Return whether the system of this PC has a runner.

    Asking WSL starts the distro, which stops again if nothing keeps it.
    """
    if HOST.system != "Windows":
        return False
    if system == WINDOWS:
        return bool(windows_services())
    return bool(distro) and _run(_wsl(distro, "sh", "-c", _RUNNERS)) == 0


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


def start_now(distro: str) -> list[str]:
    """Start them and return what runs: the services and the distro.

    Called again, it starts only what is not running. In `always` it
    starts the task of WSL if its session ended: installing a runner
    terminates the distro.
    """
    with _lock:
        if HOST.system != "Windows":
            return []
        running = _start_services() if saved_mode(WINDOWS) == "consola" else []
        if not distro:
            return running
        wsl = mode(WSL)
        if wsl == "always":
            _powershell(
                f"$t = Get-ScheduledTask -TaskName '{TASK}' -ErrorAction SilentlyContinue; "
                f"if ($t -and $t.State -ne 'Running') {{ Start-ScheduledTask -TaskName '{TASK}' }}"
            )
            return [*running, distro]
        if wsl == "consola" and _keep_session(distro):
            return [*running, distro]
        return running


def stop() -> list[str]:
    """Stop what follows Consola, when it closes, and return it.

    In `consola`, every service of a runner that does not start with
    Windows, not only those Consola started: one started by hand stops
    too. And Consola's session of WSL. A running job is cut.
    """
    with _lock:
        stopped = _stop_services() if saved_mode(WINDOWS) == "consola" else []
        if _end_session():
            stopped.append("WSL")
        return stopped


# --- the modes ---


def windows_now(wanted: str) -> list[str]:
    """Start or stop the services as `consola` or `off` say."""
    with _lock:
        return _start_services() if wanted == "consola" else _stop_services()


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
        _drop_task(distro)
        _end_session()


# --- internal ---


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
