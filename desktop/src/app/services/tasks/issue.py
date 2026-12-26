"""Ask each provider for a new secret, and retire the old one.

The new one is created first, and the old one keeps working until the
VPS has the new: `load_credentials` calls `retire` then, or `undo` if it
stops before saving it (ADR-0143).
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from PySide6.QtCore import QCoreApplication

from app.api import cloudflare, dns, stripe
from app.services import issued, process
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.settings import names
from app.services.tasks.utils import ask_cloudflare

# How long Google says a new key may take to work: 60 seconds or more
# (docs.cloud.google.com/iam/docs/keys-create-delete).
GOOGLE_WAIT_S = 60
# How often the public DNS is asked for a new record, and until when.
DNS_WAIT_S = 5
DNS_TRIES = 36


@dataclass
class Issue:
    """What was asked for: the values, and what is left to do."""

    # by config.env key
    values: dict[str, str] = field(default_factory=dict[str, str])
    # once the VPS has them, and if it never gets them
    retire: list[Callable[[], object]] = field(default_factory=list[Callable[[], object]])
    undo: list[Callable[[], object]] = field(default_factory=list[Callable[[], object]])
    # whether a value takes a while to work
    google: bool = False


def check(ctx: TaskContext, wanted: Sequence[str]) -> None:
    """Stop if one of them cannot be asked for here."""
    for name in wanted:
        why = issued.unavailable(ctx.root, ctx.config, name)
        if why:
            raise TaskError(f"{names([name.upper()])}: {why}")


def ask(ctx: TaskContext, wanted: Sequence[str], public_dkim: str, issue: Issue) -> None:
    """Ask for each one, adding to `issue` as they come.

    With `public_dkim`, the public half of a DKIM key, it publishes it
    too.
    """
    for name in wanted:
        if name in issued.STRIPE:
            _stripe(ctx, name, issue)
        elif name == issued.FIREBASE:
            _firebase(ctx, issue)
        elif name == issued.MAPS:
            _maps(ctx, issue)
    if public_dkim:
        _dkim(ctx, public_dkim, issue)
    if issue.google:
        ctx.info(
            QCoreApplication.translate(
                "issue", "Esperando {0} s: una clave nueva de Google tarda en servir."
            ).format(GOOGLE_WAIT_S)
        )
        ctx.wait_cancelled(GOOGLE_WAIT_S)
        ctx.raise_if_cancelled()


def finish(ctx: TaskContext, steps: Sequence[Callable[[], object]]) -> None:
    """Run what is left, each one though another fails.

    A failure only warns: the new value already works, or the old one
    still does.
    """
    for step in steps:
        try:
            step()
        except (TaskError, OSError, stripe.RejectedError) as exc:
            ctx.warn(
                QCoreApplication.translate(
                    "issue", "Quedó una clave de más, que hay que borrar a mano: {0}"
                ).format(exc)
            )


# --- Stripe ---


def _stripe(ctx: TaskContext, name: str, issue: Issue) -> None:
    """Create another endpoint for the same URL, with its own secret."""
    key = ctx.config.require(issued.STRIPE[name].upper())
    ctx.guard(key)
    url = f"https://{ctx.config.require('DOMAIN')}/api/webhooks/stripe"
    try:
        old = [e for e in stripe.endpoints(key) if e.url == url]
        # An enabled one first: it is the one in use.
        model = min(old, key=lambda e: e.status != "enabled", default=None)
        events = model.enabled_events if model is not None else issued.STRIPE_EVENTS
        version = model.api_version if model is not None else None
        new = stripe.create_endpoint(key, url, events, version)
    except stripe.RejectedError as exc:
        raise TaskError(
            QCoreApplication.translate("issue", "Stripe rechazó la petición: {0}").format(exc)
        ) from exc
    except OSError as exc:
        raise TaskError(
            QCoreApplication.translate("issue", "No se pudo hablar con Stripe: {0}").format(exc)
        ) from exc
    except ValidationError as exc:
        raise TaskError(
            QCoreApplication.translate(
                "issue", "Stripe respondió algo que no se entiende: {0}"
            ).format(exc.error_count())
        ) from exc
    issue.undo.append(lambda: stripe.delete_endpoint(key, new.id))
    if not new.secret:
        raise TaskError(QCoreApplication.translate("issue", "Stripe no dio el secreto."))
    _take(ctx, issue, name, new.secret)
    for endpoint in old:
        issue.retire.append(lambda gone=endpoint.id: stripe.delete_endpoint(key, gone))
    ctx.ok(QCoreApplication.translate("issue", "Stripe: webhook nuevo para {0}.").format(url))


# --- Google ---


def _gcloud(*args: str) -> str:
    """Run gcloud with the user's session, and return what it prints.

    Not through the context: retiring and undoing also run once the
    task was stopped.
    """
    tool = process.resolve_executable(issued.GCLOUD, label="gcloud")
    return process.capture([*tool, *args, "--quiet"], timeout=120)


def _gcloud_json(*args: str) -> Any:
    printed = _gcloud(*args, "--format=json")
    try:
        return json.loads(printed)
    except ValueError as exc:
        raise TaskError(
            QCoreApplication.translate("issue", "gcloud respondió algo que no se entiende.")
        ) from exc


def _firebase(ctx: TaskContext, issue: Issue) -> None:
    """Create another key of the service account."""
    current = issued.value(ctx.config, issued.FIREBASE)
    if current:
        try:
            held = json.loads(current)
            account, project, old = (
                held[k] for k in ("client_email", "project_id", "private_key_id")
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise TaskError(
                QCoreApplication.translate(
                    "issue", "{0} no es la clave de una cuenta de servicio."
                ).format(names([issued.FIREBASE.upper()]))
            ) from exc
    else:
        project, old = issued.firebase_project(ctx.root), ""
        account = _firebase_account(project)
    owner = (f"--iam-account={account}", f"--project={project}")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "key.json"
        _gcloud("iam", "service-accounts", "keys", "create", str(path), *owner)
        new = json.loads(path.read_text(encoding="utf-8"))

    def delete(key_id: str) -> None:
        _gcloud("iam", "service-accounts", "keys", "delete", key_id, *owner)

    issue.undo.append(lambda: delete(new["private_key_id"]))
    ctx.guard(new["private_key"])
    _take(ctx, issue, issued.FIREBASE, json.dumps(new, separators=(",", ":")))
    if old:
        issue.retire.append(lambda: delete(old))
    issue.google = True
    ctx.ok(QCoreApplication.translate("issue", "Firebase: clave nueva de {0}.").format(account))


def _firebase_account(project: str) -> str:
    """Return the account Firebase makes for a project's servers."""
    accounts = _gcloud_json("iam", "service-accounts", "list", f"--project={project}")
    found = [a["email"] for a in accounts if a["email"].startswith("firebase-adminsdk")]
    if len(found) != 1:
        raise TaskError(
            QCoreApplication.translate(
                "issue", "El proyecto {0} no tiene una sola cuenta firebase-adminsdk."
            ).format(project)
        )
    return found[0]


