"""Which development tools this machine has, by looking at the disk.

It feeds the status bar indicators. It is the cheap version of the
question on purpose: it only checks that the binary exists and where,
without running `java -version` or `flutter doctor`. Asking each tool
takes seconds and would block the interface on each refresh, and the
file is enough for what the indicator says: present or not. Which ones
the bar shows is what the active tab's buttons use (`Capability.tools`).

That is why there is no «environment status» button either: this checks
itself when the workspace opens and after each install, not when someone
remembers to press it. The expensive question runs in the background
(`ToolCheck`): once per tool on entering a tab that uses it, and again
with each click on its indicator.
"""

from __future__ import annotations

import os
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import override

from PySide6.QtCore import QCoreApplication, QObject, QThread, Signal

from app.services import android, process
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.process import which_any


@dataclass(frozen=True)
class Tool:
    """A tool that was searched for, with the result of the search."""

    key: str
    label: str
    path: str = ""  # empty = not found
    hint: str = ""  # what to do about it, for the tooltip

    @property
    def found(self) -> bool:
        """Return whether the tool was found."""
        return bool(self.path)

    @property
    def detail(self) -> str:
        """Return the path or the hint, for the tooltip."""
        return (
            self.path
            if self.found
            else (self.hint or QCoreApplication.translate("Tool", "No encontrado."))
        )


def _binary(name: str) -> list[str]:
    """Return the names an executable can have on this system."""
    return HOST.executable_names(name)


def _under(home: str, *parts: str) -> str:
    """Find the executable inside a folder declared by a variable.

    It looks here before PATH because a fresh install writes the
    variable at the same time as the path, so the indicator turns green
    without restarting Consola.
    """
    root = (os.environ.get(home) or "").strip()
    if not root:
        return ""
    for name in _binary(parts[-1]):
        candidate = Path(root).joinpath(*parts[:-1], name)
        if candidate.is_file():
            return str(candidate)
    return ""


def _java() -> Tool:
    path = _under("JAVA_HOME", "bin", "java") or (which_any(_binary("java")) or "")
    return Tool(
        "java",
        QCoreApplication.translate("toolstatus", "Java"),
        path,
        hint=QCoreApplication.translate(
            "toolstatus", "Instala un JDK 17 o superior: sdkmanager no corre sin el."
        ),
    )


def keytool() -> str:
    """Return the path of the JDK's `keytool`, or empty."""
    names = _binary("keytool")
    return _under("JAVA_HOME", "bin", "keytool") or (which_any(names) or "")


def _git() -> Tool:
    return Tool(
        "git",
        QCoreApplication.translate("toolstatus", "Git"),
        which_any(_binary("git")) or "",
        hint=QCoreApplication.translate("toolstatus", "Flutter necesita Git para actualizarse."),
    )


def _android() -> Tool:
    try:
        path = android.resolve_sdk().tool("sdkmanager")
    except TaskError:
        path = ""
    return Tool(
        "android",
        QCoreApplication.translate("toolstatus", "SDK Android"),
        path,
        hint=QCoreApplication.translate(
            "toolstatus", 'Corre "Instalar SDK de Android" para instalarlo.'
        ),
    )


def _flutter() -> Tool:
    path = _under("FLUTTER_HOME", "bin", "flutter") or (which_any(_binary("flutter")) or "")
    return Tool(
        "flutter",
        QCoreApplication.translate("toolstatus", "Flutter"),
        path,
        hint=QCoreApplication.translate(
            "toolstatus", 'Corre "Instalar SDK de Flutter" para instalarlo.'
        ),
    )


def _on_path(key: str, label: str, names: list[str], hint: str) -> Tool:
    """Return a tool looked for only on the PATH."""
    return Tool(key, label, which_any(names) or "", hint=hint)


def _gh() -> Tool:
    return _on_path(
        "gh",
        QCoreApplication.translate("toolstatus", "GitHub CLI"),
        _binary("gh"),
        QCoreApplication.translate("toolstatus", "Instálalo y corre gh auth login."),
    )


def _python() -> Tool:
    return _on_path(
        "python",
        QCoreApplication.translate("toolstatus", "Python"),
        [*_binary("python"), *_binary("python3")],
        QCoreApplication.translate("toolstatus", "Agrega Python al PATH."),
    )


def _pnpm() -> Tool:
    return _on_path(
        "pnpm",
        "pnpm",
        _binary("pnpm"),
        QCoreApplication.translate("toolstatus", "Instálalo con corepack enable pnpm."),
    )


