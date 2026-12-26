"""Stripe's API: the webhook endpoints of an account."""

from collections.abc import Sequence
from urllib.parse import urlencode

from pydantic import BaseModel, ValidationError

from app.api import http

API = "https://api.stripe.com/v1"


class Endpoint(BaseModel):
    """A webhook endpoint; its secret comes only on creating it."""

    id: str
    url: str
    status: str
    enabled_events: list[str]
    api_version: str | None = None
    secret: str | None = None


class Endpoints(BaseModel):
    """The endpoints of the account, in the mode of the key."""

    data: list[Endpoint]


class Problem(BaseModel):
    """What Stripe says is wrong."""

    message: str = ""


class Refusal(BaseModel):
    """What an error answers."""

    error: Problem


class RejectedError(Exception):
    """Stripe answered, and rejected the request."""


def endpoints(key: str) -> list[Endpoint]:
    """Return the webhook endpoints of the account.

    Every call raises `OSError` without an answer, `RejectedError` when
    Stripe rejects it and `ValidationError` when it does not have the
    shape.
    """
    raw = _request(key, "GET", "/webhook_endpoints?limit=100")
    return Endpoints.model_validate_json(raw).data


def create_endpoint(
    key: str, url: str, events: Sequence[str], api_version: str | None
) -> Endpoint:
    """Create an endpoint, and return it with its secret."""
    form = [("url", url), *(("enabled_events[]", event) for event in events)]
    if api_version is not None:
        form.append(("api_version", api_version))
    return Endpoint.model_validate_json(_request(key, "POST", "/webhook_endpoints", form))


def delete_endpoint(key: str, endpoint_id: str) -> None:
    """Delete an endpoint: Stripe sends it nothing more."""
    _request(key, "DELETE", f"/webhook_endpoints/{endpoint_id}")


def _request(
    key: str, method: str, path: str, form: Sequence[tuple[str, str]] | None = None
) -> bytes:
    try:
        return http.request(
            f"{API}{path}",
            method=method,
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            body=urlencode(form).encode("ascii") if form is not None else None,
        )
    except http.HttpError as exc:
        try:
            refusal = Refusal.model_validate_json(exc.body)
        except ValidationError:
            raise exc from None
        raise RejectedError(refusal.error.message) from exc
