"""Take from the certificates of Play what the server and web use."""

from __future__ import annotations

import base64
import binascii
import json
import re
import tempfile
from collections.abc import Collection
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services import play, toolstatus
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.settings import names

_PEM = re.compile(
    r"-----BEGIN CERTIFICATE-----\s*([A-Za-z0-9+/=\s]+?)\s*-----END CERTIFICATE-----"
)


def upload_certificate(ctx: TaskContext) -> bytes:
    """Return the certificate of the upload key of `config.env`.

    `keytool` reads it from a copy that lasts as long as it runs, and
    takes the password from its environment.
    """
    store = play.decode(ctx.config.require("UPLOAD_KEYSTORE"))
    password = ctx.config.require("UPLOAD_STORE_PASSWORD")
    alias = ctx.config.require("UPLOAD_KEY_ALIAS")
    ctx.guard(password)
    keytool = toolstatus.keytool()
    if not keytool:
        raise TaskError(
            QCoreApplication.translate(
                "play", "No se encontró keytool, que lee la llave de subida: instala un JDK."
            )
        )
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "upload.jks"
        path.write_bytes(store)
        argv = [keytool, "-exportcert", "-rfc", "-keystore", str(path), "-alias", alias]
        printed = ctx.capture(
            [*argv, "-storepass:env", "CONSOLA_STOREPASS"],
            env={"CONSOLA_STOREPASS": password},
            timeout=60,
        )
    match = _PEM.search(printed)
    if not match:
        raise TaskError(
            QCoreApplication.translate("play", "keytool no dio el certificado de {0}.").format(
                alias
            )
        )
    try:
        return base64.b64decode("".join(match[1].split()), validate=True)
    except binascii.Error as exc:
        raise TaskError(
            QCoreApplication.translate("play", "keytool no dio el certificado de {0}.").format(
                alias
            )
        ) from exc


def _same(text: str, value: object) -> bool:
    try:
        return json.loads(text) == value
    except json.JSONDecodeError:
        return False


def derive(ctx: TaskContext, declared: Collection[str]) -> tuple[dict[str, str], play.Signing]:
    """Return what changes in `config.env`, and all that was computed.

    From `PLAY_CERTIFICATES`, for the fields the repo's `Settings`
    declares. Without a certificate of any app, what is written stays.
    An app without its own takes the upload key, which signs it until
    Play does; with neither, it stops before changing anything.
    """
    nothing = play.Signing([], {}, {})
    wanted = [field for field in (play.ORIGINS, play.HASHES) if field in declared]
    packages = play.apps(ctx.root)
    if not wanted or not packages:
        return {}, nothing
    kept = play.saved(ctx.config.get(play.CERTIFICATES))
    missing = [piece for piece in packages if piece not in kept]
    if len(missing) == len(packages):
        ctx.info(
            QCoreApplication.translate(
                "play", "Sin certificados de Play de {0}: {1} van como están escritos."
            ).format(", ".join(missing), names([field.upper() for field in wanted]))
        )
        return {}, nothing
    zips = {
        piece: play.certificates(play.decode(kept[piece])) for piece in packages if piece in kept
    }
    upload = None
    if ctx.config.get("UPLOAD_KEYSTORE"):
        upload = upload_certificate(ctx)
    elif missing:
        raise TaskError(
            QCoreApplication.translate(
                "play",
                "Falta el certificado de Play de {0}, y no hay llave de subida con que calcular "
                "sus datos. Carga uno de los dos en «Firma de Android».",
            ).format(", ".join(missing))
        )
    else:
        ctx.warn(
            QCoreApplication.translate(
                "play",
                "Sin la llave de subida, quedan fuera las apps que no se instalan desde Play.",
            )
        )
    if missing:
        ctx.warn(
            QCoreApplication.translate(
                "play", "Falta el certificado de Play de {0}: se usa la llave de subida."
            ).format(", ".join(missing))
        )
    found = play.signing(packages, zips, upload)
    values: dict[str, object] = {play.ORIGINS: found.origins, play.HASHES: found.hashes}
    changed = {
        field.upper(): json.dumps(values[field])
        for field in wanted
        if not _same(ctx.config.get(field.upper()), values[field])
    }
    return changed, found


def write_assetlinks(ctx: TaskContext, found: play.Signing) -> None:
    """Put the fingerprints in the landing's file, if it has one.

    The file goes with the web, in a release: it says so when it
    changes.
    """
    path = ctx.root / play.ASSETLINKS
    if not found.fingerprints or not path.is_file():
        return
    before = path.read_bytes().decode("utf-8")
    after = play.assetlinks(before.replace("\r\n", "\n"), found.fingerprints)
    if after == before.replace("\r\n", "\n"):
        return
    if "\r\n" in before:
        after = after.replace("\n", "\r\n")
    path.write_bytes(after.encode("utf-8"))
    ctx.warn(
        QCoreApplication.translate(
            "play", "Cambió {0}: haz commit y publica una versión para que la web lo lleve."
        ).format(play.ASSETLINKS.as_posix())
    )
