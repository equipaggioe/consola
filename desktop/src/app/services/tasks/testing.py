"""Pruebas group: the testing machine (`pruebas.md` of canone).

A Debian 13 only for tests, as the runners' machine: a distro of WSL on
Windows, a container of systemd-nspawn on Linux, created the same way
(`tasks/runners.py::create_machine`). `plantilla/pruebas/setup.sh` of
canone prepares it, and a copy for restoring brings it back to zero.

One button with three actions: creating it if missing and preparing it,
again each time; restoring it from the copy, and deleting it.

Another runs in it the server of the repo over its example data
(`services/sample_server.py`).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services import own_runners, sample_server
from app.services.context import TaskContext
from app.services.elevation import as_admin, as_root
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.registry import registry
from app.services.tasks.runners import boot, busy, create_machine, drop_machine, settle_wsl

# The copy for restoring, in «Carpeta de la copia de pruebas».
COPY = "clean.tar.gz"
# The disk WSL makes for a distro, in its folder.
VHD = "ext4.vhdx"
# What diskpart reads to compact a disk: only detached.
_DISKPART = 'select vdisk file="{0}"\nattach vdisk readonly\ncompact vdisk\ndetach vdisk\nexit\n'
# Where setup.sh goes in the machine: not /tmp, a tmpfs in a container.
INSIDE = "/var/tmp/consola-setup.sh"
# Without it, wsl.exe writes its own messages in UTF-16.
WSL_ENV = {"WSL_UTF8": "1"}


def manage_test_distro(
    ctx: TaskContext, action: str = "prepare", copy: bool = True, compact: bool = False
) -> None:
    """Prepare the testing machine, restore it or delete it."""
    if action == "prepare":
        _prepare(ctx, copy, compact)
    else:
        _drop(ctx, again=action == "restore")


def _prepare(ctx: TaskContext, copy: bool, compact: bool) -> None:
    """Create the testing machine if missing, and prepare it.

    `setup.sh` installs only what is missing, so it serves to create it
    and to bring it up to date. With `copy`, the copy for restoring is
    exported after; with `compact`, on Windows, the disk gives back
    what it no longer uses. On Windows «Memoria de WSL» goes first to
    `.wslconfig`, which compacting makes WSL read.
    """
    distro, folder = _machine(ctx)
    copies = _copies(ctx.config, folder)
    script = _script(ctx)
    changed = settle_wsl(ctx) if HOST.system == "Windows" else False
    if not own_runners.exists(distro):
        create_machine(ctx, distro, str(disk(folder)))
    if HOST.system == "Windows":
        _setup_wsl(ctx, distro, script)
    else:
        _setup_container(ctx, distro, script)
    if copy:
        _export(ctx, distro, copies)
    if compact and HOST.system == "Windows":
        # Where WSL has it: a distro made by hand can be elsewhere.
        _compact(ctx, distro, Path(own_runners.folder(distro) or disk(folder)) / VHD)
    elif changed:
        ctx.info(
            QCoreApplication.translate(
                "testing", "WSL toma ese tope cuando se apaguen todas sus distros."
            )
        )
    ctx.ok(QCoreApplication.translate("testing", "Distro {0} lista.").format(distro))


def _drop(ctx: TaskContext, again: bool) -> None:
    """Delete the testing machine; with `again`, create it anew.

    From the copy for restoring, which stays. Its name is typed to
    confirm. Restoring it is the way back to zero when a test leaves it
    broken.
    """
    distro, folder = _machine(ctx)
    image = _copies(ctx.config, folder) / COPY
    missing = copy_missing(ctx.config) if again else ""
    if missing:
        raise TaskError(missing)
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
            QCoreApplication.translate("testing", "Se restaura {0} desde la copia.").format(distro)
        )
        create_machine(ctx, distro, str(disk(folder)), str(image))
        ctx.ok(QCoreApplication.translate("testing", "Distro {0} lista.").format(distro))


def disk(folder: Path) -> Path:
    """Return where the machine's disk goes in «Carpeta de pruebas»."""
    return folder / ("wsl" if HOST.system == "Windows" else "machine")


def _machine(ctx: TaskContext) -> tuple[str, Path]:
    """Return the distro and «Carpeta de pruebas», a full path."""
    distro = ctx.config.require("TEST_DISTRO")
    return distro, _full(Path(ctx.config.require("TEST_DIR")), "Carpeta de pruebas")


