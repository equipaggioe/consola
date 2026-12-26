"""Equipaggio's API: the credentials it gives a product."""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic.alias_generators import to_camel

from app.api import http

# The same for every deployment (README.md of canone, «Instrumentos»).
API = "https://equipaggio.net/api"


class Order(BaseModel):
    """What is asked: the fields of `Settings` of a product."""

    app: str
    domain: str
    fields: Sequence[str]
    renew: bool


class Credentials(BaseModel):
    """What it gives, by field; None is what it cannot give."""

    model_config = ConfigDict(alias_generator=to_camel)

    equipaggio_key: str | None
    equipaggio_webhook_key: str | None
    health_token: str | None


class Problem(BaseModel):
    """What an error answers, as RFC 9457 says."""

    title: str
    detail: str | None = None


class RejectedError(Exception):
    """Equipaggio answered, and rejected the request."""

    def __init__(self, status: int, problem: Problem) -> None:
        """Keep the status, and what it says is wrong."""
        super().__init__(problem.detail or problem.title)
        self.status = status


def credentials(key: str, order: Order) -> Credentials:
    """Ask for the credentials of a product, with an API key.

    Raises `OSError` without an answer, `RejectedError` when Equipaggio
    rejects it and `ValidationError` when it does not have the shape.
    """
    try:
        raw = http.request(
            f"{API}/credentials",
            method="POST",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            body=order.model_dump_json().encode("utf-8"),
        )
    except http.HttpError as exc:
        try:
            problem = Problem.model_validate_json(exc.body)
        except ValidationError:
            raise exc from None
        raise RejectedError(exc.status, problem) from exc
    return Credentials.model_validate_json(raw)
