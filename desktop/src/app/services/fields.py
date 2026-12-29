"""The `Settings` fields of the managed repo (ADR-0063).

They are what the server reads from its credentials, and their
production values go in `config.env` under the field name in upper case.
canone fixes where the class lives (`<SERVER_DIR>/src/app/config.py`)
and that every field is required. It is read with `ast` and not by
importing the module: importing asks for the repo's venv, and the module
reads `CREDENTIALS_DIRECTORY` on load.
"""

from __future__ import annotations

import ast
from pathlib import Path

from PySide6.QtCore import QCoreApplication

from app.services.errors import TaskError
from app.services.language import QT_TRANSLATE_NOOP
from app.services.settings import Setting, get_setting

CONFIG = Path("src") / "app" / "config.py"
GROUP = "Credenciales"

# The secret of coturn: only an app with calls declares it (ADR-0085).
TURN = "turn_secret"
# The secret the app takes Postfix's mail with: only the app that
# delivers email declares it (despliegue.md of canone, «Correo»).
MAIL = "mail_secret"
# `install.py` writes these, not `credentials.py` (ADR-0105 of canone),
# which refuses them.
WRITTEN_BY_INSTALL = ("database_url", MAIL, TURN, "valkey_url")
# The code that registers the first superadmin: Consola's key
# `SETUP_CODE` supplies it, and generates it if empty.
SETUP_CODE = "setup_code"
# The RP ID of the passkeys: the `DOMAIN` that `install.py` receives.
DOMAIN = "domain"
# The fields a Consola key of the same name supplies, in that order.
FROM_CONSOLA = (SETUP_CODE, DOMAIN)
# The actions that read every field from `config.env`: the form shows
# their rows with that tab open, since the static schema lacks them.
READ_BY = frozenset({"load_credentials"})
# How each field of canone's template, and of Equipaggio's, reads in
# the form and in «Secretos», like the keys of the schema
# (`Setting.display`). One a repo adds reads as its name.
LABELS = {
    "biometric_key": QT_TRANSLATE_NOOP("settings", "Clave de imágenes biométricas"),
    "dkim_domains_key": QT_TRANSLATE_NOOP("settings", "Clave de dominios propios"),
    "jwt_key": QT_TRANSLATE_NOOP("settings", "Firma de las terminales"),
    "restic_password": QT_TRANSLATE_NOOP("settings", "Contraseña de restic"),
    "app_origins": QT_TRANSLATE_NOOP("settings", "Orígenes de Android"),
    "contact": QT_TRANSLATE_NOOP("settings", "Contacto"),
    "dkim_private_key": QT_TRANSLATE_NOOP("settings", "Clave privada DKIM"),
    "dkim_selector": QT_TRANSLATE_NOOP("settings", "Selector DKIM"),
    "email_bounce_domain": QT_TRANSLATE_NOOP("settings", "Dominio de rebotes"),
    "email_from": QT_TRANSLATE_NOOP("settings", "Remitente del correo"),
    "equipaggio_key": QT_TRANSLATE_NOOP("settings", "Clave de Equipaggio"),
    "equipaggio_webhook_key": QT_TRANSLATE_NOOP("settings", "Llave de webhooks de Equipaggio"),
    "firebase_credentials": QT_TRANSLATE_NOOP("settings", "Cuenta de Firebase"),
    "health_token": QT_TRANSLATE_NOOP("settings", "Token de salud"),
    "license_signing_key": QT_TRANSLATE_NOOP("settings", "Firma de licencias"),
    "min_client_versions": QT_TRANSLATE_NOOP("settings", "Versiones mínimas"),
    "probe_token_key": QT_TRANSLATE_NOOP("settings", "Clave de sondas"),
    "google_maps_api_key": QT_TRANSLATE_NOOP("settings", "Clave de Google Maps"),
    "stripe_key": QT_TRANSLATE_NOOP("settings", "Clave de Stripe"),
    "stripe_secret_key": QT_TRANSLATE_NOOP("settings", "Clave de Stripe"),
    "stripe_webhook_key": QT_TRANSLATE_NOOP("settings", "Webhook de Stripe"),
    "stripe_webhook_secret": QT_TRANSLATE_NOOP("settings", "Webhook de Stripe"),
    "refresh_key": QT_TRANSLATE_NOOP("settings", "Clave de sesión"),
    "review_codes": QT_TRANSLATE_NOOP("settings", "Códigos de revisión"),
    "secret_key": QT_TRANSLATE_NOOP("settings", "Firma de tokens de acceso"),
    "sms_hashes": QT_TRANSLATE_NOOP("settings", "Hashes de SMS"),
    "vapid_key": QT_TRANSLATE_NOOP("settings", "Clave VAPID"),
    "webhook_key": QT_TRANSLATE_NOOP("settings", "Clave de webhooks"),
}


# The fields whose value is a JSON file: how the form loads it.
FILES = {"firebase_credentials": "*.json"}


def label(field: str) -> str:
    """Return how the field reads, in the interface language."""
    text = LABELS.get(field)
    return QCoreApplication.translate("settings", text) if text else field


def settings_fields(server: Path) -> list[str]:
    """Return the fields of the `Settings` class in declaration order.

    Without `config.py` there are none: the repo does not follow the
    canone template. With the file and without the class it stops,
    because that is a broken canone repo.
    """
    path = server / CONFIG
    if not path.is_file():
        return []
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "Settings":
            return [
                line.target.id
                for line in node.body
                if isinstance(line, ast.AnnAssign) and isinstance(line.target, ast.Name)
            ]
    raise TaskError(
        QCoreApplication.translate("fields", "{0} no declara la clase Settings.").format(path)
    )


def field_settings(server: Path) -> tuple[Setting, ...]:
    """Return one `config.env` key per field, except those Consola has.

    `install.py` writes some, and a Consola key supplies others. Any
    other that is both a field and a Consola key would have two sources,
    and nobody would know which one wins: it stops.
    """
    keys = []
    for field in settings_fields(server):
        if field in WRITTEN_BY_INSTALL or field in FROM_CONSOLA:
            continue
        key = field.upper()
        if get_setting(key) is not None:
            raise TaskError(
                QCoreApplication.translate(
                    "fields", "El campo {0} de Settings choca con la clave {1} de Consola."
                ).format(field, key)
            )
        accepts = FILES.get(field, "")
        kind = "json" if accepts else "text"
        text = LABELS.get(field, field)
        keys.append(Setting(key, GROUP, text, secret=True, kind=kind, accepts=accepts))
    return tuple(keys)
