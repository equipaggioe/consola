"""The secrets another provider gives through its API (ADR-0143).

What each one needs to be asked for, and what its request is made of.
`services/tasks/issue.py` asks.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from PySide6.QtCore import QCoreApplication

from app.services import process
from app.services.envfile import Config
from app.services.settings import names

# Each secret of a Stripe webhook, and the field with the key of its
# account: the names of banditore and of concordia.
STRIPE = {"stripe_webhook_key": "stripe_key", "stripe_webhook_secret": "stripe_secret_key"}
FIREBASE = "firebase_credentials"
MAPS = "google_maps_api_key"
DKIM = "dkim_private_key"
FIELDS = (*STRIPE, FIREBASE, MAPS)

# The events that the servers of STRIPE handle, for the first endpoint;
# a later one copies those of the one it replaces.
STRIPE_EVENTS = (
    "checkout.session.async_payment_failed",
    "checkout.session.async_payment_succeeded",
    "checkout.session.completed",
    "customer.subscription.created",
    "customer.subscription.deleted",
    "customer.subscription.updated",
    "invoice.paid",
    "invoice.payment_failed",
)

GCLOUD = ("gcloud", "gcloud.cmd")
# The only API of Google the servers call with their key.
MAPS_API = "routes.googleapis.com"


def value(config: Config, field: str) -> str:
    """Return the value of a field; `{}` is a provider not used."""
    text = config.get(field.upper())
    return "" if text == "{}" else text


def unavailable(root: Path, config: Config, field: str) -> str:
    """Return why a field cannot be asked for here, or empty."""
    if field in STRIPE:
        missing = [k for k in (STRIPE[field].upper(), "DOMAIN") if not config.get(k)]
        if missing:
            return QCoreApplication.translate("issued", "Falta en config.env: {0}.").format(
                names(missing)
            )
    if field in (FIREBASE, MAPS):
        if process.which_any(GCLOUD) is None:
            return QCoreApplication.translate(
                "issued", "Falta gcloud en este equipo: se lo pide a Google con tu sesión."
            )
        if field == MAPS and not value(config, MAPS):
            return QCoreApplication.translate(
                "issued",
                "La primera se crea en Google Cloud, que pide un proyecto con facturación.",
            )
        if field == FIREBASE and not value(config, FIREBASE) and not firebase_project(root):
            return QCoreApplication.translate(
                "issued",
                "La primera se crea en la consola de Firebase: ninguna app del repo dice "
                "su proyecto en google-services.json.",
            )
    return ""


def firebase_project(root: Path) -> str:
    """Return the project of the repo's Android apps, or empty.

    Empty too if they name more than one.
    """
    found: set[str] = set()
    for path in root.glob("*/android/app/google-services.json"):
        try:
            found.add(json.loads(path.read_text(encoding="utf-8"))["project_info"]["project_id"])
        except (ValueError, KeyError, TypeError):
            continue
    return found.pop() if len(found) == 1 else ""


def by_cloudflare(config: Config) -> bool:
    """Return whether Consola publishes the DKIM key in the DNS."""
    return bool(config.get("CF_API_TOKEN"))


def maps_flags(restrictions: Mapping[str, Any]) -> list[str] | None:
    """Return the flags of a key with the same restrictions.

    None if it is one of an app: a server cannot use it, and it would
    not be this one's.
    """
    if "androidKeyRestrictions" in restrictions or "iosKeyRestrictions" in restrictions:
        return None
    flags: list[str] = []
    for target in restrictions.get("apiTargets") or [{"service": MAPS_API}]:
        methods = ":".join(target.get("methods", ()))
        flags.append(
            f"--api-target=service={target['service']}"
            + (f",methods={methods}" if methods else "")
        )
    ips = restrictions.get("serverKeyRestrictions", {}).get("allowedIps", ())
    if ips:
        flags.append(f"--allowed-ips={','.join(ips)}")
    referrers = restrictions.get("browserKeyRestrictions", {}).get("allowedReferrers", ())
    if referrers:
        flags.append(f"--allowed-referrers={','.join(referrers)}")
    return flags


def quoted(text: str) -> str:
    """Return a TXT value in quoted chunks of 255, as zones write it."""
    return " ".join(f'"{text[i : i + 255]}"' for i in range(0, len(text), 255))


def zone_names(domain: str) -> list[str]:
    """Return the names whose zone may hold a domain, longest first."""
    parts = domain.split(".")
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]
