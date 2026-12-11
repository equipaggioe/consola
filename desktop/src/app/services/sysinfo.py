"""Available RAM and disk space on the machine, for the status bar.

It needs no psutil: Windows has `GlobalMemoryStatusEx` and Linux has
`/proc/meminfo` (`HOST.memory`), and Qt lists the volumes
(`QStorageInfo`) on both.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QStorageInfo

from app.services.host import HOST

_GB = 1024**3


def available_ram() -> tuple[float, float] | None:
    """Return available and total RAM in GB, or `None` if unknown."""
    par = HOST.memory()
    if not par or not par[0] or not par[1]:
        return None
    available, total = par
    return available / _GB, total / _GB


@dataclass(frozen=True)
class Volume:
    """A disk of the machine and its space, in GB."""

    # «C:» on Windows, the mount point on Linux
    name: str
    # the volume's label, or its name if it has none
    label: str
    file_system: str
    available: float
    total: float


def shown(device: str, root: str) -> bool:
    r"""Return whether a volume is a disk of this machine worth showing.

    On Windows a local disk is a `\\?\Volume{…}`; a network drive is
    not, nor a drive with no medium, which has no device. On Linux a
    disk is a `/dev/` device: neither `tmpfs`, `proc` nor `overlay`,
    nor the loops of snaps, nor the `/boot` partitions, which nobody
    fills by building.
    """
    if device.startswith("\\\\?\\Volume"):
        return True
    if not device.startswith("/dev/") or device.startswith("/dev/loop"):
        return False
    return not (root == "/boot" or root.startswith("/boot/"))


def volumes() -> list[Volume]:
    """Return the machine's disks, each once, in the order of its name.

    A read-only volume is left out: a CD, or the kernel modules WSL
    mounts from a disk of its own, which nothing can fill. A Linux
    device mounted twice (a btrfs subvolume, a bind) counts once, at
    its shortest mount point.
    """
    found: dict[str, Volume] = {}
    for info in QStorageInfo.mountedVolumes():
        device = bytes(info.device().data()).decode(errors="replace")
        root = info.rootPath()
        if not info.isValid() or not info.isReady() or info.isReadOnly():
            continue
        if not shown(device, root):
            continue
        total = info.bytesTotal()
        if total <= 0:
            continue
        name = root.rstrip("/") if len(root) > 1 else root
        previous = found.get(device)
        if previous and len(previous.name) <= len(name):
            continue
        found[device] = Volume(
            name=name,
            label=info.name() or name,
            file_system=bytes(info.fileSystemType().data()).decode(errors="replace"),
            available=info.bytesAvailable() / _GB,
            total=total / _GB,
        )
    return sorted(found.values(), key=lambda v: v.name)
