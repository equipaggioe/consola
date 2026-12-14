"""The runners of this PC that run only while Consola is open.

runner.md of canone, «Windows»: on the PC of development the runner
does not start with Windows. `runner.ps1 -Manual` leaves its service
stopped and lets this account start and stop it, and Consola starts it
when it opens and stops it when it closes. A runner installed without
`-Manual` starts with Windows and is not touched here.

The runner of Linux in WSL, in the distro of the machine's settings,
follows Consola too: WSL stops a distro when its last
session ends, even with the runner running as a service, so a session
stays open while Consola is.
"""

from __future__ import annotations

import subprocess
import threading

from app.services.host import HOST

# What Consola started, to stop it when it closes.
_services: set[str] = set()
_alive: subprocess.Popen[bytes] | None = None
_lock = threading.Lock()
# No window for each `sc` and `wsl`: Consola is a window application.
_QUIET = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def start(distro: str) -> None:
    """Start the runners that follow Consola, in a thread.

    Listing the services and starting a distro take seconds. Called
    again, it starts only what is not running.
    """
    threading.Thread(target=start_now, args=(distro,), daemon=True).start()


def start_now(distro: str) -> list[str]:
    """Start them and return what runs: the services and the distro."""
    global _alive
    with _lock:
        if HOST.system != "Windows":
            return []
        for service in _manual_services():
            # 1056: it was already running.
            if _run(["sc.exe", "start", service]) in (0, 1056):
                _services.add(service)
        running = sorted(_services)
        if not distro:
            return running
        if _alive is None or _alive.poll() is not None:
            if _run(_wsl(distro, "sh", "-c", "ls /etc/systemd/system/actions.runner.*")) != 0:
                return running
            _alive = subprocess.Popen(
                _wsl(distro, "sleep", "infinity"),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_QUIET,
            )
        return [*running, distro]


def stop() -> list[str]:
    """Stop the runners that follow Consola and return them.

    Every service of a runner that does not start with Windows, not only
    those Consola started: one started by hand stops too. A running job
    is cut.
    """
    global _alive
    with _lock:
        manual = _manual_services() if HOST.system == "Windows" else []
        stopped = sorted(_services | set(manual))
        for service in stopped:
            _run(["sc.exe", "stop", service])
        _services.clear()
        if _alive is not None:
            _alive.terminate()
            _alive = None
            stopped.append("WSL")
        return stopped


def _manual_services() -> list[str]:
    """Return the runner services that do not start with Windows."""
    listed = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            "(Get-Service 'actions.runner.*' | Where-Object StartType -eq 'Manual').Name",
        ],
        capture_output=True,
        text=True,
        check=False,
        creationflags=_QUIET,
    )
    return listed.stdout.split()


def _wsl(distro: str, *command: str) -> list[str]:
    return ["wsl.exe", "--distribution", distro, "--user", "root", "--", *command]


def _run(argv: list[str]) -> int:
    try:
        return subprocess.run(
            argv, capture_output=True, check=False, timeout=120, creationflags=_QUIET
        ).returncode
    except (OSError, subprocess.TimeoutExpired):
        return -1
