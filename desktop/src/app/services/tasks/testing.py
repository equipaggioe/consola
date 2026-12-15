"""Pruebas group: the testing machine (`pruebas.md` of canone).

A Debian 13 only for tests, as the runners' machine: a distro of WSL on
Windows, a container of systemd-nspawn on Linux, created the same way
(`tasks/runners.py::create_machine`). `plantilla/pruebas/setup.sh` of
canone prepares it, and a clean copy brings it back to zero.

Two buttons, like those of the runners: one creates it if missing and
prepares it, again each time; the other deletes it, and can create it
again from the clean copy.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services import own_runners
from app.services.context import TaskContext
from app.services.elevation import as_root
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.registry import registry
from app.services.tasks.runners import boot, create_machine, drop_machine

# The clean copy, in «Carpeta de pruebas».
COPY = "clean.tar.gz"
# Where setup.sh goes in the machine: not /tmp, a tmpfs in a container.
INSIDE = "/var/tmp/consola-setup.sh"
# Without it, wsl.exe writes its own messages in UTF-16.
WSL_ENV = {"WSL_UTF8": "1"}


def prepare_test_distro(ctx: TaskContext, copy: bool = True) -> None:
    """Create the testing machine if missing, and prepare it.

    `setup.sh` installs only what is missing, so it serves to create it
    and to bring it up to date. With `copy`, the clean copy is exported
    after.
    """
    distro, folder = _machine(ctx)
    script = _script(ctx)
    if not own_runners.exists(distro):
        create_machine(ctx, distro, str(disk(folder)))
        _sparse(ctx, distro)
    if HOST.system == "Windows":
        _setup_wsl(ctx, distro, script)
    else:
        _setup_container(ctx, distro, script)
    if copy:
        _export(ctx, distro, folder)
    ctx.ok(QCoreApplication.translate("testing", "Distro {0} lista.").format(distro))


def drop_test_distro(ctx: TaskContext, again: bool = False) -> None:
    """Delete the testing machine; with `again`, create it anew.

    From the clean copy, which stays. Its name is typed to confirm.
    Creating it again is the way back to zero when a test leaves it
    broken.
    """
    distro, folder = _machine(ctx)
    image = folder / COPY
    if again and not image.is_file():
        raise TaskError(
            QCoreApplication.translate(
                "testing",
                "No hay copia limpia en {0}: se guarda con «Preparar distro de pruebas».",
            ).format(image)
        )
    if own_runners.exists(distro):
        if not ctx.confirm(
            QCoreApplication.translate(
                "testing", "Escribe {0} para borrar la distro de pruebas con todo lo que tiene."
            ).format(distro),
            danger=True,
            expect=distro,
        ):
            ctx.warn(QCoreApplication.translate("testing", "Cancelado: no se borró nada."))
            return
        drop_machine(ctx, distro)
    if again:
        ctx.info(
            QCoreApplication.translate("testing", "Se crea {0} desde la copia limpia.").format(
                distro
            )
        )
        create_machine(ctx, distro, str(disk(folder)), str(image))
        _sparse(ctx, distro)
        ctx.ok(QCoreApplication.translate("testing", "Distro {0} lista.").format(distro))


def disk(folder: Path) -> Path:
    """Return where the machine's disk goes in «Carpeta de pruebas»."""
    return folder / ("wsl" if HOST.system == "Windows" else "machine")


def _machine(ctx: TaskContext) -> tuple[str, Path]:
    """Return the distro and «Carpeta de pruebas», a full path."""
    distro = ctx.config.require("TEST_DISTRO")
    folder = Path(ctx.config.require("TEST_DIR"))
    if not folder.is_absolute():
        raise TaskError(
            QCoreApplication.translate(
                "testing", "«Carpeta de pruebas» tiene que ser una ruta completa: {0}"
            ).format(folder)
        )
    return distro, folder


