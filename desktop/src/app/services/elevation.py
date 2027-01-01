"""Run as root on this Linux, or as administrator on this Windows.

What installs on this machine and needs rights: the runners
(`tasks/runners.py`) and the emulator's acceleration
(`tasks/emulators.py`). Consola itself never runs elevated.
"""

from __future__ import annotations

import getpass
import subprocess
import tempfile
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services import session
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.process import capture

# The password of sudo, asked once per session.
_SUDO = "LOCAL_SUDO_PASSWORD"

# Runs the command elevated, with its stdin and output in files: an
# elevated process takes no stdin from here.
_ELEVATE = r"""param([string] $Command, [string] $Stdin, [string] $Log)
$process = Start-Process -FilePath cmd.exe -Verb RunAs -Wait -PassThru -WindowStyle Hidden `
    -ArgumentList "/c $Command < `"$Stdin`" > `"$Log`" 2>&1"
exit $process.ExitCode
"""


def as_root(
    ctx: TaskContext, argv: list[str], *, text: str = "", check: bool = True, echo: bool = True
) -> int:
    """Run a command as root on this Linux, with `text` as its input."""
    command, first = root_command(ctx, argv)
    return ctx.run(command, stdin_text=f"{first}{text}" or None, check=check, echo=echo)


def root_command(ctx: TaskContext, argv: list[str]) -> tuple[list[str], str]:
    """Return a command as root on this Linux: with `sudo` if not root.

    And what its input has to start with. A sudo that needs no password,
    as its rules say, is not asked for one. Elsewhere it is the first
    line of `sudo -S`, with -k: with a password typed a while ago sudo
    would not read it, and the command would.
    """
    if HOST.is_root():
        return argv, ""
    password = session.read(session.MACHINE, _SUDO)
    if not password and _needs_no_password():
        return ["sudo", "-n", *argv], ""
    if not password:
        password = ctx.ask(
            QCoreApplication.translate("elevation", "Contraseña de {0} (la de sudo)").format(
                getpass.getuser()
            ),
            secret=True,
        )
        session.publish(session.MACHINE, _SUDO, password)
    ctx.guard(password)
    return ["sudo", "-k", "-S", "-p", "", *argv], f"{password}\n"


def _needs_no_password() -> bool:
    """Return whether the rules of sudo let this account run anything.

    With -k, a password typed a while ago does not count: it could
    expire before the command runs.
    """
    try:
        capture(["sudo", "-kn", "true"])
    except TaskError:
        return False
    return True


def as_admin(ctx: TaskContext, argv: list[str], *, text: str = "") -> int:
    """Run a command as administrator on this Windows; return its code.

    Windows asks for the administrator once, in its own prompt. `text`
    goes to its stdin from a file of this account, and its output comes
    from another, shown when it ends; both are deleted.
    """
    with tempfile.TemporaryDirectory() as folder:
        launcher = Path(folder) / "elevate.ps1"
        launcher.write_text(_ELEVATE, encoding="utf-8")
        stdin = Path(folder) / "stdin"
        stdin.write_text(text, encoding="utf-8")
        log = Path(folder) / "output.log"
        # Created here, the log is of this account: `>` of the elevated
        # cmd empties it and keeps its permissions.
        log.touch()
        ctx.info(QCoreApplication.translate("elevation", "Windows pide el administrador."))
        code = ctx.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(launcher)]
            + ["-Command", subprocess.list2cmdline(argv), "-Stdin", str(stdin), "-Log", str(log)],
            check=False,
        )
        for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip():
                ctx.info(line)
        return code
