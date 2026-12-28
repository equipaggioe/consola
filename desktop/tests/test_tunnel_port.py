"""Which port of this side a tunnel to the VPS takes."""

import pytest

from app.services import database, ports
from app.services.host import HOST


@pytest.mark.parametrize(
    ("taken", "local", "expected"),
    [
        (set[int](), 5432, 5433),
        # The local Postgres off: its port is free, and still its own.
        ({5433, 5434}, 5432, 5435),
        (set[int](), 5433, 5434),
        ({5434}, 5433, 5435),
    ],
)
def test_a_tunnel_takes_the_next_free_and_never_the_local_one(
    monkeypatch: pytest.MonkeyPatch, taken: set[int], local: int, expected: int
) -> None:
    """Several at once go each on its own."""

    def is_free(port: int) -> bool:
        return port not in taken

    monkeypatch.setattr(ports, "is_free", is_free)
    monkeypatch.setattr(HOST, "pg_port", lambda: local)
    assert database.tunnel_port() == expected