def _script(ctx: TaskContext) -> str:
    """Return `setup.sh` of the canone copy."""
    path = Path(ctx.config.require("CANONE_DIR")) / "plantilla" / "pruebas" / "setup.sh"
    if not path.is_file():
        raise TaskError(
            QCoreApplication.translate(
                "testing", "No hay {0}: «Carpeta de canone» tiene que ser la carpeta de canone."
            ).format(path)
        )
    return path.read_text(encoding="utf-8")


def _wsl(distro: str, *command: str) -> list[str]:
    return ["wsl.exe", "--distribution", distro, "--user", "root", "--", *command]


def _setup_wsl(ctx: TaskContext, distro: str, script: str) -> None:
    """Run `setup.sh` as root in the distro, with systemd running.

    A new distro starts without systemd, and `setup.sh` needs it for
    PostgreSQL: it is turned on first. `setup.sh` rewrites wsl.conf,
    which takes effect on the next start.
    """
    if ctx.capture(_wsl(distro, "cat", "/proc/1/comm"), timeout=60.0).strip() != "systemd":
        ctx.run(_wsl(distro, "sh", "-c", "printf '[boot]\\nsystemd=true\\n' >> /etc/wsl.conf"))
        ctx.run(["wsl.exe", "--terminate", distro], env=WSL_ENV)
    # The stdin of a process on Windows turns each `\n` into `\r\n`, and
    # sh does not read a `\r`.
    ctx.run(_wsl(distro, "sh", "-c", f"tr -d '\\r' > {INSIDE}"), stdin_text=script, echo=False)
    try:
        ctx.run(_wsl(distro, "sh", INSIDE))
    finally:
        ctx.run(_wsl(distro, "rm", "-f", INSIDE), check=False, echo=False)
    ctx.run(["wsl.exe", "--terminate", distro], env=WSL_ENV)


def _setup_container(ctx: TaskContext, distro: str, script: str) -> None:
    """Run `setup.sh` as root in the container, booted."""
    boot(ctx, distro)
    inside = own_runners.MACHINES / distro / INSIDE.lstrip("/")
    as_root(ctx, ["sh", "-c", f"cat > {inside}"], text=script, echo=False)
    try:
        as_root(
            ctx,
            ["systemd-run", f"--machine={distro}", "--pipe", "--wait", "--quiet", "--collect"]
            + ["sh", INSIDE],
        )
    finally:
        as_root(ctx, ["rm", "-f", str(inside)], check=False, echo=False)


def _export(ctx: TaskContext, distro: str, folder: Path) -> None:
    """Export the clean copy, replacing the old one only when done.

    Stopped first: a running machine exports half-written files.
    """
    image = folder / COPY
    partial = folder / f"{COPY}.new"
    ctx.info(
        QCoreApplication.translate("testing", "Se guarda la copia limpia en {0}.").format(image)
    )
    if HOST.system == "Windows":
        folder.mkdir(parents=True, exist_ok=True)
        ctx.run(["wsl.exe", "--terminate", distro], env=WSL_ENV)
        ctx.run(["wsl.exe", "--export", distro, str(partial), "--format", "tar.gz"], env=WSL_ENV)
        partial.replace(image)
        return
    unit = own_runners.unit(distro)
    root = own_runners.MACHINES / distro
    as_root(ctx, ["systemctl", "stop", unit])
    as_root(ctx, ["mkdir", "-p", str(folder)])
    as_root(ctx, ["sh", "-c", f'tar --numeric-owner -C "$(readlink -f {root})" -czf {partial} .'])
    as_root(ctx, ["mv", "-f", str(partial), str(image)])


def _sparse(ctx: TaskContext, distro: str) -> None:
    """On Windows, let the disk give back the space it frees."""
    if HOST.system == "Windows":
        ctx.run(["wsl.exe", "--terminate", distro], check=False, env=WSL_ENV)
        ctx.run(["wsl.exe", "--manage", distro, "--set-sparse", "true"], env=WSL_ENV)


def bind_all() -> None:
    """Bind the group's functions."""
    registry.bind("prepare_test_distro", prepare_test_distro)
    registry.bind("drop_test_distro", drop_test_distro)
