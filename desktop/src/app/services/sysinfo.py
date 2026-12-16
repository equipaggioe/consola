"""Available RAM and disk space, for the bar: a VPS's or this machine's.

The bar asks on entering a tab and on clicking it, never by itself. In
a repo's tab it asks the repo's VPS: one `ssh` reads `/proc/meminfo`
and `df` and ends. It goes through `Remote.argv`, like the tasks: where
the system multiplexes, it rides the connection a task left open, with
no new login, and the one it opens serves the next task. In the brand's
tab it asks this machine (`local_sample`), or a machine of the runners
by SSH (`runner_machines`): Linux like the VPS, and Windows in
PowerShell (`WINDOWS_PROBE`).
"""

from __future__ import annotations

import base64
import subprocess
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from typing import override

from PySide6.QtCore import QCoreApplication, QObject, QThread, Signal

from app.services import process
from app.services.envfile import Config
from app.services.host import HOST
from app.services.ssh import BATCH, Remote, resolve_identity

GB = 1024**3

# Seconds a query may last before it counts as no answer.
TIMEOUT = 30

DF = ["df", "-B1", "-l", "--output=source,target,fstype,avail,size"]
_START = "@consola-sample"
_END = "@consola-end"
PROBE = (
    f"echo {_START}; grep -E '^(MemTotal|MemAvailable):' /proc/meminfo; "
    f"{' '.join(DF)} 2>/dev/null; echo {_END}"
)
# The same of a Windows PC with OpenSSH, in PowerShell: its available
# RAM and its fixed disks, from CIM. FreePhysicalMemory is the RAM
# available, the same as `Host.machine_sample` reads on this Windows;
# the class of its counter is missing on some Windows.
WINDOWS_PROBE = (
    f"'{_START}'; "
    "$o = Get-CimInstance Win32_OperatingSystem; "
    "'ram {0} {1}' -f ($o.FreePhysicalMemory * 1024), ($o.TotalVisibleMemorySize * 1024); "
    "Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | ForEach-Object { "
    "'disk {0} {1} {2} {3}' -f $_.DeviceID, $_.FileSystem, $_.FreeSpace, $_.Size }; "
    f"'{_END}'"
)


@dataclass(frozen=True)
class Volume:
    """A disk of the VPS, or of this machine, and its space, in GB."""

    # its mount point
    name: str
    file_system: str
    available: float
    total: float
    # the name of its device, without `/dev/`: `vda1`
    device: str = ""


@dataclass(frozen=True)
class Sample:
    """What the VPS answered once: RAM in GB and its disks."""

    # available and total, or `None` if it did not say
    ram: tuple[float, float] | None
    disks: list[Volume]


def shown(device: str, root: str) -> bool:
    """Return whether a volume is a disk of the VPS worth showing.

    A disk is a `/dev/` device: neither `tmpfs`, `proc` nor `overlay`,
    nor the loops of snaps, nor the `/boot` partitions, which nobody
    fills by deploying.
    """
    if not device.startswith("/dev/") or device.startswith("/dev/loop"):
        return False
    return not (root == "/boot" or root.startswith("/boot/"))


def parse(lines: Iterable[str]) -> Sample:
    """Read a sample: the two lines of `/proc/meminfo` and `df`'s table.

    A device mounted twice (a btrfs subvolume, a bind) counts once, at
    its shortest mount point. The disks go in the order of their name.
    """
    memory: dict[str, int] = {}
    found: dict[str, Volume] = {}
    for line in lines:
        key, colon, rest = line.partition(":")
        if colon and key in ("MemTotal", "MemAvailable"):
            value = rest.split()
            if value and value[0].isdigit():
                memory[key] = int(value[0]) * 1024
            continue
        # source, mount point (it may have spaces), type, free, size
        fields = line.split()
        if len(fields) < 5:
            continue
        device, file_system, available, total = fields[0], *fields[-3:]
        root = " ".join(fields[1:-3])
        if not (available.isdigit() and total.isdigit()) or int(total) <= 0:
            continue
        if not shown(device, root):
            continue
        previous = found.get(device)
        if previous and len(previous.name) <= len(root):
            continue
        found[device] = Volume(
            root,
            file_system,
            int(available) / GB,
            int(total) / GB,
            device.rsplit("/", 1)[-1],
        )
    ram = None
    if memory.get("MemTotal") and "MemAvailable" in memory:
        ram = memory["MemAvailable"] / GB, memory["MemTotal"] / GB
    return Sample(ram, sorted(found.values(), key=lambda v: v.name))


def parse_windows(lines: Iterable[str]) -> Sample:
    """Read what `WINDOWS_PROBE` prints: `ram` and one `disk` per disk.

    In bytes: `ram <available> <total>`, `disk <drive> <file system>
    <free> <size>`. The disks go in the order of their drive.
    """
    ram = None
    disks: list[Volume] = []
    for line in lines:
        kind, _, rest = line.strip().partition(" ")
        fields = rest.split()
        numbers = [f.isdigit() for f in fields]
        if kind == "ram" and len(fields) == 2 and all(numbers) and int(fields[1]) > 0:
            ram = int(fields[0]) / GB, int(fields[1]) / GB
        elif kind == "disk" and len(fields) == 4 and all(numbers[2:]) and int(fields[3]) > 0:
            drive, file_system, free, total = fields
            disks.append(Volume(drive, file_system, int(free) / GB, int(total) / GB, drive))
    return Sample(ram, sorted(disks, key=lambda v: v.name))


def read(output: str, *, windows: bool = False) -> Sample | None:
    """Return the sample between the marks of `output`, or `None`.

    With `windows`, what `WINDOWS_PROBE` prints.
    """
    lines = [line.strip() for line in output.splitlines()]
    if _START not in lines or _END not in lines:
        return None
    start = lines.index(_START) + 1
    body = lines[start : lines.index(_END, start)]
    return parse_windows(body) if windows else parse(body)


