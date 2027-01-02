"""The page files of this Windows: where its memory goes past the RAM.

What every program asks for together cannot pass the RAM plus the page
files: past that Windows refuses memory to all, and programs close.
Left to Windows, it keeps one on its own disk, which grows up to an
eighth of that disk. Another on another disk raises the limit. It
starts with its initial size and grows up to its maximum: the same in
both is a fixed size.

Windows reads `PagingFiles` of the registry when it starts.
"""

from __future__ import annotations

import os
from pathlib import Path

from app.services import memory, sysinfo
from app.services.host import winreg_module

# What follows the drive in the name of each of its two sizes.
INITIAL = "initial"
MAXIMUM = "maximum"
# The value of `PagingFiles` when Windows decides everything.
AUTOMATIC = ["?:\\pagefile.sys"]
KEY = r"SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management"


def system_drive() -> str:
    """Return the drive of Windows: `C:`."""
    return os.environ["SystemDrive"].upper()


def drives() -> dict[str, float]:
    """Return the other drives that take one, and their GB for it.

    Fixed and NTFS, in the order of their letter. A page file
    already there counts as space, since the new one takes its place:
    also one Windows stopped using, which it leaves on the disk.
    """
    found: dict[str, float] = {}
    for disk in sysinfo.local_sample().disks:
        drive = disk.name.rstrip("\\")
        if disk.file_system == "NTFS" and drive != system_drive():
            found[drive] = disk.available + _taken(drive) / sysinfo.GB
    return dict(sorted(found.items()))


def _taken(drive: str) -> int:
    """Return the bytes of the page file there is on a drive."""
    current = Path(f"{drive}\\pagefile.sys")
    return current.stat().st_size if current.exists() else 0


def stored() -> list[str]:
    """Return `PagingFiles`: what Windows uses from its next start."""
    winreg = winreg_module()
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY) as key:
        return list(winreg.QueryValueEx(key, "PagingFiles")[0])


def second_drives() -> set[str]:
    """Return the other drives with one from the next start."""
    return {entry[:2].upper() for entry in stored()} - {system_drive(), AUTOMATIC[0][:2]}


def with_others(sizes: dict[str, tuple[int, int]]) -> list[str]:
    """Return `PagingFiles` with one on each drive of `sizes`.

    Each with its initial and maximum size, in bytes. That of the
    system's drive stays, with the size Windows gives it.
    """
    others = [
        f"{drive}\\pagefile.sys {initial // 2**20} {maximum // 2**20}"
        for drive, (initial, maximum) in sizes.items()
    ]
    return [f"{system_drive()}\\pagefile.sys 0 0", *others]


def recommended(room: float) -> int:
    """Return the whole GB to give one on a drive with `room` GB.

    As much as the RAM, without taking more than half of the room: the
    disk keeps space for the rest. 0 if not even one fits.
    """
    return int(min(memory.total_ram() / sysinfo.GB, room / 2))


def script(entries: list[str], root: str = f"HKLM:\\{KEY}") -> str:
    """Return the PowerShell that writes `PagingFiles`."""
    values = ",".join(f"'{entry}'" for entry in entries)
    return (
        f"Set-ItemProperty -LiteralPath '{root}' -Name PagingFiles "
        f"-Type MultiString -Value @({values})\n"
    )


def size_of(raw: str) -> int:
    """Return a size as written, `12G`, in bytes.

    `ValueError` if it is not one. A percentage is of the RAM.
    """
    cap = memory.normalize(raw)
    return memory.to_bytes(cap, memory.total_ram() if cap.endswith("%") else 0)
