"""The encrypted files of Consola, and the key that opens them.

Each repo's configuration is one file in the format of `age`, which the
program `age` opens too. One key opens those of every repo. It lives in
the keyring of the system, and a copy of it, protected by the master
password, in the folder the user chose: without both, no file opens.

Nothing here answers with an empty text when it cannot read: whoever
saved over it would erase what was there.
"""

from __future__ import annotations

import os
import tempfile
import threading
import unicodedata
from datetime import datetime
from pathlib import Path

import keyring
from keyring.errors import KeyringError, NoKeyringError
from pyrage import DecryptError, IdentityError, decrypt, encrypt, passphrase, x25519
from PySide6.QtCore import QCoreApplication

from app.services.errors import TaskError

# Whether Consola uses this. While False, a repo's configuration is
# `config.env`, in plain text, and nothing asks the keyring for a key.
# It turns on with the move of docs/planes/boveda.md, and goes with it.
CONNECTED = False

# The entry of the keyring.
SERVICE = "Consola"
ACCOUNT = "age"
COPY_NAME = "consola-key.age"
# The least characters of the master password (ASVS 5.0, 6.2.1).
SHORTEST = 8
# What pyrage says when no key given is one the file was made for.
_NOT_FOR_IT = "No matching keys found"


class VaultError(TaskError):
    """An encrypted file or a key that cannot be read."""


class NoKeyError(VaultError):
    """The keyring works and has no key of Consola."""


class OtherKeyError(VaultError):
    """The file is of another key."""


_lock = threading.Lock()
_key: x25519.Identity | None = None


# --- the key ---


def key() -> x25519.Identity:
    """Return the key, read from the keyring once per process."""
    global _key
    with _lock:
        if _key is None:
            _key = _stored()
        if _key is None:
            raise NoKeyError(
                QCoreApplication.translate(
                    "vault",
                    "Falta la clave de la configuración: el llavero de este equipo no la tiene.",
                )
            )
        return _key


def _stored() -> x25519.Identity | None:
    """Return the key of the keyring, or None if it has none."""
    try:
        secret = keyring.get_password(SERVICE, ACCOUNT)
    except NoKeyringError as error:
        raise VaultError(
            QCoreApplication.translate(
                "vault",
                "Este equipo no tiene un llavero activo, y la clave de la configuración no se "
                "guarda en texto plano.",
            )
        ) from error
    except KeyringError as error:
        raise VaultError(
            QCoreApplication.translate("vault", "No se puede leer el llavero: {0}").format(error)
        ) from error
    if secret is None:
        return None
    try:
        return x25519.Identity.from_str(secret)
    except IdentityError as error:
        raise VaultError(
            QCoreApplication.translate("vault", "La clave del llavero está dañada: {0}").format(
                error
            )
        ) from error


def _keep(identity: x25519.Identity) -> None:
    """Save the key in the keyring, and check that it gives it back."""
    global _key
    try:
        keyring.set_password(SERVICE, ACCOUNT, str(identity))
    except KeyringError as error:
        raise VaultError(
            QCoreApplication.translate(
                "vault", "No se puede guardar la clave en el llavero: {0}"
            ).format(error)
        ) from error
    with _lock:
        _key = _stored()
        if _key is None or str(_key) != str(identity):
            _key = None
            raise VaultError(
                QCoreApplication.translate(
                    "vault", "El llavero no devuelve la clave que se guardó en él."
                )
            )