def local_sample() -> Sample:
    """Return this machine's RAM and disks (`Host.machine_sample`)."""
    return HOST.machine_sample()


def probe_argv(remote: Remote) -> list[str]:
    """Return the `ssh` that asks the VPS once.

    The tasks' own, with their multiplexing, and in batch mode: a key
    that fails says so instead of asking for a password nobody sees.
    """
    return remote.argv(PROBE, extra=BATCH)


# The machines of the runners by SSH (runner.md of canone), which the
# bar shows in the brand's tab next to this one: their host, account,
# key and port in the machine's settings.
RUNNER_KEYS = {
    "linux": ("LINUX_RUNNER_HOST", "LINUX_RUNNER_USER", "LINUX_RUNNER_KEY", "LINUX_RUNNER_PORT"),
    "windows": (
        "WINDOWS_RUNNER_HOST",
        "WINDOWS_RUNNER_USER",
        "WINDOWS_RUNNER_KEY",
        "WINDOWS_RUNNER_PORT",
    ),
}


def runner_machines(config: Config) -> list[str]:
    """Return the machines of the runners that the settings name.

    Linux's account is root unless another is written; Windows has no
    default one.
    """
    return [
        machine
        for machine, (host, user, key, _) in RUNNER_KEYS.items()
        if config.get(host) and config.get(key) and (machine == "linux" or config.get(user))
    ]


def runner_remote(config: Config, machine: str) -> Remote:
    """Return how to reach a machine of the runners, or stop."""
    host, user, key, port = RUNNER_KEYS[machine]
    return Remote(
        config.require(host),
        config.get(user) or "root",
        resolve_identity(config.require(key)),
        config.port(port, 22),
    )


def windows_probe_argv(remote: Remote) -> list[str]:
    """Return the `ssh` that asks a Windows PC once.

    The script goes encoded: the shell of OpenSSH on Windows is `cmd`,
    which would read its quotes and its pipe.
    """
    script = base64.b64encode(WINDOWS_PROBE.encode("utf-16-le")).decode("ascii")
    command = f"powershell -NoProfile -NonInteractive -EncodedCommand {script}"
    return remote.argv(command, extra=BATCH)


class VpsProbe(QThread):
    """Ask the VPS, or a machine of the runners, once in the background.

    `sampled` carries the `Sample`; `failed`, why there is none. After
    `stop`, it emits neither. With `windows`, the machine is a Windows
    PC, asked in PowerShell; `name` is how a lack of answer names it.
    """

    sampled = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        remote: Remote,
        parent: QObject | None = None,
        *,
        windows: bool = False,
        name: str = "",
    ) -> None:
        """Keep the machine to ask."""
        super().__init__(parent)
        self.remote = remote
        self.windows = windows
        self.name = name
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None

    @override
    def run(self) -> None:
        sample, reason = self._ask()
        if self._stop.is_set():
            return
        if sample is not None:
            self.sampled.emit(sample)
        else:
            self.failed.emit(reason)

    def _ask(self) -> tuple[Sample | None, str]:
        """Run the query and return its sample, or why there is none."""
        try:
            argv = windows_probe_argv if self.windows else probe_argv
            proc = process.spawn(argv(self.remote))
        except OSError as exc:
            return None, str(exc)
        with proc:
            with self._lock:
                if self._stop.is_set():
                    process.kill_tree(proc, grace=1)
                    return None, ""
                self._proc = proc
            process.bind_to_app(proc)
            try:
                output, _ = proc.communicate(timeout=TIMEOUT)
            except subprocess.TimeoutExpired:
                process.kill_tree(proc, grace=1)
                proc.communicate()
                if self.name:
                    return None, QCoreApplication.translate(
                        "sysinfo", "{0} no contestó en {1} s."
                    ).format(self.name, TIMEOUT)
                return None, QCoreApplication.translate(
                    "sysinfo", "El VPS no contestó en {0} s."
                ).format(TIMEOUT)
            finally:
                with self._lock:
                    self._proc = None
        sample = read(output, windows=self.windows)
        if sample is not None:
            return sample, ""
        said = " ".join(line.strip() for line in output.splitlines()[-3:] if line.strip())
        return None, said or QCoreApplication.translate(
            "sysinfo", "ssh terminó con el código {0}."
        ).format(proc.returncode)

    def stop(self) -> None:
        """Cut the query; the thread ends right after, silent."""
        self._stop.set()
        with self._lock:
            proc = self._proc
        if proc is not None:
            process.kill_tree(proc, grace=1)


class LocalProbe(QThread):
    """Ask this machine once in the background.

    The same signals as `VpsProbe`: `sampled` carries the `Sample`;
    `failed`, why there is none. After `stop`, it emits neither.
    """

    sampled = Signal(object)
    failed = Signal(str)

    def __init__(self, parent: QObject | None = None) -> None:
        """Build it."""
        super().__init__(parent)
        self._stop = threading.Event()

    @override
    def run(self) -> None:
        try:
            sample = local_sample()
        except OSError as exc:
            sample, reason = None, str(exc)
        else:
            reason = ""
        if self._stop.is_set():
            return
        if sample is not None and (sample.ram is not None or sample.disks):
            self.sampled.emit(sample)
        else:
            self.failed.emit(
                reason
                or QCoreApplication.translate(
                    "sysinfo", "No se pudo leer la RAM ni los discos de esta máquina."
                )
            )

    def stop(self) -> None:
        """Emit nothing more; the reading itself is short."""
        self._stop.set()
