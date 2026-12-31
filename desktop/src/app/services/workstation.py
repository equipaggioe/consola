"""The tools of this machine, as canone's program sees them.

`plantilla/equipo/` of canone (its page `equipo.md`) has `setup.ps1` for
Windows and `setup.sh` for NixOS: it knows what a developer's machine
has, in which version, and installs what differs. Consola shows its
answer as boxes and runs it (`tasks/workstation.py`): it installs
nothing on its own.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.process import capture

# How each tool reads. One that canone adds shows its id until it is
# here.
LABELS = {
    "git": "Git",
    "gh": "GitHub CLI",
    "python": "Python",
    "node": "Node",
    "java": "JDK",
    "postgres": "PostgreSQL",
    "postgis": "PostGIS",
    "ssh": "OpenSSH",
    "wsl": "WSL",
    "uv": "uv",
    "pnpm": "pnpm",
    "vscode": "VS Code",
    "android": "SDK de Android",
    "flutter": "Flutter",
    "restic": "restic",
    "rest-server": "rest-server",
}
OK = "ok"
MISSING = "missing"
DIFFERENT = "different"
# It runs a dozen programs that only say their version.
STATUS_TIMEOUT = 60.0
# Every NixOS has it, and no other Linux.
NIXOS = Path("/etc/NIXOS")


@dataclass(frozen=True)
class Tool:
    """A line of `status`; `-` is no version."""

    key: str
    state: str
    wanted: str
    found: str

    @property
    def label(self) -> str:
        """Return its name, with the version of canone if it has one."""
        name = LABELS.get(self.key, self.key)
        return name if self.wanted == "-" else f"{name} {self.wanted}"

    @property
    def warning(self) -> str:
        """Return what is wrong with it, or empty."""
        if self.state == MISSING:
            return QCoreApplication.translate("workstation", "falta")
        if self.state == DIFFERENT:
            return QCoreApplication.translate("workstation", "tiene {0}").format(self.found)
        return ""


def folder_default(variable: str, *parts: str) -> str:
    """Return where canone puts an SDK that is given no folder."""
    placed = os.environ.get(variable, "").strip()
    base = os.environ.get("LOCALAPPDATA", "") if HOST.system == "Windows" else Path.home()
    return placed or str(Path(base, *parts))


def android_default() -> str:
    """Return the folder of the Android SDK, or the one it would get."""
    return folder_default("ANDROID_HOME", "Android", "Sdk")


def flutter_default() -> str:
    """Return the folder of Flutter, or the one it would get."""
    return folder_default("FLUTTER_HOME", "flutter")


def command(config: Config, *arguments: str) -> list[str]:
    """Return the argv that runs canone's program for this system."""
    windows = HOST.system == "Windows"
    if not windows and not NIXOS.exists():
        raise TaskError(
            QCoreApplication.translate("workstation", "En Linux, canone solo prepara un NixOS.")
        )
    name = "setup.ps1" if windows else "setup.sh"
    program = Path(config.require("CANONE_DIR")) / "plantilla" / "equipo" / name
    if not program.is_file():
        raise TaskError(
            QCoreApplication.translate(
                "workstation",
                "No hay {0}: «Carpeta de canone» tiene que ser la carpeta de canone.",
            ).format(program)
        )
    powershell = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"]
    return [*(powershell if windows else ["bash"]), str(program), *arguments]


def parse(output: str) -> list[Tool]:
    """Return the tools of what `status` printed."""
    rows = [line.split("\t") for line in output.splitlines() if line.strip()]
    odd = next((row for row in rows if len(row) != 4), None)
    if odd is not None or not rows:
        raise TaskError(
            QCoreApplication.translate(
                "workstation", "El programa de canone contestó otra cosa: {0}"
            ).format("\t".join(odd or []))
        )
    return [Tool(*(cell.strip() for cell in row)) for row in rows]


def tools(config: Config) -> list[Tool]:
    """Return every tool and how it is on this machine.

    The first `setup.sh install` of a NixOS leaves the program that
    answers, and needs a folder Consola does not know.
    """
    argv = command(config, "status")
    if HOST.system != "Windows" and shutil.which("canone-equipo") is None:
        raise TaskError(
            QCoreApplication.translate(
                "workstation",
                "La primera vez se prepara desde una terminal: "
                "sudo bash {0} install <carpeta de la configuración de NixOS>",
            ).format(argv[1])
        )
    return parse(capture(argv, timeout=STATUS_TIMEOUT))
