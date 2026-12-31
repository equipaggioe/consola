"""The development credentials of a canone repo, while they exist.

Its `Settings` reads them from `<server>/credentials/`, in plain text,
so the folder is there only while something needs it. One mode for every
repo of this machine, saved in QSettings, says when:

- `consola`: while Consola is open, for each repo open in it.
- `manual`: from «Crear» to «Borrar».

A task that finds no folder makes it, and it goes when the last task
that uses it ends. That one can be of another process, as `consola run`
with the window closed: each task holds a lock file of its own, in the
data folder of Consola, and one whose process died does not count.

Only what Consola writes is deleted: the `app_*` files, and the folders
if nothing else is in them.
"""

from __future__ import annotations

import hashlib
import os
import threading
from collections.abc import Callable, Generator, Iterable
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QCoreApplication, QLockFile, QSettings

from app.services import canone, fields, process
from app.services.envfile import Config
from app.services.errors import TaskError
from app.services.host import HOST
from app.services.language import QT_TRANSLATE_NOOP

# Where a canone repo reads them (ADR-0069). The owner's folder lives
# inside the other one, which the canone .gitignore already covers
# (ADR-0070).
CREDENTIALS = "credentials"
MIGRATE_CREDENTIALS = "credentials/migrate"

CONSOLA = "consola"
MANUAL = "manual"
# In the panel's order: first the default.
MODE_LABELS = {
    CONSOLA: QT_TRANSLATE_NOOP("catalog", "Solo con Consola abierta"),
    MANUAL: QT_TRANSLATE_NOOP("catalog", "Manual"),
}
_MODE = "machine/dev-credentials/mode"
# The folder is of the tasks that use it: it goes with the last one.
_TEMPORARY = "temporary"
# How long to wait for another one that writes or deletes the folder.
_TURN_MS = 10_000

# The locks of the tasks of this process, with their server.
_held: dict[QLockFile, Path] = {}
# Why the folder of a repo could not be made on opening Consola.
_problems: dict[str, str] = {}
_closing = threading.Event()


def mode() -> str:
    """Return the mode chosen, `consola` if none."""
    value = str(QSettings().value(_MODE, "") or "")
    return value if value in MODE_LABELS else CONSOLA


def save_mode(chosen: str) -> None:
    """Keep the mode chosen."""
    if chosen not in MODE_LABELS:
        raise TaskError(
            QCoreApplication.translate("dev_credentials", "No existe el modo {0!r}.").format(
                chosen
            )
        )
    QSettings().setValue(_MODE, chosen)


# --- the folder ---


def server_of(root: Path, config: Config) -> Path | None:
    """Return the server of a canone repo, or None for any other."""
    server = root / config.get("SERVER_DIR")
    return server if fields.settings_fields(server) else None


def exists(server: Path) -> bool:
    """Return whether the server has its credentials."""
    return any((server / CREDENTIALS).glob("app_*"))


def problem(root: str) -> str:
    """Return why opening Consola could not make them, or empty."""
    return _problems.get(root, "")


def write(server: Path, folder: str, files: dict[str, str]) -> Path:
    """Write a folder of credentials and return its path.

    It stops if git does not ignore it: a secret committed through this
    is not erased by another commit. An `app_*` that is no longer a
    `Settings` field goes away, so the folder says the same as
    `config.env`.
    """
    path = server / folder
    try:
        process.capture(["git", "check-ignore", "-q", f"{path}/"], cwd=server)
    except TaskError as exc:
        raise TaskError(
            QCoreApplication.translate(
                "runner",
                "git no ignora {0}: agrégala a .gitignore antes de escribir credenciales ahí.",
            ).format(path)
        ) from exc
    path.mkdir(parents=True, exist_ok=True)
    for old in path.glob("app_*"):
        if old.name not in files:
            old.unlink()
    for name, value in files.items():
        (path / name).write_text(value, encoding="utf-8")
    return path


def _fill(server: Path, config: Config) -> None:
    """Write both folders, or none if a value is missing."""
    folders = {CREDENTIALS: canone.credential_files(server, config)}
    # Without a base there is no owner of its schema.
    if "database_url" in fields.settings_fields(server):
        folders[MIGRATE_CREDENTIALS] = canone.credential_files(server, config, owner=True)
    for folder, files in folders.items():
        write(server, folder, files)


def _erase(server: Path) -> None:
    """Delete what Consola wrote, and the folders it leaves empty."""
    try:
        for folder in (MIGRATE_CREDENTIALS, CREDENTIALS):
            path = server / folder
            if not path.is_dir():
                continue
            for file in path.glob("app_*"):
                file.unlink()
            if not any(path.iterdir()):
                path.rmdir()
    except OSError as error:
        raise TaskError(
            QCoreApplication.translate(
                "dev_credentials", "No se pudieron borrar las credenciales de {0}: {1}"
            ).format(server, error)
        ) from error


# --- who uses it ---


def _state(server: Path) -> Path:
    """Return where the locks of a server go."""
    name = os.path.normcase(server.resolve())
    digest = hashlib.sha256(name.encode()).hexdigest()[:16]
    return HOST.data_dir() / "dev-credentials" / digest