def _ssh() -> Tool:
    return _on_path(
        "ssh",
        QCoreApplication.translate("toolstatus", "SSH"),
        _binary("ssh"),
        QCoreApplication.translate("toolstatus", "Instala el cliente de OpenSSH."),
    )


def _postgres() -> Tool:
    try:
        path = str(HOST.pg_tool("pg_dump"))
    except TaskError:
        path = ""
    return Tool(
        "postgres",
        QCoreApplication.translate("toolstatus", "PostgreSQL"),
        path,
        hint=QCoreApplication.translate("toolstatus", "Instala PostgreSQL en este equipo."),
    )


def _wsl() -> Tool:
    return _on_path(
        "wsl",
        QCoreApplication.translate("toolstatus", "WSL"),
        ["wsl.exe"],
        QCoreApplication.translate("toolstatus", "Instálalo con wsl --install."),
    )


# The order of the bar: from the general to the particular, and each
# one before those that need it (Java, then the SDK, then Flutter). WSL
# only on Windows: on Linux the machines are `systemd-nspawn`.
KEYS = (
    "git",
    "gh",
    "python",
    "pnpm",
    "ssh",
    "postgres",
    "wsl",
    "java",
    "android",
    "flutter",
)


def detect() -> list[Tool]:
    """Return the state of every tool, in the bar's order."""
    tools = [
        _git(),
        _gh(),
        _python(),
        _pnpm(),
        _ssh(),
        _postgres(),
        *([_wsl()] if HOST.system == "Windows" else []),
        _java(),
        _android(),
        _flutter(),
    ]
    return tools


# What a click on an indicator runs: the tool itself, to see that it
# works and not only that it is on the disk. `sdkmanager` runs on Java,
# so its check also proves the JDK it takes. The version and not
# `flutter doctor`: the doctor fails for what is missing in other tools,
# and the indicator speaks of Flutter.
_PROBES = {
    "git": ["--version"],
    "gh": ["--version"],
    "python": ["--version"],
    "pnpm": ["--version"],
    "ssh": ["-V"],
    "postgres": ["--version"],
    "wsl": ["--version"],
    "java": ["-version"],
    "android": ["--version"],
    "flutter": ["--version"],
}
# Without it, wsl.exe answers in UTF-16.
_ENV = {"wsl": {"WSL_UTF8": "1"}}
# The first `flutter --version` after an install downloads Dart.
CHECK_TIMEOUT = 180.0


class ToolCheck(QThread):
    """Run the tool once in the background.

    `done` carries the tool, whether it answered and its first line.
    `java -version` and `ssh -V` write to stderr, so both outputs are
    read. After
    `stop`, the process dies and nothing is emitted.
    """

    done = Signal(object, bool, str)

    def __init__(self, tool: Tool, parent: QObject | None = None) -> None:
        """Keep the tool to run."""
        super().__init__(parent)
        self.tool = tool
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None

    @override
    def run(self) -> None:
        ok, said = self._check()
        if not self._stop.is_set():
            self.done.emit(self.tool, ok, said)

    def _check(self) -> tuple[bool, str]:
        try:
            proc = subprocess.Popen(
                [self.tool.path, *_PROBES[self.tool.key]],
                stdin=subprocess.DEVNULL,
                env={**os.environ, **_ENV.get(self.tool.key, {})},
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                **HOST.run_options(),
            )
        except OSError as exc:
            return False, str(exc)
        with proc:
            with self._lock:
                if self._stop.is_set():
                    process.kill_tree(proc, grace=1)
                    return False, ""
                self._proc = proc
            try:
                out, err = proc.communicate(timeout=CHECK_TIMEOUT)
            except subprocess.TimeoutExpired:
                process.kill_tree(proc, grace=1)
                proc.communicate()
                return False, QCoreApplication.translate(
                    "toolstatus", "No contestó en {0} s."
                ).format(int(CHECK_TIMEOUT))
            finally:
                with self._lock:
                    self._proc = None
        lines = [line.strip() for line in [*out.splitlines(), *err.splitlines()]]
        said = next((line for line in lines if line), "")
        if proc.returncode != 0:
            return False, QCoreApplication.translate(
                "toolstatus", "Terminó con el código {0}: {1}"
            ).format(proc.returncode, said)
        return True, said

    def stop(self) -> None:
        """Kill the process, if it runs, and emit nothing."""
        self._stop.set()
        with self._lock:
            if self._proc is not None:
                process.kill_tree(self._proc, grace=1)
