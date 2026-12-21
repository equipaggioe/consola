"""Caps of memory as the developer writes them, and this PC's memory.

A cap is a size, `4G` or `512M`, or a percentage, `50%`: what
`runner.py --memory` and `runner.ps1 -Memory` of canone take, and
«Memoria de WSL» (`services/wsl_config.py`). `4 GB` and `4gb` are `4G`.
"""

from __future__ import annotations

import ctypes
import re

from PySide6.QtCore import QCoreApplication

_CAP = re.compile(r"([1-9]\d*(?:\.\d+)?)([KMGT])|(100|[1-9]\d?)%")
_UNITS = {"K": 2**10, "M": 2**20, "G": 2**30, "T": 2**40}


def normalize(raw: str) -> str:
    """Return the cap as canone takes it; `ValueError` if not a cap."""
    text = raw.replace(" ", "").upper().removesuffix("B")
    if not _CAP.fullmatch(text):
        raise ValueError(
            QCoreApplication.translate(
                "memory", "«{0}» no es un tope de memoria: va un tamaño, como 4G o 512M, o un %."
            ).format(raw)
        )
    return text


def to_bytes(cap: str, total: int) -> int:
    """Return a normalized cap in bytes; a percentage, of `total`."""
    if cap.endswith("%"):
        return total * int(cap[:-1]) // 100
    return int(float(cap[:-1]) * _UNITS[cap[-1]])


def gb(size: int) -> str:
    """Return bytes as GB, with one decimal."""
    return f"{size / 2**30:.1f}"


class _Status(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_ulong),
        ("load", ctypes.c_ulong),
        ("total", ctypes.c_ulonglong),
        ("free", ctypes.c_ulonglong),
        ("page_total", ctypes.c_ulonglong),
        ("page_free", ctypes.c_ulonglong),
        ("virtual_total", ctypes.c_ulonglong),
        ("virtual_free", ctypes.c_ulonglong),
        ("extended", ctypes.c_ulonglong),
    ]


def total_ram() -> int:
    """Return the RAM of this Windows, in bytes."""
    status = _Status()
    status.length = ctypes.sizeof(_Status)
    getattr(ctypes, "windll").kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return int(status.total)