def create(password: str, folder: Path) -> Path:
    """Make the key, and return its copy, protected by the password.

    The copy goes first, and is opened once: a key in the keyring with
    no copy that opens would be lost with this machine.
    """
    if _stored() is not None:
        raise VaultError(
            QCoreApplication.translate(
                "vault", "Este equipo ya tiene la clave: otra dejaría cerrado lo que ella cifró."
            )
        )
    if len(password) < SHORTEST:
        raise VaultError(
            QCoreApplication.translate(
                "vault", "La contraseña maestra lleva al menos {0} caracteres."
            ).format(SHORTEST)
        )
    path = folder / COPY_NAME
    if path.exists():
        raise VaultError(
            QCoreApplication.translate(
                "vault", "Ya hay una copia de una clave en {0}: elige otra carpeta."
            ).format(path)
        )
    identity = x25519.Identity.generate()
    # The file `age-keygen` writes: `age -d -i` takes it encrypted.
    text = (
        f"# created: {datetime.now().astimezone().isoformat(timespec='seconds')}\n"
        f"# public key: {identity.to_public()}\n"
        f"{identity}\n"
    )
    _replace(path, passphrase.encrypt(text.encode(), _normal(password)))
    try:
        if str(open_copy(password, path)) != str(identity):
            raise VaultError(
                QCoreApplication.translate("vault", "La copia de la clave no se lee igual.")
            )
        _keep(identity)
    except VaultError:
        # It is the copy of a key that nothing uses.
        path.unlink()
        raise
    return path


def restore(password: str, path: Path, opens: Path | None = None) -> None:
    """Bring the key from its copy to the keyring.

    One already there is replaced only for a key that opens `opens`, the
    file that the one of now does not.
    """
    identity = open_copy(password, path)
    if opens is not None and opens.exists():
        unseal(opens, identity)
    elif _stored() is not None:
        raise VaultError(
            QCoreApplication.translate("vault", "Este equipo ya tiene la clave en su llavero.")
        )
    _keep(identity)


def open_copy(password: str, path: Path) -> x25519.Identity:
    """Return the key that a copy has."""
    sealed = _bytes(path)
    try:
        text = passphrase.decrypt(sealed, _normal(password)).decode()
        secret = next(line for line in text.splitlines() if line.startswith("AGE-SECRET-KEY-"))
        return x25519.Identity.from_str(secret)
    except (DecryptError, UnicodeDecodeError, StopIteration, IdentityError) as error:
        raise VaultError(
            QCoreApplication.translate(
                "vault",
                "No se abre {0}: la contraseña no es la suya, o no es una copia de la clave.",
            ).format(path)
        ) from error


def _normal(password: str) -> str:
    """Return the password in NFC: the same one, typed elsewhere."""
    return unicodedata.normalize("NFC", password)


# --- the files ---


def read(path: Path) -> str | None:
    """Return the text of an encrypted file, or None if absent."""
    return unseal(path, key()) if path.exists() else None


def write(path: Path, text: str) -> None:
    """Encrypt the text in the file, whole or not at all.

    A file that this key does not open is not written over.
    """
    recipient = key().to_public()
    read(path)
    _replace(path, encrypt(text.encode(), [recipient]))


def unseal(path: Path, identity: x25519.Identity) -> str:
    """Return the text of an encrypted file, opened with that key."""
    sealed = _bytes(path)
    try:
        return decrypt(sealed, [identity]).decode()
    except (DecryptError, UnicodeDecodeError) as error:
        if str(error) == _NOT_FOR_IT:
            raise OtherKeyError(
                QCoreApplication.translate(
                    "vault", "{0} está cifrado con otra clave: la de este equipo no lo abre."
                ).format(path)
            ) from error
        raise VaultError(
            QCoreApplication.translate("vault", "{0} está dañado: {1}").format(path, error)
        ) from error


def _bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise VaultError(
            QCoreApplication.translate("vault", "No se puede leer {0}: {1}").format(path, error)
        ) from error


def _replace(path: Path, content: bytes) -> None:
    """Write beside and rename over: a cut leaves the one there was."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-", suffix=".tmp")
        beside = Path(name)
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            beside.replace(path)
        except BaseException:
            beside.unlink()
            raise
    except OSError as error:
        raise VaultError(
            QCoreApplication.translate("vault", "No se puede escribir {0}: {1}").format(
                path, error
            )
        ) from error
