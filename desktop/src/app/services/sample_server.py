"""The server of a repo over its example data, while something uses it.

`server.py` of canone (`pruebas.md`) runs it in the testing machine,
with a PostgreSQL of its own and made-up credentials, and deletes it
when its input closes: with this process dead, nothing stays running
(ADR-0170). On Linux that machine is a container, which sees the folders
it reads only while the server runs.
"""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

from PySide6.QtCore import QCoreApplication

from app.services import own_runners, ports, process
from app.services.context import TaskContext
from app.services.elevation import as_root, root_command
from app.services.envfile import field_lines
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.tasks.runners import boot

# The ports of `server.py`. The first is the one the Vite of a repo of
# canone sends `/api` to.
PORT = 8000
CONTROL = 8001
URL = f"http://localhost:{PORT}"
# What a repo that has one keeps its credentials in.
SAMPLE = "sample.json"
PUSH_KEY = "FIREBASE_CREDENTIALS"
# How its last line before serving starts.
_READY = "Ready on "
# Where the container sees the folders of this Linux: in its /run, gone
# when it stops.
_SEEN = PurePosixPath("/run/sample-server")
# How long it takes to delete what it made.
_GOODBYE = 30.0


@contextmanager
def running(ctx: TaskContext, *, push: bool = False) -> Generator[subprocess.Popen[str]]:
    """Run the server until the block ends, already answering.

    With `push`, it gets the repo's Firebase account by its input, and
    sends real pushes. Every other credential is made up.
    """
    distro, program = _machine(ctx, push)
    for port in (PORT, CONTROL):
        if not ports.is_free(port):
            raise TaskError(
                QCoreApplication.translate(
                    "sample_server",
                    "El puerto {0} está ocupado, y es el del servidor de ejemplo: detén lo que "
                    "lo usa, como «Levantar backend».",
                ).format(port)
            )
    options = ["--port", str(PORT), "--control", str(CONTROL)]
    if push:
        options.append("--credentials")
    if HOST.system == "Windows":
        command, given = _in_wsl(ctx, distro, program, options), ""
    else:
        command, given = _in_container(ctx, distro, program, options)
    if push:
        # The empty line ends them.
        given += f"{field_lines(ctx.config, [PUSH_KEY])}\n"
    ctx.info(process.format_argv(command))
    proc = process.spawn(command, stdin=True)
    # Killed with Consola, its input closes and it cleans up.
    process.bind_to_app(proc)
    ctx.on_cancel(lambda: _close(proc))
    # Whoever runs inside does not read its output: the pipe would fill,
    # and the server would stop on it.
    reader = threading.Thread(target=_drain, args=(ctx, proc), daemon=True)
    try:
        if given:
            assert proc.stdin is not None
            proc.stdin.write(given)
            proc.stdin.flush()
        _wait(ctx, proc)
        reader.start()
        yield proc
    finally:
        _close(proc)
        if reader.is_alive():
            reader.join()
        assert proc.stdout is not None
        proc.stdout.close()


def _machine(ctx: TaskContext, push: bool) -> tuple[str, Path]:
    """Return the distro and the program, or say what is missing."""
    distro = ctx.config.require("TEST_DISTRO")
    if not own_runners.exists(distro):
        raise TaskError(
            QCoreApplication.translate(
                "sample_server", "No existe la distro {0}: la crea «Distro de pruebas»."
            ).format(distro)
        )
    program = Path(ctx.config.require("CANONE_DIR")) / "plantilla" / "pruebas" / "server.py"
    sample = ctx.root / "server" / SAMPLE
    for path in (program, sample):
        if not path.is_file():
            raise TaskError(
                QCoreApplication.translate(
                    "sample_server", "No hay {0}: sin él no hay servidor de ejemplo."
                ).format(path)
            )
    if push:
        ctx.guard(ctx.config.require(PUSH_KEY))
    return distro, program


def _in_wsl(ctx: TaskContext, distro: str, program: Path, options: list[str]) -> list[str]:
    """Return how to run it in the distro, which sees the disks."""
    wsl = ["wsl.exe", "--distribution", distro, "--user", "root", "--"]
    # With `/`: a `\` does not reach wslpath through wsl.exe.
    inside = [
        ctx.capture([*wsl, "wslpath", "-a", path.as_posix()], timeout=60.0).strip()
        for path in (program, ctx.root)
    ]
    return [*wsl, "python3", *inside, *options]


def _in_container(
    ctx: TaskContext, distro: str, program: Path, options: list[str]
) -> tuple[list[str], str]:
    """Return how to run it in the container, and its first input.

    The container has the network of this PC and not its disk: it gets
    the repo and the template of canone, read-only. systemd takes them
    off when the program ends, whatever ends it.
    """
    boot(ctx, distro)
    template = _SEEN / "plantilla"
    repo = _SEEN / ctx.root.name
    for folder, seen in ((program.parents[1], template), (ctx.root, repo)):
        as_root(
            ctx,
            ["machinectl", "bind", "--read-only", "--mkdir", distro]
            + [str(folder.resolve()), str(seen)],
        )
    return root_command(
        ctx,
        ["systemd-run", f"--machine={distro}", "--pipe", "--wait", "--quiet", "--collect"]
        # Where uv keeps what it downloaded.
        + ["--setenv=HOME=/root", f"--property=ExecStopPost=umount {template} {repo}"]
        + ["python3", str(template / "pruebas" / program.name), str(repo), *options],
    )


def _wait(ctx: TaskContext, proc: subprocess.Popen[str]) -> None:
    """Show its output until it serves, or stop if it does not."""
    assert proc.stdout is not None
    for line in proc.stdout:
        ctx.raise_if_cancelled()
        if line.startswith(_READY):
            ctx.ok(
                QCoreApplication.translate("sample_server", "Servidor de ejemplo en {0}.").format(
                    URL
                )
            )
            return
        ctx.info(line.rstrip())
    ctx.raise_if_cancelled()
    raise TaskError(
        QCoreApplication.translate("sample_server", "El servidor de ejemplo no arrancó.")
    )


def _drain(ctx: TaskContext, proc: subprocess.Popen[str]) -> None:
    """Show what it says while it serves, as an error of a request."""
    assert proc.stdout is not None
    for line in proc.stdout:
        ctx.info(line.rstrip())


def _close(proc: subprocess.Popen[str]) -> None:
    """Close its input, which ends it, and wait for it to clean up."""
    assert proc.stdin is not None
    try:
        proc.stdin.close()
    except OSError:
        # It had already ended, with something left to write.
        pass
    try:
        proc.wait(_GOODBYE)
    except subprocess.TimeoutExpired:
        process.kill_tree(proc)