def _copies(config: Config, folder: Path) -> Path:
    """Return the copy's folder: its own, or «Carpeta de pruebas»."""
    chosen = config.get("TEST_COPY_DIR")
    return _full(Path(chosen), "Carpeta de la copia de pruebas") if chosen else folder


def copy_missing(config: Config) -> str:
    """Return why there is no copy to restore from, or empty.

    «Restaurar desde la copia» is enabled with it
    (`catalog.TEST_ACTIONS`), and the task stops without it.
    """
    try:
        folder = _full(Path(config.require("TEST_DIR")), "Carpeta de pruebas")
        image = _copies(config, folder) / COPY
    except TaskError as exc:
        return str(exc)
    if image.is_file():
        return ""
    return QCoreApplication.translate(
        "testing",
        "No hay copia para restauración en {0}: se crea con «Preparar».",
    ).format(image)


def _full(folder: Path, setting: str) -> Path:
    if not folder.is_absolute():
        raise TaskError(
            QCoreApplication.translate(
                "testing", "«{0}» tiene que ser una ruta completa: {1}"
            ).format(QCoreApplication.translate("settings", setting), folder)
        )
    return folder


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
    """Export the copy for restoring, replacing the old one when done.

    Stopped first: a running machine exports half-written files.
    """
    image = folder / COPY
    partial = folder / f"{COPY}.new"
    ctx.info(
        QCoreApplication.translate("testing", "Se crea la copia para restauración en {0}.").format(
            image
        )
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


def _compact(ctx: TaskContext, distro: str, vhd: Path) -> None:
    """Give Windows back what the disk of WSL no longer uses.

    The disk grows and does not shrink by itself. diskpart compacts it
    only detached, and WSL keeps every disk while any distro runs: WSL
    is shut down, the runners' distro too, and started again after. A
    job running there would be cut, so it stops first. diskpart refuses
    a sparse disk, which did not shrink either: it is unmarked.
    """
    if not vhd.is_file():
        raise TaskError(
            QCoreApplication.translate("testing", "No está el disco de {0}: {1}").format(
                distro, vhd
            )
        )
    runners = ctx.config.get("WSL_RUNNER_DISTRO")
    if runners and own_runners.exists(runners) and busy(ctx, runners):
        raise TaskError(
            QCoreApplication.translate(
                "testing",
                "La distro {0} está corriendo un job de un runner: compacta cuando termine.",
            ).format(runners)
        )
    before = vhd.stat().st_size
    ctx.run(_wsl(distro, "fstrim", "/"), check=False)
    ctx.info(QCoreApplication.translate("testing", "Se apaga WSL para compactar el disco."))
    ctx.run(["wsl.exe", "--shutdown"], env=WSL_ENV)
    try:
        ctx.run(["wsl.exe", "--manage", distro, "--set-sparse", "false"], env=WSL_ENV)
        if as_admin(ctx, ["diskpart"], text=_DISKPART.format(vhd)) != 0:
            raise TaskError(
                QCoreApplication.translate("testing", "diskpart no pudo compactar {0}.").format(
                    vhd
                )
            )
    finally:
        if runners and own_runners.exists(runners):
            own_runners.start_now(runners)
    ctx.ok(
        QCoreApplication.translate("testing", "Disco compactado: de {0} a {1} GB.").format(
            _gb(before), _gb(vhd.stat().st_size)
        )
    )


def _gb(size: int) -> str:
    return f"{size / 2**30:.1f}"


# --- the server of the example data ---


def run_sample_server(ctx: TaskContext, push: bool = False) -> None:
    """Run the repo's server over its example data until stopped.

    To try an app on a phone, or its tests against a real server.
    """
    with sample_server.running(ctx, push=push) as proc:
        ctx.serve(
            sample_server.URL,
            label=QCoreApplication.translate("testing", "Servidor de ejemplo"),
        )
        proc.wait()
    ctx.raise_if_cancelled()
    raise TaskError(QCoreApplication.translate("testing", "El servidor de ejemplo se detuvo."))


def bind_all() -> None:
    """Bind the group's functions."""
    registry.bind("manage_test_distro", manage_test_distro)
    registry.bind("sample_server", run_sample_server)
