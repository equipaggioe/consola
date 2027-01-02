"""Available RAM and disk space, for the bar: a VPS's or this machine's.

The bar asks on entering a tab and on clicking it, never by itself. In
a repo's tab it asks the repo's VPS: one `ssh` reads `/proc/meminfo`,
`df` and the ports that listen (`ss`) and ends. It goes through
`Remote.argv`, like the tasks: where the system multiplexes, it rides
the connection a task left open, with no new login, and the one it
opens serves the next task. In the brand's tab it asks this machine
(`local_sample`).
"""

from __future__ import annotations

import ipaddress
import subprocess
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import override

from PySide6.QtCore import QCoreApplication, QObject, QThread, Signal

from app.services import process, vps_ports
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.ssh import BATCH, Remote
from app.services.vps_ports import Firewall, Port

GB = 1024**3

# Seconds a query may last before it counts as no answer.
TIMEOUT = 30

DF = ["df", "-B1", "-l", "--output=source,target,fstype,avail,size"]
# The sockets that listen, TCP and UDP, by number and without header.
SS = ["ss", "-Htuln"]
# Whether canone's firewall runs, and its files, which read without root
# (`vps_ports.parse_firewall`).
FIREWALL = (
    "systemctl is-active nftables 2>/dev/null; "
    "cat /etc/nftables.conf /etc/nftables.d/*.nft 2>/dev/null"
)
_START = "@consola-sample"
_PORTS = "@consola-ports"
_FIREWALL = "@consola-firewall"
_END = "@consola-end"
PROBE = (
    f"echo {_START}; grep -E '^(MemTotal|MemAvailable):' /proc/meminfo; "
    f"{' '.join(DF)} 2>/dev/null; echo {_PORTS}; {' '.join(SS)} 2>/dev/null; "
    f"echo {_FIREWALL}; {FIREWALL}; echo {_END}"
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
    """What the VPS answered once: RAM in GB, disks and ports."""

    # available and total, or `None` if it did not say
    ram: tuple[float, float] | None
    disks: list[Volume]
    # what listens off the loopback, or `None` if it did not say: this
    # machine, or a VPS without `ss`
    ports: tuple[Port, ...] | None = None
    # its firewall, or `None` if it did not say
    firewall: Firewall | None = None
    # the ports the repo deploys (`vps_ports.used`): those used when the
    # VPS has no file of canone's firewall; `None` without a repo
    repo: tuple[Port, ...] | None = None
    # what programs can still ask this Windows for, and the limit, in
    # GB: the RAM plus the page files; `None` for a VPS and on Linux
    commit: tuple[float, float] | None = None
    # its page files, free and total, in GB; `None` also without any
    paging: tuple[float, float] | None = None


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


def _loopback(address: str) -> bool:
    """Return whether `ss`'s local address is only the loopback.

    As `ss` writes it: «127.0.0.1», «[::1]», «[::ffff:127.0.0.1]», or
    any address bound to `lo`, «0.0.0.0%lo». «*», «0.0.0.0» and «[::]»
    are every interface.
    """
    host, _, device = address.partition("%")
    if device.strip("[]") == "lo":
        return True
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False  # «*»
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped.is_loopback
    return ip.is_loopback


def parse_ports(lines: Iterable[str]) -> tuple[Port, ...] | None:
    """Read `ss -Htuln`: the ports that listen off the loopback.

    A port counts once, though several sockets or both families listen
    on it. With no line, `None`: `ss` did not answer, since on a VPS at
    least `sshd` listens.
    """
    found: set[Port] = set()
    answered = False
    for line in lines:
        fields = line.split()
        if len(fields) < 5 or fields[0] not in ("tcp", "udp"):
            continue
        answered = True
        address, _, number = fields[4].rpartition(":")
        if number.isdigit() and not _loopback(address):
            found.add(Port(int(number), fields[0]))
    return tuple(sorted(found)) if answered else None


def read(output: str) -> Sample | None:
    """Return the sample between the marks of `output`, or `None`."""
    lines = output.splitlines()
    if _START not in lines or _END not in lines:
        return None
    start = lines.index(_START) + 1
    end = lines.index(_END, start)
    firewall = None
    if _FIREWALL in lines[start:end]:
        middle = lines.index(_FIREWALL, start)
        firewall = vps_ports.parse_firewall(lines[middle + 1 : end])
        end = middle
    ports = None
    if _PORTS in lines[start:end]:
        middle = lines.index(_PORTS, start)
        ports = parse_ports(lines[middle + 1 : end])
        end = middle
    sample = parse(lines[start:end])
    return Sample(sample.ram, sample.disks, ports, firewall)


def local_sample() -> Sample:
    """Return this machine's RAM and disks (`Host.machine_sample`)."""
    return HOST.machine_sample()


def probe_argv(remote: Remote) -> list[str]:
    """Return the `ssh` that asks the VPS once.

    The tasks' own, with their multiplexing, and in batch mode: a key
    that fails says so instead of asking for a password nobody sees.
    """
    return remote.argv(PROBE, extra=BATCH)


class VpsProbe(QThread):
    """Ask the VPS once in the background.

    `sampled` carries the `Sample`; `failed`, why there is none. After
    `stop`, it emits neither. With the repo's `root` and `config`, the
    sample also carries the ports the repo deploys (`vps_ports.used`),
    read in the thread: it runs git.
    """

    sampled = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        remote: Remote,
        parent: QObject | None = None,
        *,
        root: Path | None = None,
        config: Config | None = None,
    ) -> None:
        """Keep the VPS to ask, and the repo whose ports it uses."""
        super().__init__(parent)
        self.remote = remote
        self.root = root
        self.config = config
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
            proc = process.spawn(probe_argv(self.remote))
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
                return None, QCoreApplication.translate(
                    "sysinfo", "El VPS no contestó en {0} s."
                ).format(TIMEOUT)
            finally:
                with self._lock:
                    self._proc = None
        sample = read(output)
        if sample is not None:
            return self._with_repo(sample), ""
        said = " ".join(line.strip() for line in output.splitlines()[-3:] if line.strip())
        return None, said or QCoreApplication.translate(
            "sysinfo", "ssh terminó con el código {0}."
        ).format(proc.returncode)

    def _with_repo(self, sample: Sample) -> Sample:
        """Return the sample with the ports the repo deploys, if any."""
        if self.root is None or self.config is None or sample.ports is None:
            return sample
        try:
            repo = vps_ports.used(self.root, self.config)
        except (TaskError, OSError, ValueError, SyntaxError):
            return sample
        return Sample(sample.ram, sample.disks, sample.ports, sample.firewall, repo)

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
                    "sysinfo", "No se pudo leer la RAM ni los discos de este equipo."
                )
            )

    def stop(self) -> None:
        """Emit nothing more; the reading itself is short."""
        self._stop.set()
