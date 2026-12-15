"""The modes of the runners of this PC (`services/own_runners.py`)."""

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings

from app.services import own_runners


@pytest.fixture(autouse=True)
def windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Run as on Windows, with a QSettings of its own; log commands."""
    QSettings.setDefaultFormat(QSettings.Format.IniFormat)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    QSettings().clear()
    monkeypatch.setattr(own_runners.HOST, "system", "Windows")
    ran: list[str] = []

    def run(argv: list[str]) -> int:
        ran.append(" ".join(argv))
        return 0

    monkeypatch.setattr(own_runners, "_run", run)
    return ran


def _pc(monkeypatch: pytest.MonkeyPatch, services: str, task: bool) -> list[str]:
    """Make the PC have these services and the task, or not."""
    asked: list[str] = []

    def powershell(command: str, *, check: bool = False) -> str:
        del check
        asked.append(command)
        if command.startswith("Get-Service"):
            return services
        if "Get-ScheduledTask -TaskName" in command and command.startswith("[bool]"):
            return "True" if task else "False"
        return ""

    monkeypatch.setattr(own_runners, "_powershell", powershell)
    return asked


def test_always_is_what_the_pc_says_and_the_rest_what_was_chosen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A service of automatic start, or the task, is `always`."""
    _pc(monkeypatch, "actions.runner.a Automatic\nactions.runner.b Manual\n", task=False)
    assert own_runners.mode(own_runners.WINDOWS) == "always"
    assert own_runners.mode(own_runners.WSL) == "consola"
    own_runners.save_mode(own_runners.WSL, "off")
    assert own_runners.mode(own_runners.WSL) == "off"
    # «always» saved, but no task: with a runner, it is gone, and it
    # follows Consola; with none, it waits for the first.
    own_runners.save_mode(own_runners.WSL, "always")
    assert own_runners.mode(own_runners.WSL, "Runner") == "consola"
    assert own_runners.mode(own_runners.WSL) == "always"
    _pc(monkeypatch, "", task=False)
    own_runners.save_mode(own_runners.WINDOWS, "always")
    assert own_runners.mode(own_runners.WINDOWS) == "always"
    _pc(monkeypatch, "actions.runner.b Manual\n", task=True)
    assert own_runners.mode(own_runners.WSL) == "always"
    assert own_runners.mode(own_runners.WINDOWS) == "consola"


def test_consola_starts_only_the_services_of_manual_start(
    monkeypatch: pytest.MonkeyPatch, windows: list[str]
) -> None:
    """`off` starts nothing; closing stops what follows Consola."""
    _pc(monkeypatch, "actions.runner.a Automatic\nactions.runner.b Manual\n", task=False)
    assert own_runners.start_now("") == ["actions.runner.b"]
    assert windows == ["sc.exe start actions.runner.b"]
    assert own_runners.stop() == ["actions.runner.b"]
    windows.clear()
    own_runners.save_mode(own_runners.WINDOWS, "off")
    assert own_runners.start_now("") == []
    assert windows == []


def test_wsl_always_registers_the_task_and_off_ends_it_all(
    monkeypatch: pytest.MonkeyPatch, windows: list[str]
) -> None:
    """The task's session goes by its own command, not Consola's."""
    asked = _pc(monkeypatch, "", task=False)
    own_runners.wsl_mode("Runner", "always")
    registered = next(c for c in asked if "Register-ScheduledTask" in c)
    assert "--headless wsl.exe --distribution Runner --user root --exec sleep infinity" in (
        registered
    )
    assert "-AtLogOn" in registered
    asked.clear()
    own_runners.wsl_mode("Runner", "off")
    assert "Unregister-ScheduledTask" in asked[0]
    assert "*--distribution Runner *--exec sleep infinity*" in asked[0]
    assert windows[-1] == "wsl.exe --terminate Runner"
