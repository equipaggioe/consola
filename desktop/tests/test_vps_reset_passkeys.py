"""Restablecer passkeys: canone's `reset-passkeys` on the VPS.

SSH is replaced: these cover the line the VPS runs and what shows.
"""

import types
from pathlib import Path
from typing import cast

import pytest

from app.services import canone
from app.services.context import TaskContext
from app.services.errors import TaskError
from app.services.tasks import vps_ops

# What canone's task writes: the address, the minutes and the code.
WRITTEN = "The code of +525512345678, for 10 minutes: 123456\n"


def _vps(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Return each command the VPS receives."""
    sent: list[str] = []

    def capture(command: str) -> str:
        sent.append(command)
        return WRITTEN

    def origin(root: Path) -> tuple[str, str]:
        return "equipaggio", "demo"

    def admin(ctx: TaskContext) -> object:
        return types.SimpleNamespace(capture=capture)

    monkeypatch.setattr(canone, "origin", origin)
    monkeypatch.setattr(vps_ops, "admin", admin)
    return sent


def _context(tmp_path: Path, answer: str, shown: list[str]) -> TaskContext:
    def ask(prompt: str, *, secret: bool = False) -> str:
        return answer

    return cast(TaskContext, types.SimpleNamespace(root=tmp_path, ask=ask, ok=shown.append))


def test_the_line_of_canone_runs_and_its_code_shows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The line of «Procesos» of despliegue.md, with the address."""
    sent = _vps(monkeypatch)
    shown: list[str] = []
    vps_ops.reset_passkeys(_context(tmp_path, " +525512345678 ", shown))
    assert sent == [
        "systemd-run --pipe --wait --quiet --collect -p User=demo -p Group=demo "
        "-p WorkingDirectory=/srv/demo/current/server "
        "-p LoadCredentialEncrypted=app:/etc/credstore.encrypted/demo "
        "/srv/demo/current/server/.venv/bin/python -m app.tasks reset-passkeys +525512345678"
    ]
    assert shown == [WRITTEN.strip()]


def test_an_address_goes_as_one_argument(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """What is typed reaches the task whole, and runs nothing else."""
    sent = _vps(monkeypatch)
    vps_ops.reset_passkeys(_context(tmp_path, "ana@example.com; reboot", []))
    assert sent[0].endswith("reset-passkeys 'ana@example.com; reboot'")


def test_without_an_address_nothing_runs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """An empty answer stops before entering the VPS."""
    sent = _vps(monkeypatch)
    with pytest.raises(TaskError):
        vps_ops.reset_passkeys(_context(tmp_path, "  ", []))
    assert sent == []