def _lock(path: Path) -> QLockFile:
    lock = QLockFile(str(path))
    # Old does not mean abandoned: a backend runs for days. One whose
    # process died is.
    lock.setStaleLockTime(0)
    return lock


@contextmanager
def _turn(server: Path) -> Generator[Path]:
    """Hold the folder against other threads and processes."""
    state = _state(server)
    state.mkdir(parents=True, exist_ok=True)
    lock = _lock(state / "turn.lock")
    if not lock.tryLock(_TURN_MS):
        raise TaskError(
            QCoreApplication.translate(
                "dev_credentials", "Otra tarea está escribiendo las credenciales de {0}."
            ).format(server)
        )
    try:
        yield state
    finally:
        lock.unlock()


def _used(state: Path) -> bool:
    """Return whether a live task uses the folder."""
    used = False
    for path in state.glob("*.user"):
        lock = _lock(path)
        if lock.tryLock(0):
            # Of a process that died. Unlocking it deletes its file.
            lock.unlock()
        else:
            used = True
    return used


def hold(server: Path, config: Config) -> Callable[[], None]:
    """Make the folder ready for a task; what it returns, lets it go.

    The values are written again each time: `DATABASE_URL` carries the
    port of the local PostgreSQL, which can change.
    """
    with _turn(server) as state:
        if not exists(server):
            (state / _TEMPORARY).touch()
        user = _lock(state / f"{uuid4().hex}.user")
        if not user.tryLock(0):
            raise TaskError(
                QCoreApplication.translate(
                    "dev_credentials", "No se puede escribir en {0}."
                ).format(state)
            )
        _held[user] = server
        try:
            _fill(server, config)
        except BaseException:
            _let_go(user, state)
            raise

    def release() -> None:
        # Closing Consola can have let it go already.
        if user in _held:
            with _turn(server) as state:
                _let_go(user, state)

    return release


def _let_go(user: QLockFile, state: Path) -> None:
    server = _held.pop(user)
    user.unlock()
    _sweep(server, state)


def _sweep(server: Path, state: Path) -> None:
    """Delete the folder if it was of tasks and none uses it."""
    mark = state / _TEMPORARY
    if mark.exists() and not _used(state):
        _erase(server)
        mark.unlink()


# --- making it and deleting it ---


def create(server: Path, config: Config, *, opening: bool = False) -> None:
    """Make the folder, which stays until it is deleted.

    `opening` is Consola doing it by itself: not if it already closes.
    """
    with _turn(server) as state:
        if opening and _closing.is_set():
            return
        _fill(server, config)
        (state / _TEMPORARY).unlink(missing_ok=True)


def drop(server: Path) -> bool:
    """Delete the folder, or leave it to the last task that uses it.

    Return whether it is gone.
    """
    with _turn(server) as state:
        if exists(server):
            (state / _TEMPORARY).touch()
        _sweep(server, state)
        return not exists(server)


def follow(root: Path) -> None:
    """Write the saved configuration in the folder, if it is there."""
    config = Config.for_project(str(root))
    server = server_of(root, config)
    if server is None:
        return
    with _turn(server):
        if exists(server):
            _fill(server, config)


# --- with Consola ---


def start(roots: Iterable[str]) -> threading.Thread:
    """Make, in a thread, the folder of each repo open in Consola.

    In `consola`. One that cannot be made says why in its button, and
    the task that needs it stops with the same reason. In `manual`, it
    deletes the ones of tasks that a crash left.
    """
    _closing.clear()
    thread = threading.Thread(target=_start, args=(list(roots),), daemon=True)
    thread.start()
    return thread


def _start(roots: list[str]) -> None:
    for root, error in _each(roots, _open).items():
        if error:
            _problems[root] = error
        else:
            _problems.pop(root, None)


def _open(server: Path, config: Config) -> None:
    if mode() == CONSOLA:
        create(server, config, opening=True)
        return
    with _turn(server) as state:
        _sweep(server, state)


def leave(roots: Iterable[str]) -> None:
    """Delete the folder of each repo that is closed, in `consola`.

    One that cannot be deleted says why in its button.
    """
    if mode() == CONSOLA:
        failed = _each(roots, lambda server, _config: drop(server))
        _problems.update({root: error for root, error in failed.items() if error})


def stop(roots: Iterable[str]) -> None:
    """Delete what goes with Consola, once its tasks stopped.

    In both modes, the folders its tasks made and did not get to delete;
    in `consola`, that of each repo open in it. What cannot be deleted
    now is of tasks: `start` deletes it.
    """
    _closing.set()
    for user, server in list(_held.items()):
        try:
            with _turn(server) as state:
                if user in _held:
                    _let_go(user, state)
        except TaskError:
            # Its mark stays, and `start` sees it.
            continue
    leave(roots)


def _each(roots: Iterable[str], action: Callable[[Path, Config], object]) -> dict[str, str]:
    """Do it with the server of each repo; return why each one failed.

    Empty for one that did not fail, or has no server of canone.
    """
    failed: dict[str, str] = {}
    for root in roots:
        failed[root] = ""
        try:
            config = Config.for_project(root)
            server = server_of(Path(root), config)
            if server is not None:
                action(server, config)
        # A `config.py` that Python cannot read is a `SyntaxError`.
        except (TaskError, OSError, SyntaxError) as error:
            failed[root] = str(error)
    return failed
