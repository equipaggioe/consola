"""The certificates Google Play signs the apps with, and what they give.

Play signs each app with keys of its own (Play App Signing), and lets
whoever owns the app download their certificates, a zip per app. From
them come the Android origins of the passkeys, the SMS hash of each app
and the fingerprints of `assetlinks.json` (autenticacion.md of canone).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import json
import re
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services.errors import TaskError
from app.services.files import read_text

# The group of its keys in the form, with the upload key.
GROUP = "Firma de Android"
# `{pieza: zip en base64}`, a zip per app.
CERTIFICATES = "PLAY_CERTIFICATES"
# The `Settings` fields that come from the certificates.
ORIGINS = "app_origins"
HASHES = "sms_hashes"
# What Play puts in the zip. The first signs for Android 16 or lower;
# the other two are the halves of the hybrid signature of Android 17.
MEMBERS = ("deployment_cert.der", "hybrid_classical_cert.der", "hybrid_pqc_cert.der")
# A certificate takes a few KB: more is another file.
_MEMBER_BYTES = 64 * 1024
# Where canone's landing keeps the fingerprints.
ASSETLINKS = Path("landing/static/.well-known/assetlinks.json")

_GRADLE = (
    "android/app/build.gradle.kts",
    "android/app/build.gradle",
    "app/build.gradle.kts",
    "app/build.gradle",
)
_APPLICATION_ID = re.compile(r"""^\s*applicationId\s*=?\s*["']([\w.]+)["']""", re.MULTILINE)
_TARGET = re.compile(r"\{[^{}]*\}")
_PACKAGE = re.compile(r'"package_name"\s*:\s*"([^"]+)"')
_FINGERPRINTS = re.compile(r'(?P<indent>[ \t]*)"sha256_cert_fingerprints"\s*:\s*\[[^\]]*\]')


def apps(root: Path) -> dict[str, str]:
    """Return the Android apps of the repo: its folder and its package.

    The folder is the piece of the app's `User-Agent`, and the package,
    the `applicationId` of its Gradle.
    """
    found: dict[str, str] = {}
    for folder in sorted(root.glob("mobile*")):
        for name in _GRADLE:
            path = folder / name
            if path.is_file():
                match = _APPLICATION_ID.search(read_text(path))
                if match:
                    found[folder.name] = match[1]
                break
    return found


def certificates(data: bytes) -> tuple[bytes, ...]:
    """Return the three certificates of the zip, in `MEMBERS` order."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            sizes = {info.filename: info.file_size for info in archive.infolist()}
            missing = [name for name in MEMBERS if name not in sizes]
            if missing:
                raise TaskError(
                    QCoreApplication.translate(
                        "play", "No es el zip de certificados de Play: le falta {0}."
                    ).format(", ".join(missing))
                )
            if any(sizes[name] > _MEMBER_BYTES for name in MEMBERS):
                raise TaskError(
                    QCoreApplication.translate(
                        "play", "No es el zip de certificados de Play: pesa demasiado."
                    )
                )
            found = tuple(archive.read(name) for name in MEMBERS)
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as exc:
        if isinstance(exc, TaskError):
            raise
        raise TaskError(
            QCoreApplication.translate("play", "No es un zip que se pueda leer.")
        ) from exc
    # A certificate in DER is a SEQUENCE.
    if not all(certificate.startswith(b"\x30") for certificate in found):
        raise TaskError(
            QCoreApplication.translate("play", "Lo que trae el zip no son certificados.")
        )
    return found


def saved(text: str) -> dict[str, str]:
    """Return `PLAY_CERTIFICATES` as a zip in base64 per app."""
    if not text.strip():
        return {}
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        value = None
    if not isinstance(value, dict) or not all(isinstance(each, str) for each in value.values()):
        raise TaskError(
            QCoreApplication.translate(
                "play", "{0} tiene que ser un objeto JSON con un zip en base64 por app."
            ).format(CERTIFICATES)
        )
    return {piece: each for piece, each in value.items() if each}


def decode(text: str) -> bytes:
    """Return the file kept as base64."""
    try:
        return base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise TaskError(
            QCoreApplication.translate("play", "El valor guardado no es base64.")
        ) from exc


def fingerprint(certificate: bytes) -> str:
    """Return its SHA-256 as Play and `assetlinks.json` write it."""
    return hashlib.sha256(certificate).digest().hex(":").upper()


def origin(certificate: bytes) -> str:
    """Return the origin of a passkey made in an app it signs."""
    digest = base64.urlsafe_b64encode(hashlib.sha256(certificate).digest())
    return f"android:apk-key-hash:{digest.decode().rstrip('=')}"


def sms_hash(package: str, certificate: bytes) -> str:
    """Return the 11 characters by which the app finds its SMS.

    SMS Retriever: the SHA-256 of the package and the certificate in
    hexadecimal, its first 9 bytes in base64.
    """
    digest = hashlib.sha256(f"{package} {certificate.hex()}".encode()).digest()
    return base64.b64encode(digest[:9]).decode()[:11]


@dataclass(frozen=True)
class Signing:
    """What the certificates of a repo's apps give."""

    origins: list[str]
    hashes: dict[str, str]
    # The fingerprints of each package.
    fingerprints: dict[str, list[str]]


def signing(
    packages: Mapping[str, str], zips: Mapping[str, tuple[bytes, ...]], upload: bytes | None
) -> Signing:
    """Return the data of the apps, from what signs each one.

    `upload` is the certificate of the upload key: it signs the APK of
    the download, and every app with no certificates of Play yet. The
    SMS carries one hash, that of Android 16 or lower in Play.
    """
    own = [upload] if upload is not None else []
    signers = {piece: [*own, *zips.get(piece, ())] for piece in packages}
    origins = [origin(each) for each in own]
    hashes = {}
    for piece, package in packages.items():
        play = zips.get(piece)
        origins += [origin(each) for each in play or ()]
        certificate = play[0] if play else upload
        if certificate is not None:
            hashes[piece] = sms_hash(package, certificate)
    return Signing(
        origins,
        hashes,
        {packages[piece]: [fingerprint(c) for c in each] for piece, each in signers.items()},
    )


def assetlinks(text: str, fingerprints: Mapping[str, list[str]]) -> str:
    """Return `assetlinks.json` with those fingerprints of each package.

    Only the lists change: the rest of the file stays as it is written.
    """

    def renew(target: re.Match[str]) -> str:
        package = _PACKAGE.search(target[0])
        wanted = fingerprints.get(package[1]) if package else None
        if not wanted:
            return target[0]

        entries = [f'"{each}"' for each in wanted]

        def write(found: re.Match[str]) -> str:
            indent = found["indent"]
            inner = f"{indent}\t" if "\t" in indent else f"{indent}  "
            lines = ",\n".join(f"{inner}{entry}" for entry in entries)
            return f'{indent}"sha256_cert_fingerprints": [\n{lines}\n{indent}]'

        return _FINGERPRINTS.sub(write, target[0])

    return _TARGET.sub(renew, text)
