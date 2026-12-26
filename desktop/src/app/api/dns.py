"""What the public DNS answers, asked over HTTPS (RFC 8484)."""

import re

from pydantic import BaseModel, Field

from app.api import http

RESOLVER = "https://cloudflare-dns.com/dns-query"


class Record(BaseModel):
    """One record of an answer."""

    data: str


class Answer(BaseModel):
    """An answer; with no records it brings none."""

    records: list[Record] = Field(default_factory=list[Record], alias="Answer")


def txt(name: str) -> list[str]:
    """Return the TXT records of a name, each with its chunks joined.

    Raises `OSError` without an answer and `ValidationError` when it
    does not have the shape.
    """
    raw = http.request(
        f"{RESOLVER}?name={name}&type=TXT", headers={"Accept": "application/dns-json"}
    )
    records = Answer.model_validate_json(raw).records
    return ["".join(re.findall(r'"([^"]*)"', r.data)) or r.data for r in records]