def _maps(ctx: TaskContext, issue: Issue) -> None:
    """Create another key in the same project, with its restrictions."""
    current = ctx.config.require(issued.MAPS.upper())
    ctx.guard(current)
    keys = ("services", "api-keys")
    old = _gcloud_json(*keys, "lookup", current)["name"]
    held = _gcloud_json(*keys, "describe", old)
    flags = issued.maps_flags(held.get("restrictions", {}))
    if flags is None:
        raise TaskError(
            QCoreApplication.translate(
                "issue", "La clave de Google Maps es de una app, no de un servidor."
            )
        )
    # projects/<number>/locations/global/keys/<id>: the new one takes
    # an id chosen here, so its name is known.
    parent, _, _ = old.rpartition("/")
    new_id = f"consola-{datetime.now(UTC):%Y%m%d%H%M%S}"
    _gcloud(
        *keys,
        "create",
        f"--key-id={new_id}",
        f"--display-name={held.get('displayName') or ctx.config.repo_name}",
        f"--project={old.split('/')[1]}",
        *flags,
    )
    new = f"{parent}/{new_id}"
    issue.undo.append(lambda: _gcloud(*keys, "delete", new))
    _take(ctx, issue, issued.MAPS, _gcloud_json(*keys, "get-key-string", new)["keyString"])
    issue.retire.append(lambda: _gcloud(*keys, "delete", old))
    issue.google = True
    ctx.ok(QCoreApplication.translate("issue", "Google Maps: clave nueva."))


# --- DKIM ---


def _dkim(ctx: TaskContext, public: str, issue: Issue) -> None:
    """Publish the public half under a selector of its own.

    The record of the old one stays: what it signed is still on its way.
    """
    domain = ctx.config.require("EMAIL_FROM").rpartition("@")[2]
    zone = _zone(ctx, domain)
    selector = f"k{datetime.now(UTC):%Y%m%d%H%M%S}"
    name = f"{selector}._domainkey.{domain}"
    body = {"type": "TXT", "name": name, "content": issued.quoted(public), "ttl": 300}
    record = ask_cloudflare(
        ctx, "POST", f"/zones/{zone}/dns_records", cloudflare.Created, body
    ).result.id

    def delete() -> None:
        ask_cloudflare(ctx, "DELETE", f"/zones/{zone}/dns_records/{record}", cloudflare.Answer)

    issue.undo.append(delete)
    ctx.info(
        QCoreApplication.translate("issue", "Esperando que el DNS publique {0}.").format(name)
    )
    for _ in range(DNS_TRIES):
        ctx.wait_cancelled(DNS_WAIT_S)
        ctx.raise_if_cancelled()
        try:
            if public in dns.txt(name):
                break
        except (OSError, ValidationError):
            continue
    else:
        raise TaskError(
            QCoreApplication.translate("issue", "El DNS no publicó {0} a tiempo.").format(name)
        )
    old = ctx.config.get("DKIM_SELECTOR")
    issue.values["DKIM_SELECTOR"] = selector
    ctx.ok(QCoreApplication.translate("issue", "DKIM: publicado en {0}.").format(name))
    if old:
        issue.retire.append(
            lambda: ctx.warn(
                QCoreApplication.translate(
                    "issue",
                    "Borra {0} del DNS en unos días: comprueba los correos ya enviados.",
                ).format(f"{old}._domainkey.{domain}")
            )
        )


def _zone(ctx: TaskContext, domain: str) -> str:
    """Return the id of the zone of a domain, or of one above it."""
    for name in issued.zone_names(domain):
        zones = ask_cloudflare(ctx, "GET", f"/zones?name={name}", cloudflare.Zones).result
        if zones:
            return zones[0].id
    raise TaskError(
        QCoreApplication.translate("issue", "Cloudflare no conoce el dominio {0}.").format(domain)
    )


def _take(ctx: TaskContext, issue: Issue, name: str, value: str) -> None:
    ctx.guard(value)
    issue.values[name.upper()] = value
